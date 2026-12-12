#!/usr/bin/env python3
"""Assemble and verify an offline BOOT28 system/product/vendor/AVB image.

The source image is cloned with reflinks when the destination filesystem
supports them, then only system_a, vendor_a, vbmeta_a, optional product_a and
init_boot_a ranges, plus the separately mounted GBVENDOR GPT partition, are
changed. No block device is opened.
"""
import argparse
import errno
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import struct


SECTOR = 512
RAW_SIZE = 19_786_646_016
SUPER_START_SECTOR = 1_458_176
SUPER_SIZE = 12_884_901_888
# system_a, vendor_a and product_a: start sector and size come from the source image's LP metadata in
# main(), which read_lp_layout only accepts for a reviewed Ruby release (boot28_eng_lp_geometry.LAYOUTS).
SYSTEM_A_START_SECTOR = SYSTEM_A_SIZE = None
VENDOR_A_START_SECTOR = VENDOR_A_SIZE = None
PRODUCT_A_START_SECTOR = PRODUCT_A_SIZE = None
VBMETA_A_START_SECTOR = 27_942_912
VBMETA_A_SIZE = 4 * 1024 * 1024
GBVENDOR_START_SECTOR = 37_378_048
GBVENDOR_SIZE = 743_424 * SECTOR
INIT_BOOT_A_START_SECTOR = 28_090_368
INIT_BOOT_A_SIZE = 16_384 * SECTOR
CHUNK = 8 * 1024 * 1024


def digest_range(path, start, size):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        stream.seek(start)
        remaining = size
        while remaining:
            block = stream.read(min(CHUNK, remaining))
            if not block:
                raise RuntimeError(f"Short read from {path} at {start}")
            digest.update(block)
            remaining -= len(block)
    return digest.hexdigest()


def sha256(path):
    return digest_range(path, 0, path.stat().st_size)


def copy_range(src, dst, source_offset, destination_offset, size):
    with src.open("rb") as source, dst.open("r+b") as destination:
        source.seek(source_offset)
        destination.seek(destination_offset)
        remaining = size
        while remaining:
            block = source.read(min(CHUNK, remaining))
            if not block:
                raise RuntimeError(f"Short source read while copying {src}")
            destination.write(block)
            remaining -= len(block)
        destination.flush()
        os.fsync(destination.fileno())


def clone_super_range(source, destination):
    """Reflink the super range when supported; otherwise preserve sparse extents."""
    offset = SUPER_START_SECTOR * SECTOR
    source_fd = os.open(source, os.O_RDONLY)
    destination_fd = os.open(destination, os.O_CREAT | os.O_EXCL | os.O_RDWR, 0o644)
    try:
        os.ftruncate(destination_fd, SUPER_SIZE)
        try:
            # Linux FICLONERANGE: source fd, source offset, length, destination offset.
            fcntl.ioctl(destination_fd, 0x4020940D,
                        struct.pack("=qQQQ", source_fd, offset, SUPER_SIZE, 0))
        except OSError as error:
            if error.errno not in (errno.EOPNOTSUPP, errno.EXDEV, errno.EINVAL, errno.ENOTTY):
                raise
        else:
            os.fsync(destination_fd)
            return
        cursor = offset
        limit = offset + SUPER_SIZE
        while cursor < limit:
            try:
                data_start = os.lseek(source_fd, cursor, os.SEEK_DATA)
            except OSError as error:
                if error.errno == 6:  # ENXIO: no more allocated data extents
                    break
                raise
            hole_start = min(os.lseek(source_fd, data_start, os.SEEK_HOLE), limit)
            read_at = data_start
            write_at = data_start - offset
            while read_at < hole_start:
                block = os.pread(source_fd, min(CHUNK, hole_start - read_at), read_at)
                if not block:
                    raise RuntimeError("Short read while extracting sparse super range")
                written = os.pwrite(
                    destination_fd, block, write_at
                )
                if written != len(block):
                    raise RuntimeError(
                        "Short write during super extraction"
                    )
                read_at += len(block)
                write_at += len(block)
            cursor = hole_start
        os.fsync(destination_fd)
    finally:
        os.close(source_fd)
        os.close(destination_fd)


def compare_outside_allowed(source, candidate, allowed):
    """Compare all bytes except the explicitly replaced partition ranges."""
    from boot28_eng_assembly_safety import (
        validate_mutation_ranges,
    )

    if (
        source.stat().st_size != RAW_SIZE
        or candidate.stat().st_size != RAW_SIZE
    ):
        raise ValueError("Raw image length changed")

    ordered = validate_mutation_ranges(
        allowed, RAW_SIZE
    )
    digest_source = hashlib.sha256()
    digest_candidate = hashlib.sha256()
    with source.open("rb") as left, candidate.open("rb") as right:
        cursor = 0
        for start, end in ordered + [(RAW_SIZE, RAW_SIZE)]:
            if start < cursor or end < start:
                raise ValueError("Overlapping or invalid mutation ranges")
            while cursor < start:
                count = min(CHUNK, start - cursor)
                a = left.read(count)
                b = right.read(count)
                if len(a) != count or len(b) != count:
                    raise RuntimeError("Short read while checking unchanged disk ranges")
                if a != b:
                    raise RuntimeError(f"Unexpected raw-image change outside allowed ranges at byte {cursor}")
                digest_source.update(a)
                digest_candidate.update(b)
                cursor += count
            if start == RAW_SIZE:
                break
            left.seek(end)
            right.seek(end)
            cursor = end
    return digest_source.hexdigest(), digest_candidate.hexdigest()


def run(args, cwd=None, capture=False):
    print("+", " ".join(map(str, args)), flush=True)
    if capture:
        return subprocess.run(list(map(str, args)), cwd=cwd, check=True,
                              text=True, capture_output=True)
    subprocess.run(list(map(str, args)), cwd=cwd, check=True)
    return None


def logical_partition_range(lpdump, super_image, partition_name):
    text = run([lpdump, super_image], capture=True).stdout
    pattern = re.compile(
        rf"^super:\s+(\d+)\s+\.\.\s+(\d+):\s+{re.escape(partition_name)}\s+\((\d+) sectors\)$",
        re.MULTILINE)
    matches = pattern.findall(text)
    if len(matches) != 1:
        raise SystemExit(f"Could not identify one contiguous {partition_name} extent in source super metadata")
    start_sector, end_sector, extent_sectors = map(int, matches[0])
    if end_sector - start_sector != extent_sectors:
        raise SystemExit(f"Inconsistent {partition_name} extent in source super metadata")
    return start_sector, extent_sectors * SECTOR


def main():
    global SYSTEM_A_START_SECTOR, SYSTEM_A_SIZE, VENDOR_A_START_SECTOR, VENDOR_A_SIZE
    global PRODUCT_A_START_SECTOR, PRODUCT_A_SIZE
    from boot28_logging_partition import (
        GBLOG_SIZE,
        GBLOG_START_SECTOR,
        format_gblog,
        verify_gblog,
    )

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-image", type=Path, required=True)
    parser.add_argument("--system-image", type=Path, required=True)
    parser.add_argument("--product-image", type=Path, required=True,
                        help="Verified ENG product_a candidate")
    parser.add_argument("--vendor-image", type=Path, required=True)
    parser.add_argument("--gbvendor-erofs-image", type=Path, required=True,
                        help="Raw EROFS payload for the physical GBVENDOR partition")
    parser.add_argument("--init-boot-image", type=Path, required=True,
                        help="Rebuilt init_boot_a image including its AVB footer")
    parser.add_argument("--vbmeta-image", type=Path, required=True)
    parser.add_argument("--avb-key", type=Path, required=True)
    parser.add_argument("--avbtool", type=Path, required=True)
    parser.add_argument("--lpdump", type=Path, required=True)
    parser.add_argument("--lpunpack", type=Path, required=True)
    parser.add_argument("--unchanged-image", action="append", default=[],
                        metavar="PARTITION=PATH")
    parser.add_argument("--output", type=Path, required=True)
    for option in (
        "--system-ext-image",
        "--system-report",
        "--product-report",
        "--vendor-report",
        "--system-ext-report",
        "--gbvendor-report",
        "--aosp-out",
        "--build-evidence",
    ):
        parser.add_argument(option, type=Path, required=True)

    parser.add_argument("--init-boot-report", type=Path, required=True)
    parser.add_argument("--vbmeta-report", type=Path, required=True)
    parser.add_argument("--original-vbmeta", type=Path, required=True)

    args = parser.parse_args()

    from boot28_eng_final_assembly import verify_complete_assembly_inputs
    from boot28_eng_provenance import EvidenceError

    try:
        eng_acceptance = verify_complete_assembly_inputs(args)
    except (EvidenceError, OSError, ValueError, KeyError, TypeError) as error:
        raise SystemExit(f"ENG assembly rejected: {error}")

    for name in ("source_image", "system_image", "vendor_image", "system_ext_image",
                 "gbvendor_erofs_image", "vbmeta_image",
                 "avb_key", "avbtool", "lpdump", "lpunpack"):
        path = getattr(args, name).resolve(strict=True)
        if not path.is_file():
            raise SystemExit(f"Expected a regular file: {path}")
        setattr(args, name, path)
    if args.product_image is not None:
        args.product_image = args.product_image.resolve(strict=True)
        if not args.product_image.is_file():
            raise SystemExit(f"Expected a regular product image: {args.product_image}")
    if args.init_boot_image is not None:
        args.init_boot_image = args.init_boot_image.resolve(strict=True)
        if not args.init_boot_image.is_file():
            raise SystemExit(f"Expected a regular init_boot image: {args.init_boot_image}")
    if args.source_image.stat().st_size != RAW_SIZE:
        raise SystemExit(f"Unexpected source image size: {args.source_image.stat().st_size}")
    from boot28_eng_lp_geometry import read_lp_layout as source_lp_layout
    source_layout = source_lp_layout(args.source_image)["partitions"]
    SYSTEM_A_START_SECTOR, SYSTEM_A_SIZE = source_layout["system_a"]
    VENDOR_A_START_SECTOR, VENDOR_A_SIZE = source_layout["vendor_a"]
    PRODUCT_A_START_SECTOR, PRODUCT_A_SIZE = source_layout["product_a"]
    if args.system_image.stat().st_size != SYSTEM_A_SIZE:
        raise SystemExit("system_a image does not fill its declared LP partition capacity")
    if args.vendor_image.stat().st_size != VENDOR_A_SIZE:
        raise SystemExit("vendor_a image does not fill its declared LP partition capacity")
    if args.product_image is not None and args.product_image.stat().st_size != PRODUCT_A_SIZE:
        raise SystemExit("product_a image does not fill its declared LP partition capacity")
    if args.gbvendor_erofs_image.stat().st_size > GBVENDOR_SIZE:
        raise SystemExit("GBVENDOR EROFS image exceeds its declared GPT partition capacity")
    if args.init_boot_image is not None and args.init_boot_image.stat().st_size != INIT_BOOT_A_SIZE:
        raise SystemExit("init_boot image must exactly fill its GPT partition capacity")
    run(["fsck.erofs", "-p", args.gbvendor_erofs_image])
    if args.vbmeta_image.stat().st_size > VBMETA_A_SIZE:
        raise SystemExit("vbmeta_a image exceeds its GPT partition capacity")
    if not args.avb_key.stat().st_mode & 0o077 == 0:
        raise SystemExit("Refusing a development key accessible by group/other users")

    unchanged = {}
    for item in args.unchanged_image:
        if "=" not in item:
            raise SystemExit(f"Expected PARTITION=PATH: {item}")
        name, value = item.split("=", 1)
        path = Path(value).resolve(strict=True)
        if not name or not path.is_file() or name in unchanged:
            raise SystemExit(f"Invalid or duplicate partition image: {item}")
        unchanged[name] = path
    required = {"boot", "init_boot", "pvmfw", "vendor_boot",
                "system_dlkm", "vendor_dlkm"}
    if args.init_boot_image is not None:
        required.remove("init_boot")
    if set(unchanged) != required:
        raise SystemExit(f"Unchanged AVB image set mismatch: {sorted(set(unchanged) ^ required)}")

    from boot28_eng_gpt_readback import (
        readback_physical,
    )

    from boot28_eng_lp_geometry import (
        verify_full_source_bindings,
        read_lp_layout,
    )

    source_binding = verify_full_source_bindings(
        args, unchanged
    )

    output = args.output.resolve()
    if output.exists():
        raise SystemExit(f"Refusing to overwrite existing deployment candidate: {output}")
    from boot28_eng_assembly_safety import (
        storage_budget,
        check_storage,
        validate_mutation_ranges,
    )

    storage_acceptance = check_storage(
        output,
        storage_budget(
            RAW_SIZE,
            SUPER_SIZE,
            GBVENDOR_SIZE,
            source_binding,
        ),
    )

    print(
        "PASS: Assembly storage preflight:",
        round(storage_acceptance["required_bytes"] / 1024**3, 2),
        "GiB required;",
        round(storage_acceptance["available_bytes_at_preflight"] / 1024**3, 2),
        "GiB available",
        flush=True,
    )
    output.mkdir(parents=True)
    raw_candidate = output / "BOOT28-development.raw"
    run(["cp", "--reflink=auto", "--sparse=auto", args.source_image, raw_candidate])
    if raw_candidate.stat().st_size != RAW_SIZE:
        raise SystemExit("CoW image clone has the wrong length")
    source_super = output / "source-super.img"
    clone_super_range(args.source_image, source_super)
    product_start_sector, source_product_size = logical_partition_range(
        args.lpdump, source_super, "product_a")
    if (product_start_sector, source_product_size) != (PRODUCT_A_START_SECTOR, PRODUCT_A_SIZE):
        raise SystemExit("Source product_a extent differs from the supported BOOT28 LP layout")

    system_ext_start_sector, system_ext_size = logical_partition_range(
        args.lpdump, source_super, "system_ext_a"
    )

    if args.system_ext_image.stat().st_size != system_ext_size:
        raise SystemExit("system_ext_a candidate size differs from LP metadata")

    if (
        system_ext_start_sector < 0
        or system_ext_size <= 0
        or system_ext_start_sector * SECTOR + system_ext_size > SUPER_SIZE
    ):
        raise SystemExit("Invalid system_ext_a LP extent")

    for partition_name, expected_start, expected_size in (
        ("system_a", SYSTEM_A_START_SECTOR, SYSTEM_A_SIZE),
        ("vendor_a", VENDOR_A_START_SECTOR, VENDOR_A_SIZE),
    ):
        actual = logical_partition_range(
            args.lpdump, source_super, partition_name
        )

        if actual != (expected_start, expected_size):
            raise SystemExit(
                f"Unsupported LP extent for {partition_name}"
            )

    if [system_ext_start_sector, system_ext_size] != (
        source_binding["logical"]["layout"]["partitions"]["system_ext_a"]
    ):
        raise SystemExit("Native LP extent differs from verified raw metadata")

    super_start = SUPER_START_SECTOR * SECTOR
    system_ext_offset = super_start + system_ext_start_sector * SECTOR
    system_offset = super_start + SYSTEM_A_START_SECTOR * SECTOR
    vendor_offset = super_start + VENDOR_A_START_SECTOR * SECTOR
    product_offset = super_start + product_start_sector * SECTOR
    gbvendor_offset = GBVENDOR_START_SECTOR * SECTOR
    gblog_offset = GBLOG_START_SECTOR * SECTOR
    init_boot_offset = INIT_BOOT_A_START_SECTOR * SECTOR
    vbmeta_offset = VBMETA_A_START_SECTOR * SECTOR
    ext_end = system_ext_offset + system_ext_size

    for start, size in (
        (system_offset, SYSTEM_A_SIZE),
        (vendor_offset, VENDOR_A_SIZE),
        (product_offset, PRODUCT_A_SIZE),
    ):
        if system_ext_offset < start + size and start < ext_end:
            raise SystemExit("system_ext_a overlaps another LP extent")

    allowed = [
        (system_offset, system_offset + SYSTEM_A_SIZE),
        (system_ext_offset, system_ext_offset + system_ext_size),
        (vendor_offset, vendor_offset + VENDOR_A_SIZE),
        (gbvendor_offset, gbvendor_offset + GBVENDOR_SIZE),
        (gblog_offset, gblog_offset + GBLOG_SIZE),
        (vbmeta_offset, vbmeta_offset + VBMETA_A_SIZE),
    ]
    if args.init_boot_image is not None:
        allowed.append((init_boot_offset, init_boot_offset + INIT_BOOT_A_SIZE))
    if args.product_image is not None:
        allowed.append((product_offset, product_offset + PRODUCT_A_SIZE))
    allowed = validate_mutation_ranges(allowed, RAW_SIZE)

    copy_range(args.system_ext_image, raw_candidate, 0,
               system_ext_offset, system_ext_size)

    copy_range(args.system_image, raw_candidate, 0, system_offset, SYSTEM_A_SIZE)
    copy_range(args.vendor_image, raw_candidate, 0, vendor_offset, VENDOR_A_SIZE)
    if args.product_image is not None:
        copy_range(args.product_image, raw_candidate, 0, product_offset, PRODUCT_A_SIZE)
    copy_range(args.gbvendor_erofs_image, raw_candidate, 0, gbvendor_offset,
               args.gbvendor_erofs_image.stat().st_size)
    with raw_candidate.open("r+b") as destination:
        destination.seek(gbvendor_offset + args.gbvendor_erofs_image.stat().st_size)
        destination.write(b"\0" * (GBVENDOR_SIZE - args.gbvendor_erofs_image.stat().st_size))
        destination.flush()
        os.fsync(destination.fileno())
    if args.init_boot_image is not None:
        with raw_candidate.open("r+b") as destination, args.init_boot_image.open("rb") as source:
            destination.seek(init_boot_offset)
            payload = source.read()
            destination.write(payload)
            destination.write(b"\0" * (INIT_BOOT_A_SIZE - len(payload)))
            destination.flush()
            os.fsync(destination.fileno())
    with raw_candidate.open("r+b") as destination, args.vbmeta_image.open("rb") as source:
        destination.seek(vbmeta_offset)
        payload = source.read()
        destination.write(payload)
        destination.write(b"\0" * (VBMETA_A_SIZE - len(payload)))
        destination.flush()
        os.fsync(destination.fileno())

    format_gblog(raw_candidate)
    gblog_record = verify_gblog(raw_candidate)
    _, candidate_outside_sha = compare_outside_allowed(args.source_image, raw_candidate, allowed)
    if digest_range(raw_candidate, system_ext_offset, system_ext_size) != sha256(args.system_ext_image):
        raise SystemExit("system_ext_a readback differs from verified ENG image")

    if digest_range(raw_candidate, system_offset, SYSTEM_A_SIZE) != sha256(args.system_image):
        raise SystemExit("system_a readback differs from signed system image")
    if digest_range(raw_candidate, vendor_offset, VENDOR_A_SIZE) != sha256(args.vendor_image):
        raise SystemExit("vendor_a readback differs from signed vendor image")
    if args.product_image is not None and digest_range(raw_candidate, product_offset, PRODUCT_A_SIZE) != sha256(args.product_image):
        raise SystemExit("product_a readback differs from AVB-footed product image")
    if digest_range(raw_candidate, gbvendor_offset, args.gbvendor_erofs_image.stat().st_size) != sha256(args.gbvendor_erofs_image):
        raise SystemExit("GBVENDOR readback differs from rebuilt EROFS image")
    if digest_range(raw_candidate, gbvendor_offset + args.gbvendor_erofs_image.stat().st_size,
                    GBVENDOR_SIZE - args.gbvendor_erofs_image.stat().st_size) != hashlib.sha256(
                        b"\0" * (GBVENDOR_SIZE - args.gbvendor_erofs_image.stat().st_size)).hexdigest():
        raise SystemExit("GBVENDOR trailing partition padding is not zeroed")
    if args.init_boot_image is not None:
        if digest_range(raw_candidate, init_boot_offset, args.init_boot_image.stat().st_size) != sha256(args.init_boot_image):
            raise SystemExit("init_boot_a readback differs from rebuilt init_boot image")
        if digest_range(raw_candidate, init_boot_offset + args.init_boot_image.stat().st_size,
                        INIT_BOOT_A_SIZE - args.init_boot_image.stat().st_size) != hashlib.sha256(
                            b"\0" * (INIT_BOOT_A_SIZE - args.init_boot_image.stat().st_size)).hexdigest():
            raise SystemExit("init_boot_a trailing partition padding is not zeroed")
    if digest_range(raw_candidate, vbmeta_offset, args.vbmeta_image.stat().st_size) != sha256(args.vbmeta_image):
        raise SystemExit("vbmeta_a readback differs from signed vbmeta image")

    if read_lp_layout(raw_candidate) != source_binding["logical"]["layout"]:
        raise SystemExit("Assembled LP metadata differs from source")

    super_candidate = output / "super.img"
    clone_super_range(raw_candidate, super_candidate)
    gbvendor_readback = output / "GBVENDOR.img"
    gbvendor_readback.touch()
    copy_range(raw_candidate, gbvendor_readback, gbvendor_offset, 0, GBVENDOR_SIZE)
    run(["fsck.erofs", "-p", gbvendor_readback])
    source_lpdump = run([args.lpdump, "-j", source_super], capture=True)
    candidate_lpdump = run([args.lpdump, "-j", super_candidate], capture=True)
    source_metadata = json.loads(source_lpdump.stdout)
    candidate_metadata = json.loads(candidate_lpdump.stdout)
    if source_metadata != candidate_metadata:
        raise SystemExit("LP metadata differs from the selected source image")

    unpacked = output / "partitions"
    unpacked.mkdir()
    run([args.lpunpack, "-p", "system_a", "-p", "vendor_a", "-p", "product_a",
         "-p", "system_ext_a", "-p", "system_dlkm_a", "-p", "vendor_dlkm_a",
         super_candidate, unpacked])
    extracted_hashes = {}
    expected = {
        "system_a": args.system_image,
        "vendor_a": args.vendor_image,
        "product_a": args.product_image,
        "system_ext_a": args.system_ext_image,
        "system_dlkm_a": unchanged["system_dlkm"],
        "vendor_dlkm_a": unchanged["vendor_dlkm"],
    }
    for name, expected_path in expected.items():
        path = unpacked / f"{name}.img"
        if not path.is_file() or path.stat().st_size != expected_path.stat().st_size:
            raise SystemExit(f"LP extraction size mismatch: {name}")
        actual_hash = sha256(path)
        if actual_hash != sha256(expected_path):
            raise SystemExit(f"LP extraction content mismatch: {name}")
        extracted_hashes[name] = actual_hash


    vbmeta_partition, physical_readback = readback_physical(
        args,
        raw_candidate,
        unpacked,
        source_binding,
        eng_acceptance,
    )

    # All AVB aliases refer exclusively to extracted logical images.

    for name in (
        "system",
        "vendor",
        "product",
        "system_ext",
        "system_dlkm",
        "vendor_dlkm",
    ):
        (unpacked / f"{name}.img").symlink_to(
            unpacked / f"{name}_a.img"
        )

    verify = run(["python3", args.avbtool, "verify_image", "--image", vbmeta_partition,
                  "--key", args.avb_key], cwd=output, capture=True)

    try:
        final_acceptance = verify_complete_assembly_inputs(args)
    except (EvidenceError, OSError, ValueError, KeyError, TypeError) as error:
        raise SystemExit(f"Final ENG assembly rejected: {error}")

    if final_acceptance != eng_acceptance:
        raise SystemExit("ENG candidate inputs changed during assembly")

    if verify_full_source_bindings(args, unchanged) != source_binding:
        raise SystemExit(
            "Original GPT or retained source bytes changed"
        )

    report = {
        "format": "BOOT28-Ruby-Android17-HWC3-Minigbm-development-image",
        "build_variant": "eng",
        "eng_partition_acceptance": eng_acceptance,
        "source_gpt_binding": source_binding,
        "storage_preflight": storage_acceptance,
        "mutation_ranges_validated_before_write": True,
        "validated_mutation_ranges": allowed,
        "assembled_partition_signature_verification": "passed",
        "all_lp_metadata_records_verified": True,
        "raw_lp_metadata_preserved": True,
        "retained_logical_source_binding_verified": True,
        "physical_partition_readback": physical_readback,
        "candidate_gpt_matches_source": True,
        "avb_verification_uses_extracted_partitions": True,
        "vbmeta_trailing_padding_verified": True,
        "compiled_artifact_fallback_allowed": False,
        "runtime_verified": False,
        "physical_ps4_verified": False,
        "source_image": str(args.source_image),
        "source_image_sha256": digest_range(args.source_image, 0, RAW_SIZE),
        "candidate_image": str(raw_candidate),
        "candidate_image_sha256": digest_range(raw_candidate, 0, RAW_SIZE),
        "candidate_image_size_bytes": raw_candidate.stat().st_size,
        "candidate_super_image": str(super_candidate),
        "candidate_super_sha256": sha256(super_candidate),
        "source_super_image": str(source_super),
        "source_super_sha256": sha256(source_super),
        "bytes_outside_declared_changed_partition_ranges_unchanged": True,
        "candidate_outside_ranges_sha256": candidate_outside_sha,
        "updated_partition_images": {
            "system_a": {"sha256": sha256(args.system_image), "bytes": SYSTEM_A_SIZE},
            "system_ext_a": {
                "sha256": sha256(args.system_ext_image),
                "bytes": system_ext_size,
            },
            "vendor_a": {"sha256": sha256(args.vendor_image), "bytes": VENDOR_A_SIZE},
            **({"product_a": {"sha256": sha256(args.product_image), "bytes": PRODUCT_A_SIZE}}
               if args.product_image is not None else {}),
            "GBLOG": {**gblog_record, "partition_bytes": GBLOG_SIZE,
                      "purpose": "persistent on-device log capture mounted at /oem/logs"},
            "GBVENDOR": {"sha256": sha256(args.gbvendor_erofs_image),
                         "payload_bytes": args.gbvendor_erofs_image.stat().st_size,
                         "partition_bytes": GBVENDOR_SIZE,
                         "readback_sha256": sha256(gbvendor_readback),
                         "readback_fsck_erofs": "passed"},
            **({"init_boot_a": {"sha256": sha256(args.init_boot_image),
                                "bytes": args.init_boot_image.stat().st_size,
                                "partition_bytes": INIT_BOOT_A_SIZE,
                                "readback_sha256": digest_range(raw_candidate, init_boot_offset,
                                                                 args.init_boot_image.stat().st_size)}}
               if args.init_boot_image is not None else {}),
            "vbmeta_a": {"sha256": sha256(args.vbmeta_image),
                         "payload_bytes": args.vbmeta_image.stat().st_size,
                         "bytes": VBMETA_A_SIZE,
                         "readback_sha256": sha256(vbmeta_partition)},
        },
        "lp_metadata_matches_preserved_candidate": True,
        "lpunpack_partition_sha256": extracted_hashes,
        "avb_verify_image": "passed; new vbmeta signature, changed descriptors, and retained descriptors verified",
        "avb_verify_log": verify.stdout + verify.stderr,
        "physical_storage_written": False,
        "limitations": [
            "This is a local development-signed candidate and is not production trusted",
            "It has not been booted on Android or PS4 hardware",
            "No runtime linker, HWC3 registration, graphics acceleration, or desktop acceptance is claimed",
        ],
    }
    (output / "candidate.json").write_text(json.dumps(report, indent=2) + "\n")
    (output / "avb-verify.log").write_text(verify.stdout + verify.stderr)
    print("Offline BOOT28 candidate assembled:", raw_candidate, flush=True)
    print("Image SHA-256:", report["candidate_image_sha256"], flush=True)


if __name__ == "__main__":
    main()
