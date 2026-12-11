#!/usr/bin/env python3
"""Replace init in Ruby's Android 17 init_boot ramdisk and rebuild its AVB footer."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shlex
import stat
import subprocess

from boot28_eng_init_boot import (
    verify_inputs,
    select_native_ramdisk,
)

from boot28_eng_ramdisk_archive import (
    decode_image,
    parse_cpio,
)



def sha256(data):
    return hashlib.sha256(data).hexdigest()


def run(args, *, capture=False):
    print("+", " ".join(map(str, args)), flush=True)
    return subprocess.run(list(map(str, args)), check=True, text=True,
                          capture_output=capture)


def replace_newc_init(cpio_data, init_data, *, allow_insert=False):
    output = bytearray()
    offset = 0
    replaced = 0
    last_trailer_offset = None
    while offset + 110 <= len(cpio_data):
        if not any(cpio_data[offset:]):
            break
        while offset < len(cpio_data) and cpio_data[offset] == 0:
            offset += 1
        if offset + 110 > len(cpio_data):
            break
        start = offset
        magic = cpio_data[offset:offset + 6]
        if magic not in (b"070701", b"070702"):
            raise ValueError(f"unsupported CPIO entry magic at {offset}: {magic!r}")
        offset += 6
        fields = [int(cpio_data[offset + i * 8:offset + (i + 1) * 8], 16)
                  for i in range(13)]
        offset += 13 * 8
        namesize = fields[11]
        filesize = fields[6]
        name_end = offset + namesize
        if namesize < 1 or name_end > len(cpio_data):
            raise ValueError("invalid CPIO name size")
        name_bytes = cpio_data[offset:name_end]
        if not name_bytes.endswith(b"\0"):
            raise ValueError("CPIO filename is not NUL terminated")
        name = name_bytes[:-1].decode("utf-8")
        offset = (name_end + 3) & ~3
        data_end = offset + filesize
        if data_end > len(cpio_data):
            raise ValueError(f"truncated CPIO payload: {name}")
        payload = cpio_data[offset:data_end]
        offset = (data_end + 3) & ~3
        if name == "TRAILER!!!":
            last_trailer_offset = len(output)
            output.extend(cpio_data[start:offset])
            continue
        if name == "init":
            if stat.S_IFMT(fields[1]) != stat.S_IFREG:
                raise ValueError("init entry is not a regular file")
            if fields[2] != 0 or fields[3] != 0 or stat.S_IMODE(fields[1]) != 0o750:
                raise ValueError("unexpected init ownership or mode in original ramdisk")
            fields[6] = len(init_data)
            if magic == b"070702":
                fields[12] = sum(init_data) & 0xffffffff
            output.extend(magic)
            output.extend(b"".join(f"{field:08x}".encode("ascii") for field in fields))
            output.extend(name_bytes)
            output.extend(b"\0" * ((-len(output)) & 3))
            output.extend(init_data)
            output.extend(b"\0" * ((-len(output)) & 3))
            replaced += 1
        else:
            output.extend(cpio_data[start:offset])
    if last_trailer_offset is None:
        raise ValueError("CPIO trailer not found")
    if allow_insert and replaced == 0:
        if last_trailer_offset is None:
            raise ValueError("no CPIO trailer found for inserted init")
        entry_name = b"init\0"
        fields = [0x7fffffff, stat.S_IFREG | 0o750, 0, 0, 1, 0,
                  len(init_data), 0, 0, 0, 0, len(entry_name), 0]
        entry = bytearray(b"070701")
        entry.extend(b"".join(f"{field:08x}".encode("ascii") for field in fields))
        entry.extend(entry_name)
        entry.extend(b"\0" * ((-len(entry)) & 3))
        entry.extend(init_data)
        entry.extend(b"\0" * ((-len(entry)) & 3))
        output[last_trailer_offset:last_trailer_offset] = entry
    elif replaced != 1:
        raise ValueError(f"expected one root init entry, replaced {replaced}")
    output.extend(b"\0" * ((-len(output)) & 511))
    return bytes(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-init-boot", type=Path, required=True)
    parser.add_argument("--init-binary", type=Path, required=True)
    parser.add_argument("--unpack-bootimg", type=Path, required=True)
    parser.add_argument("--mkbootimg", type=Path, required=True)
    parser.add_argument("--avbtool", type=Path, required=True)
    parser.add_argument("--probe-initramfs", type=Path,
                        help="optional QEMU probe ramdisk to receive the Jaguar init entry")
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument(
        "--aosp-out", type=Path, required=True
    )
    parser.add_argument(
        "--build-evidence", type=Path, required=True
    )
    parser.add_argument(
        "--ruby-retention-policy", type=Path, required=True
    )

    args = parser.parse_args()

    if args.probe_initramfs is not None:
        raise SystemExit(
            "Legacy probe ramdisk replacement is not accepted "
            "by the strict ENG packaging pipeline"
        )

    eng_provenance = verify_inputs(args)

    for name in ("source_init_boot", "init_binary", "unpack_bootimg", "mkbootimg", "avbtool"):
        value = getattr(args, name).resolve(strict=True)
        if not value.is_file():
            raise SystemExit(f"Expected a regular file: {value}")
        setattr(args, name, value)
    if args.probe_initramfs is not None:
        args.probe_initramfs = args.probe_initramfs.resolve(strict=True)
        if not args.probe_initramfs.is_file():
            raise SystemExit(f"Expected a regular QEMU probe initramfs: {args.probe_initramfs}")
    output = args.output_dir.resolve()
    program_headers = run(["readelf", "-lW", args.init_binary], capture=True).stdout
    dynamic_tags = run(["readelf", "-dW", args.init_binary], capture=True).stdout
    if re.search(r"^\s*INTERP\s", program_headers, re.MULTILINE) or "(NEEDED)" in dynamic_tags:
        raise SystemExit("Ramdisk init must be static: use init_first_stage, not init_second_stage")
    if output.exists():
        raise SystemExit(f"Refusing to overwrite existing output directory: {output}")
    output.mkdir(parents=True)
    unpacked = output / "unpacked"
    unpacked.mkdir()

    run(["python3", args.unpack_bootimg, "--boot_img", args.source_init_boot,
         "--out", unpacked])
    mkboot_args = shlex.split(run(["python3", args.unpack_bootimg, "--boot_img", args.source_init_boot,
                                   "--format", "mkbootimg"], capture=True).stdout)
    original_info = run(["python3", args.avbtool, "info_image", "--image", args.source_init_boot],
                        capture=True).stdout
    original_size = int(re.search(r"Original image size:\s+(\d+) bytes", original_info).group(1))
    for option, value in (("--kernel", unpacked / "kernel"),
                          ("--ramdisk", unpacked / "ramdisk")):
        index = mkboot_args.index(option)
        mkboot_args[index + 1] = str(value)

    baseline = output / "init_boot-reconstructed-original.raw"
    run(["python3", args.mkbootimg, *mkboot_args, "--output", baseline])
    source_bytes = args.source_init_boot.read_bytes()
    if baseline.stat().st_size != original_size or baseline.read_bytes() != source_bytes[:original_size]:
        raise SystemExit("Unmodified init_boot cannot be reconstructed byte-for-byte")

    source_ramdisk = (unpacked / "ramdisk").read_bytes()
    is_legacy_lz4 = source_ramdisk.startswith(b"\x02\x21\x4c\x18")
    cpio_data = subprocess.run(["lz4", "-dc", unpacked / "ramdisk"],
                               check=True, capture_output=True).stdout
    original_init = None
    offset = 0
    while offset + 110 <= len(cpio_data):
        magic = cpio_data[offset:offset + 6]
        if magic not in (b"070701", b"070702"):
            raise SystemExit("Unsupported CPIO archive format")
        fields = [int(cpio_data[offset + 6 + i * 8:offset + 14 + i * 8], 16)
                  for i in range(13)]
        name_start = offset + 110
        name_end = name_start + fields[11]
        name = cpio_data[name_start:name_end - 1].decode("utf-8")
        data_start = (name_end + 3) & ~3
        data_end = data_start + fields[6]
        if name == "init":
            original_init = cpio_data[data_start:data_end]
            break
        if name == "TRAILER!!!":
            break
        offset = (data_end + 3) & ~3
    if original_init is None:
        raise SystemExit("Root init not found in init_boot ramdisk")

    new_init = args.init_binary.read_bytes()
    compiled_cpio, compiled_compression = decode_image(
        Path(eng_provenance["compiled_ramdisk"])
    )

    rewritten_cpio, merge_report = select_native_ramdisk(
        cpio_data,
        compiled_cpio,
        eng_provenance["retained_entries"],
    )

    if parse_cpio(rewritten_cpio)["init"]["sha256"] != sha256(new_init):
        raise SystemExit("Merged first-stage init differs from ENG binary")
    compressed = subprocess.run(["lz4", "-l", "-12", "-c"], input=rewritten_cpio,
                                check=True, capture_output=True).stdout if is_legacy_lz4 else \
        subprocess.run(["lz4", "-12", "-c"], input=rewritten_cpio,
                       check=True, capture_output=True).stdout
    ramdisk = output / "ramdisk"
    ramdisk.write_bytes(compressed)
    mkboot_args[mkboot_args.index("--ramdisk") + 1] = str(ramdisk)
    raw_boot = output / "init_boot.raw"

    salt_match = re.search(r"Salt:\s+([0-9a-f]+)", original_info)
    if not salt_match:
        raise SystemExit("Could not read original init_boot AVB salt")
    from boot28_eng_provenance import EngEvidence

    from boot28_eng_avb_properties import (
        native_boot_snapshot,
        boot_patch_month,
        read_init_boot_properties,
        reconcile_init_boot_properties,
    )

    property_evidence = EngEvidence(
        args.aosp_out,
        args.build_evidence,
    )

    native_snapshot = native_boot_snapshot(
        property_evidence
    )

    # Original header reconstruction above remains byte-exact; only the
    # new native derivative declares the native platform SPL month.
    mkboot_args[mkboot_args.index("--os_patch_level") + 1] = boot_patch_month(native_snapshot)
    run(["python3", args.mkbootimg, *mkboot_args, "--output", raw_boot])

    original_footer_properties = read_init_boot_properties(
        args.avbtool,
        args.source_init_boot,
    )

    expected_footer_properties, footer_property_origins = (
        reconcile_init_boot_properties(
            original_footer_properties,
            native_snapshot,
        )
    )

    properties = [
        (key, value.decode("utf-8"))
        for key, value in sorted(
            expected_footer_properties.items()
        )
    ]
    image = output / "init_boot.img"
    image.write_bytes(raw_boot.read_bytes())
    command = ["python3", args.avbtool, "add_hash_footer", "--image", image,
               "--partition_name", "init_boot", "--partition_size",
               str(args.source_init_boot.stat().st_size), "--hash_algorithm", "sha256",
               "--salt", salt_match.group(1), "--algorithm", "NONE"]
    for key, value in properties:
        command += ["--prop", f"{key}:{value}"]
    run(command)
    if image.stat().st_size != args.source_init_boot.stat().st_size:
        raise SystemExit("Rebuilt init_boot does not match the original partition size")
    run(["python3", args.avbtool, "verify_image", "--image", image])
    final_info = run(["python3", args.avbtool, "info_image", "--image", image], capture=True).stdout

    actual_footer_properties = read_init_boot_properties(
        args.avbtool,
        image,
    )

    if actual_footer_properties != expected_footer_properties:
        raise SystemExit(
            "Internal init_boot AVB properties differ "
            "from native ENG properties"
        )

    if native_boot_snapshot(property_evidence) != native_snapshot:
        raise SystemExit(
            "Native boot properties changed during packaging"
        )
    if "Partition Name:        init_boot" not in final_info:
        raise SystemExit("Rebuilt init_boot footer lacks the init_boot descriptor")

    verification_dir = output / "verified-init-boot"
    verification_dir.mkdir()

    run([
        "python3", args.unpack_bootimg,
        "--boot_img", image,
        "--out", verification_dir,
    ])

    verified_cpio, verified_compression = decode_image(
        verification_dir / "ramdisk"
    )

    if verified_cpio != rewritten_cpio:
        raise SystemExit(
            "Final init_boot ramdisk differs from verified merged archive"
        )

    if parse_cpio(verified_cpio) != merge_report["final_archive_entries"]:
        raise SystemExit("Final init_boot archive inventory mismatch")

    if verify_inputs(args) != eng_provenance:
        raise SystemExit("ENG ramdisk inputs changed during packaging")

    report = {
        "format": "BOOT28-ENG-init_boot-candidate-v1",
        "build_variant": "eng",
        "eng_provenance": eng_provenance,
        "ramdisk_merge": merge_report,
        "init_boot_image": str(image),
        "compiled_ramdisk_compression": compiled_compression,
        "deployed_ramdisk_compression": verified_compression,
        "deployed_ramdisk_sha256": sha256(verified_cpio),
        "ramdisk_readback_verification": "passed",
        "runtime_verified": False,
        "source_init_boot": str(args.source_init_boot),
        "source_init_boot_sha256": sha256(args.source_init_boot.read_bytes()),
        "init_binary": str(args.init_binary),
        "init_binary_sha256": sha256(new_init),
        "original_init_sha256": sha256(original_init),
        "original_unfootered_image_size": original_size,
        "new_unfootered_image_size": raw_boot.stat().st_size,
        "partition_size": image.stat().st_size,
        "avb_salt": salt_match.group(1),
        "properties": dict(properties),
        "avb_property_inputs": native_snapshot,
        "avb_property_origins": footer_property_origins,
        "internal_avb_property_verification": "passed",
        "original_footer_properties": {
            key: value.decode("utf-8")
            for key, value in sorted(
                original_footer_properties.items()
            )
        },
        "ramdisk_lz4_legacy": is_legacy_lz4,
        "repacked_init_boot_sha256": sha256(image.read_bytes()),
        "internal_avb_verify": "passed",
        "private_key_used": False,
        "physical_storage_written": False,
    }
    if args.probe_initramfs is not None:
        probe_cpio = subprocess.run(["gzip", "-dc", args.probe_initramfs],
                                    check=True, capture_output=True).stdout
        probe_rewritten = replace_newc_init(probe_cpio, new_init, allow_insert=True)
        probe_archive = subprocess.run(["gzip", "-n", "-9", "-c"], input=probe_rewritten,
                                       check=True, capture_output=True).stdout
        probe_output = output / "probe-initramfs.cpio.gz"
        probe_output.write_bytes(probe_archive)
        report["probe_initramfs"] = {
            "source": str(args.probe_initramfs),
            "sha256": sha256(probe_archive),
            "root_init_sha256": sha256(new_init),
            "purpose": "QEMU validation harness only; not the deployable init_boot image",
        }
    (output / "candidate.json").write_text(json.dumps(report, indent=2) + "\n")
    print("Jaguar init_boot candidate:", image, flush=True)
    print("SHA-256:", report["repacked_init_boot_sha256"], flush=True)


if __name__ == "__main__":
    main()
