#!/usr/bin/env python3
"""Verify file hashes and exclusions in a published BOOT28 artifact bundle."""

import argparse
import hashlib
import json
from pathlib import Path


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path)
    args = parser.parse_args()
    bundle = args.bundle.expanduser().resolve(strict=True)
    manifest_path = bundle / "artifact-manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("format") != "BOOT28-AOSP-compiled-artifact-bundle":
        raise SystemExit("Unrecognized artifact bundle format")
    for flag in ("private_keys_included", "adb_authorization_key_included",
                 "generated_disk_images_included"):
        if manifest.get(flag) is not False:
            raise SystemExit(f"Bundle exclusion flag is not false: {flag}")

    checked = 0
    for record in manifest.get("compiled_artifacts", []):
        relative = Path(record["path"])
        if relative.is_absolute() or ".." in relative.parts:
            raise SystemExit(f"Unsafe artifact path in manifest: {relative}")
        entry = bundle / relative
        if entry.is_symlink() or not entry.is_file():
            raise SystemExit(f"Artifact is missing or is not a regular file: {relative}")
        path = entry.resolve(strict=True)
        if not path.is_relative_to(bundle):
            raise SystemExit(f"Artifact is missing or escapes the bundle: {relative}")
        if path.stat().st_size != record["size_bytes"]:
            raise SystemExit(f"Artifact size mismatch: {relative}")
        if sha256(path) != record["sha256"]:
            raise SystemExit(f"Artifact hash mismatch: {relative}")
        checked += 1

    for record in manifest.get("compiled_symlinks", []):
        relative = Path(record["path"])
        if relative.is_absolute() or ".." in relative.parts:
            raise SystemExit(f"Unsafe symlink path in manifest: {relative}")
        path = bundle / relative
        if not path.is_symlink() or path.readlink().as_posix() != record["target"]:
            raise SystemExit(f"Symlink mismatch: {relative}")
        checked += 1

    for record in manifest.get("build_evidence", {}).values():
        relative = Path(record["path"])
        if relative.is_absolute() or ".." in relative.parts:
            raise SystemExit(f"Unsafe build-evidence path in manifest: {relative}")
        entry = bundle / relative
        if entry.is_symlink() or not entry.is_file():
            raise SystemExit(f"Build evidence is missing or is not a regular file: {relative}")
        path = entry.resolve(strict=True)
        if not path.is_relative_to(bundle):
            raise SystemExit(f"Build evidence is missing or escapes the bundle: {relative}")
        if sha256(path) != record["sha256"]:
            raise SystemExit(f"Build evidence hash mismatch: {relative}")
        checked += 1

    forbidden_names = {"adb_keys", "adbkey", "adbkey.pub", "avb-rsa4096.pem"}
    for path in bundle.rglob("*"):
        if path.name in forbidden_names or path.suffix.lower() in {".raw", ".qcow2", ".pem", ".pk8", ".avbkey"}:
            raise SystemExit(f"Unexpected key or disk-image material: {path.relative_to(bundle)}")
    print(f"Verified {checked} artifact/evidence entries; private keys and disk images are absent.")


if __name__ == "__main__":
    main()
