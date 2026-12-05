#!/usr/bin/env python3
"""Package, verify, or restore the proprietary Ruby base-image release bundle."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
FORMAT = "BOOT28-Ruby-Android17-PS4-image-bundle-v1"
MAX_RELEASE_ASSET_BYTES = 2_000_000_000
DEFAULT_CHUNK_BYTES = 1_500_000_000
VBMETA_A_OFFSET_BYTES = 27_942_912 * 512
VBMETA_A_SIZE_BYTES = 4 * 1024 * 1024
PARTITION_IMAGES = (
    ("partitions/boot.img", "partitions-boot.img", "boot"),
    ("partitions/init_boot.img", "partitions-init_boot.img", "init_boot"),
    ("partitions/pvmfw.img", "partitions-pvmfw.img", "pvmfw"),
    ("partitions/vendor_boot.img", "partitions-vendor_boot.img", "vendor_boot"),
    ("partitions/product_a.img", "partitions-product_a.img", "product_a"),
    ("partitions/system_a.img", "partitions-system_a.img", "system_a"),
    ("partitions/system_dlkm_a.img", "partitions-system_dlkm_a.img", "system_dlkm_a"),
    ("partitions/system_ext_a.img", "partitions-system_ext_a.img", "system_ext_a"),
    ("partitions/vendor_a.img", "partitions-vendor_a.img", "vendor_a"),
    ("partitions/vendor_dlkm_a.img", "partitions-vendor_dlkm_a.img", "vendor_dlkm_a"),
    ("partitions/vbmeta_a.img", "partitions-vbmeta_a.img", "vbmeta_a"),
)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(4 * 1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def safe_relative(value: str) -> Path:
    path = Path(value)
    if path.is_absolute() or ".." in path.parts or not path.parts:
        raise SystemExit(f"Unsafe path in Ruby image lock: {value}")
    return path


def ensure_private_output(path: Path) -> Path:
    output = path.expanduser().resolve()
    if output.is_relative_to(REPOSITORY_ROOT):
        raise SystemExit("Ruby image bytes must be staged outside the Git worktree")
    return output


def read_lock(path: Path) -> dict:
    lock = json.loads(path.read_text(encoding="utf-8"))
    if lock.get("format") != FORMAT:
        raise SystemExit(f"Unsupported Ruby image bundle format in {path}")
    return lock


def input_expected_hashes(candidate_report: dict) -> dict[str, str]:
    expected = {
        "BOOT28-development.raw": candidate_report["candidate_image_sha256"],
        "GBVENDOR.img": candidate_report["updated_partition_images"]["GBVENDOR"]["sha256"],
        "partitions/system_a.img": candidate_report["updated_partition_images"]["system_a"]["sha256"],
        "partitions/vendor_a.img": candidate_report["updated_partition_images"]["vendor_a"]["sha256"],
    }
    for name, digest in candidate_report["lpunpack_partition_sha256"].items():
        expected[f"partitions/{name}.img"] = digest
    return expected


def copy_asset(source: Path, destination: Path) -> dict:
    resolved = source.resolve(strict=True)
    if not resolved.is_file():
        raise SystemExit(f"Required Ruby image input is not a regular file: {source}")
    if resolved.stat().st_size <= 0:
        raise SystemExit(f"Required Ruby image input is empty: {source}")
    if resolved.stat().st_size >= MAX_RELEASE_ASSET_BYTES:
        raise SystemExit(f"Image is too large for one GitHub Free/Pro release asset: {source}")
    source_digest = sha256_file(resolved)
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(resolved, destination)
    destination_digest = sha256_file(destination)
    if destination_digest != source_digest:
        raise SystemExit(f"Copied image did not match its source bytes: {source}")
    return {
        "size_bytes": destination.stat().st_size,
        "sha256": destination_digest,
    }


def package(args) -> None:
    source_root = args.candidate_root.expanduser().resolve(strict=True)
    if not source_root.is_dir():
        raise SystemExit(f"Candidate root is not a directory: {source_root}")
    output = ensure_private_output(args.output)
    if output.exists():
        raise SystemExit(f"Refusing to overwrite an existing image bundle: {output}")
    if output.is_relative_to(source_root):
        raise SystemExit("Image bundle output must not be nested inside its input candidate")
    output.parent.mkdir(parents=True, exist_ok=True)
    if args.chunk_bytes <= 0 or args.chunk_bytes >= MAX_RELEASE_ASSET_BYTES:
        raise SystemExit("Raw image chunk size must be positive and below 2,000,000,000 bytes")
    if not shutil.which("zstd"):
        raise SystemExit("zstd is required to create the checksummed raw-image chunks")
    zstd_version = subprocess.check_output(["zstd", "--version"], text=True).strip()
    if zstd_version.startswith("*** "):
        zstd_version = zstd_version[4:]

    report_path = source_root / "candidate.json"
    if not report_path.is_file():
        raise SystemExit(f"Missing source candidate report: {report_path}")
    report = json.loads(report_path.read_text(encoding="utf-8"))
    expected_hashes = input_expected_hashes(report)
    required = ["BOOT28-development.raw", "GBVENDOR.img"] + [
        source for source, _, _ in PARTITION_IMAGES
    ]
    source_paths = {relative: source_root / relative for relative in required}
    for relative, source in source_paths.items():
        if not source.resolve(strict=True).is_file():
            raise SystemExit(f"Missing required Googlebook/Ruby base image: {source}")
        expected = expected_hashes.get(relative)
        if expected and sha256_file(source.resolve(strict=True)) != expected:
            raise SystemExit(f"Candidate report hash mismatch for {relative}")

    vbmeta_partition = source_paths["partitions/vbmeta_a.img"].resolve(strict=True)
    if vbmeta_partition.stat().st_size != VBMETA_A_SIZE_BYTES:
        raise SystemExit("vbmeta_a input is not the complete 4 MiB GPT partition readback")
    with source_paths["BOOT28-development.raw"].resolve(strict=True).open("rb") as raw:
        raw.seek(VBMETA_A_OFFSET_BYTES)
        vbmeta_readback = raw.read(VBMETA_A_SIZE_BYTES)
    if (len(vbmeta_readback) != VBMETA_A_SIZE_BYTES or
            hashlib.sha256(vbmeta_readback).hexdigest() != sha256_file(vbmeta_partition)):
        raise SystemExit("vbmeta_a image does not match its full GPT partition range in the raw image")

    vbmeta_payload = None
    payload_report = source_root.parent / "vbmeta-signed/candidate.json"
    if payload_report.is_file():
        payload_info = json.loads(payload_report.read_text(encoding="utf-8"))
        if payload_info.get("vbmeta_image_sha256") != report["updated_partition_images"]["vbmeta_a"]["sha256"]:
            raise SystemExit("Signed vbmeta payload report does not match the candidate report")
        vbmeta_payload = {
            "size_bytes": payload_info["vbmeta_image_size_bytes"],
            "sha256": payload_info["vbmeta_image_sha256"],
        }

    needed = sum(path.resolve(strict=True).stat().st_size for path in source_paths.values())
    needed += needed // 10 + 1024**3
    if shutil.disk_usage(output.parent).free < needed:
        raise SystemExit("Insufficient free space for a complete, verified Ruby image bundle")

    output.mkdir(parents=True)
    asset_dir = output / "assets"
    asset_dir.mkdir()
    raw_source = source_paths["BOOT28-development.raw"].resolve(strict=True)
    raw_digest = hashlib.sha256()
    raw_size = raw_source.stat().st_size
    raw_chunks = []
    with raw_source.open("rb") as source:
        offset = 0
        index = 0
        while offset < raw_size:
            length = min(args.chunk_bytes, raw_size - offset)
            name = f"BOOT28-development.raw.part{index:03d}.zst"
            destination = asset_dir / name
            temporary = destination.with_suffix(destination.suffix + ".tmp")
            chunk_digest = hashlib.sha256()
            with temporary.open("wb") as compressed_stream:
                compressor = subprocess.Popen(
                    ["zstd", "-q", "-T0", "-3", "-c"], stdin=subprocess.PIPE,
                    stdout=compressed_stream,
                )
                remaining = length
                try:
                    while remaining:
                        block = source.read(min(4 * 1024 * 1024, remaining))
                        if not block:
                            raise SystemExit("Raw candidate ended before its recorded size")
                        remaining -= len(block)
                        offset += len(block)
                        raw_digest.update(block)
                        chunk_digest.update(block)
                        compressor.stdin.write(block)
                    compressor.stdin.close()
                    if compressor.wait() != 0:
                        raise SystemExit(f"zstd failed while compressing {name}")
                except BaseException:
                    if compressor.poll() is None:
                        compressor.kill()
                        compressor.wait()
                    temporary.unlink(missing_ok=True)
                    raise
            temporary.replace(destination)
            compressed_size = destination.stat().st_size
            if compressed_size >= MAX_RELEASE_ASSET_BYTES:
                raise SystemExit(f"Compressed raw chunk exceeds GitHub release limit: {name}")
            raw_chunks.append({
                "asset": name,
                "offset_bytes": offset - length,
                "uncompressed_size_bytes": length,
                "uncompressed_sha256": chunk_digest.hexdigest(),
                "compressed_size_bytes": compressed_size,
                "compressed_sha256": sha256_file(destination),
            })
            print(f"Packed {name}: {length} source bytes -> {compressed_size} bytes", flush=True)
            index += 1

    raw_sha = raw_digest.hexdigest()
    if raw_sha != report["candidate_image_sha256"]:
        raise SystemExit("Raw candidate changed while its release bundle was being created")

    image_records = []
    extra_sources = [("GBVENDOR.img", "GBVENDOR.img", "physical GBVENDOR Ruby EROFS")]
    extra_sources.extend((source, asset, f"Ruby {partition} partition")
                         for source, asset, partition in PARTITION_IMAGES)
    for relative, asset_name, purpose in extra_sources:
        details = copy_asset(source_paths[relative], asset_dir / asset_name)
        expected = expected_hashes.get(relative)
        if expected and details["sha256"] != expected:
            raise SystemExit(f"Candidate report hash mismatch after packaging {relative}")
        image_records.append({
            "source_path": relative,
            "asset": asset_name,
            "purpose": purpose,
            **details,
        })
        print(f"Packed {asset_name}: {details['size_bytes']} bytes", flush=True)

    lock = {
        "format": FORMAT,
        "bundle_id": args.bundle_id,
        "release_tag": args.release_tag,
        "visibility": "private repository release",
        "source_candidate_format": report.get("format"),
        "source_candidate_report_sha256": sha256_file(report_path),
        "source_vbmeta_signed_payload": vbmeta_payload,
        "vbmeta_partition_readback": {
            "offset_bytes": VBMETA_A_OFFSET_BYTES,
            "size_bytes": VBMETA_A_SIZE_BYTES,
            "sha256": next(item["sha256"] for item in image_records
                           if item["source_path"] == "partitions/vbmeta_a.img"),
            "matches_raw_image_range": True,
            "note": "This is the complete padded GPT partition. The signed vbmeta payload has its own smaller input hash above.",
        },
        "raw_image": {
            "filename": "BOOT28-development.raw",
            "size_bytes": raw_size,
            "sha256": raw_sha,
            "compression": {
                "format": "Zstandard",
                "tool_version": zstd_version,
                "arguments": ["-q", "-T0", "-3", "-c"],
                "chunk_bytes": args.chunk_bytes,
            },
            "chunks": raw_chunks,
        },
        "images": image_records,
        "private_material": {
            "avb_private_key_included": False,
            "adb_private_key_included": False,
        },
    }
    lock_text = json.dumps(lock, indent=2, sort_keys=True) + "\n"
    (output / "ruby-image-bundle.lock.json").write_text(lock_text, encoding="utf-8")
    (output / "README.md").write_text(
        "# BOOT28 proprietary Ruby image inputs\n\n"
        "This private release bundle contains the Googlebook Ruby base image, "
        "the separately mounted GBVENDOR image, and all base partition images "
        "needed to reproduce BOOT28 candidate assembly. The raw image is "
        "stored as independently verified Zstandard chunks. The complete "
        "image set is locked by `ruby-image-bundle.lock.json`.\n\n"
        "These assets are private development inputs. Keep this release and "
        "its downloads inside the project's authorized private GitHub access "
        "boundary. The AVB and ADB private keys are not included.\n"
    )
    lock_output = args.lock_output.expanduser().resolve()
    if not lock_output.is_relative_to(REPOSITORY_ROOT):
        raise SystemExit("The checked-in Ruby image lock must be inside the cleanroom repository")
    lock_output.parent.mkdir(parents=True, exist_ok=True)
    lock_output.write_text(lock_text, encoding="utf-8")
    print(f"Image bundle created at {output}", flush=True)
    print(f"Lock written to {lock_output}", flush=True)


def verify_bundle(bundle_dir: Path, lock_path: Path) -> dict:
    bundle_dir = bundle_dir.expanduser().resolve(strict=True)
    asset_dir = bundle_dir / "assets"
    if not asset_dir.is_dir():
        # Downloaded release assets live flat in the download directory.
        asset_dir = bundle_dir
    lock = read_lock(lock_path.expanduser().resolve(strict=True))
    raw_digest = hashlib.sha256()
    raw_size = 0
    expected_offset = 0
    vbmeta_range = lock.get("vbmeta_partition_readback", {})
    vbmeta_offset = vbmeta_range.get("offset_bytes")
    vbmeta_length = vbmeta_range.get("size_bytes")
    vbmeta_digest = hashlib.sha256()
    vbmeta_bytes = 0
    if (not isinstance(vbmeta_offset, int) or not isinstance(vbmeta_length, int) or
            vbmeta_length <= 0 or vbmeta_range.get("matches_raw_image_range") is not True):
        raise SystemExit("Ruby image lock does not verify the vbmeta partition against the raw image")
    for chunk in lock["raw_image"]["chunks"]:
        if chunk["offset_bytes"] != expected_offset:
            raise SystemExit(f"Raw-image chunks are missing or out of order at {chunk['asset']}")
        path = asset_dir / safe_relative(chunk["asset"])
        if path.is_symlink() or not path.is_file():
            raise SystemExit(f"Missing or redirected raw-image chunk: {chunk['asset']}")
        if path.stat().st_size != chunk["compressed_size_bytes"]:
            raise SystemExit(f"Compressed size mismatch: {chunk['asset']}")
        if sha256_file(path) != chunk["compressed_sha256"]:
            raise SystemExit(f"Compressed SHA-256 mismatch: {chunk['asset']}")
        process = subprocess.Popen(["zstd", "-q", "-d", "-c", str(path)],
                                   stdout=subprocess.PIPE)
        chunk_digest = hashlib.sha256()
        chunk_size = 0
        try:
            while True:
                block = process.stdout.read(4 * 1024 * 1024)
                if not block:
                    break
                chunk_digest.update(block)
                raw_digest.update(block)
                block_start = chunk["offset_bytes"] + chunk_size
                overlap_start = max(block_start, vbmeta_offset)
                overlap_end = min(block_start + len(block), vbmeta_offset + vbmeta_length)
                if overlap_start < overlap_end:
                    vbmeta_digest.update(block[overlap_start - block_start:
                                                overlap_end - block_start])
                    vbmeta_bytes += overlap_end - overlap_start
                chunk_size += len(block)
            status = process.wait()
        except BaseException:
            process.kill()
            process.wait()
            raise
        if status != 0:
            raise SystemExit(f"Cannot decompress raw-image chunk: {chunk['asset']}")
        if chunk_size != chunk["uncompressed_size_bytes"]:
            raise SystemExit(f"Uncompressed size mismatch: {chunk['asset']}")
        if chunk_digest.hexdigest() != chunk["uncompressed_sha256"]:
            raise SystemExit(f"Uncompressed SHA-256 mismatch: {chunk['asset']}")
        raw_size += chunk_size
        expected_offset += chunk_size

    if raw_size != lock["raw_image"]["size_bytes"]:
        raise SystemExit("Reassembled raw-image length does not match the lock")
    if raw_digest.hexdigest() != lock["raw_image"]["sha256"]:
        raise SystemExit("Reassembled raw-image SHA-256 does not match the lock")
    if (vbmeta_bytes != vbmeta_length or
            vbmeta_digest.hexdigest() != vbmeta_range.get("sha256")):
        raise SystemExit("vbmeta partition readback does not match its raw-image range")

    expected_images = {"GBVENDOR.img"} | {source for source, _, _ in PARTITION_IMAGES}
    actual_images = {record["source_path"] for record in lock["images"]}
    if actual_images != expected_images or len(lock["images"]) != len(expected_images):
        raise SystemExit("Ruby image lock does not include every required partition image")
    for record in lock["images"]:
        path = asset_dir / safe_relative(record["asset"])
        if path.is_symlink() or not path.is_file():
            raise SystemExit(f"Missing or redirected Ruby image: {record['asset']}")
        if path.stat().st_size != record["size_bytes"]:
            raise SystemExit(f"Ruby image size mismatch: {record['asset']}")
        if sha256_file(path) != record["sha256"]:
            raise SystemExit(f"Ruby image SHA-256 mismatch: {record['asset']}")
        if (record["source_path"] == "partitions/vbmeta_a.img" and
                record["sha256"] != vbmeta_range["sha256"]):
            raise SystemExit("Locked vbmeta partition file differs from its raw-image range")
    return lock


def verify(args) -> None:
    lock = verify_bundle(args.bundle_dir, args.lock)
    print(
        f"Verified raw image ({lock['raw_image']['size_bytes']} bytes), "
        f"{len(lock['raw_image']['chunks'])} ordered chunks, and "
        f"{len(lock['images'])} complete Ruby partition images."
    )


def restore(args) -> None:
    lock = verify_bundle(args.asset_dir, args.lock)
    bundle_dir = args.asset_dir.expanduser().resolve(strict=True)
    asset_dir = bundle_dir / "assets"
    if not asset_dir.is_dir():
        asset_dir = bundle_dir
    output = ensure_private_output(args.output_dir)
    if output.exists():
        raise SystemExit(f"Refusing to overwrite existing restored Ruby image directory: {output}")
    output.mkdir(parents=True)
    raw_path = output / lock["raw_image"]["filename"]
    raw_digest = hashlib.sha256()
    raw_size = 0
    try:
        with raw_path.open("xb") as destination:
            for chunk in lock["raw_image"]["chunks"]:
                process = subprocess.Popen(
                    ["zstd", "-q", "-d", "-c", str(asset_dir / chunk["asset"])],
                    stdout=subprocess.PIPE,
                )
                chunk_digest = hashlib.sha256()
                chunk_size = 0
                while True:
                    block = process.stdout.read(4 * 1024 * 1024)
                    if not block:
                        break
                    destination.write(block)
                    raw_digest.update(block)
                    chunk_digest.update(block)
                    raw_size += len(block)
                    chunk_size += len(block)
                if process.wait() != 0:
                    raise SystemExit(f"Cannot restore raw image chunk: {chunk['asset']}")
                if (chunk_size != chunk["uncompressed_size_bytes"] or
                        chunk_digest.hexdigest() != chunk["uncompressed_sha256"]):
                    raise SystemExit(f"Raw image chunk changed during restore: {chunk['asset']}")
            destination.flush()
            os.fsync(destination.fileno())
    except BaseException:
        raw_path.unlink(missing_ok=True)
        raise
    if (raw_size != lock["raw_image"]["size_bytes"] or
            raw_digest.hexdigest() != lock["raw_image"]["sha256"]):
        raw_path.unlink(missing_ok=True)
        raise SystemExit("Restored raw image failed final SHA-256/size validation")

    for record in lock["images"]:
        relative = safe_relative(record["source_path"])
        destination = output / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(asset_dir / record["asset"], destination)
        if (destination.stat().st_size != record["size_bytes"] or
                sha256_file(destination) != record["sha256"]):
            raise SystemExit(f"Restored image failed size/SHA-256 validation: {relative}")
    print(f"Verified and restored all locked Ruby images to {output}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    make = subparsers.add_parser("package", help="package a candidate's proprietary inputs")
    make.add_argument("--candidate-root", type=Path, required=True)
    make.add_argument("--output", type=Path, required=True,
                      help="private staging directory outside the Git worktree")
    make.add_argument("--lock-output", type=Path, required=True,
                      help="checked-in cleanroom lock file")
    make.add_argument("--bundle-id", required=True)
    make.add_argument("--release-tag", required=True)
    make.add_argument("--chunk-bytes", type=int, default=DEFAULT_CHUNK_BYTES)
    make.set_defaults(run=package)

    check = subparsers.add_parser("verify", help="verify downloaded release assets")
    check.add_argument("--bundle-dir", type=Path, required=True)
    check.add_argument("--lock", type=Path, required=True)
    check.set_defaults(run=verify)

    rebuild = subparsers.add_parser("restore", help="verify and restore base images")
    rebuild.add_argument("--asset-dir", type=Path, required=True)
    rebuild.add_argument("--lock", type=Path, required=True)
    rebuild.add_argument("--output-dir", type=Path, required=True)
    rebuild.set_defaults(run=restore)

    args = parser.parse_args()
    args.run(args)


if __name__ == "__main__":
    main()
