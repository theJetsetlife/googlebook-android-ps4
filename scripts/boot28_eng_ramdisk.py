#!/usr/bin/env python3
"""Inventory the generated BOOT28 ENG ramdisk staging tree."""

import argparse
import hashlib
import json
import os
import stat
from pathlib import Path

from boot28_eng_ramdisk_archive import verify_archive

FORBIDDEN = {
    "force_debuggable",
    "adb_debug.prop",
    "userdebug_plat_sepolicy.cil",
}


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(
            stream, "sha256"
        ).hexdigest()


def inventory_ramdisk(root, image):
    root = Path(root).absolute()
    image = Path(image).absolute()

    if not root.is_dir() or root.is_symlink():
        raise ValueError("Missing regular ramdisk staging directory")

    if not image.is_file() or image.is_symlink():
        raise ValueError("Missing regular generated ramdisk image")

    if image.stat().st_size == 0:
        raise ValueError("Generated ramdisk image is empty")

    records = {}

    for directory, subdirectories, files in os.walk(
        root, followlinks=False
    ):
        for name in sorted(subdirectories + files):
            path = Path(directory) / name
            relative = path.relative_to(root).as_posix()

            if name in FORBIDDEN:
                raise ValueError(
                    f"Historical debug override prohibited: {relative}"
                )

            info = path.lstat()

            record = {
                "mode": oct(stat.S_IMODE(info.st_mode)),
            }

            if stat.S_ISREG(info.st_mode):
                record.update({
                    "kind": "file",
                    "size": info.st_size,
                    "sha256": sha256(path),
                })

            elif stat.S_ISDIR(info.st_mode):
                record["kind"] = "directory"

            elif stat.S_ISLNK(info.st_mode):
                record.update({
                    "kind": "symlink",
                    "target": os.readlink(path),
                })

            else:
                raise ValueError(
                    f"Unsupported staging entry: {relative}"
                )

            records[relative] = record

    if records.get("init", {}).get("kind") != "file":
        raise ValueError("Missing regular first-stage init")

    if records["init"]["size"] == 0:
        raise ValueError("First-stage init is empty")

    if records.get("debug_ramdisk", {}).get("kind") != "directory":
        raise ValueError("Missing debug_ramdisk mount point")

    return {
        "format": "BOOT28-ENG-ramdisk-staging-inventory-v1",
        "lunch_target": "gb01_ps4-cp2a-eng",
        "ramdisk_image_sha256": sha256(image),
        "ramdisk_image_size": image.stat().st_size,
        "debug_override_allowed": False,
        "archive_contents_verified": False,
        "entries": dict(sorted(records.items())),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)

    for option in ("--root", "--image", "--output"):
        parser.add_argument(option, type=Path, required=True)

    parser.add_argument("--node-list", type=Path)
    args = parser.parse_args()

    try:
        report = inventory_ramdisk(args.root, args.image)

        report.update(
            verify_archive(
                report,
                args.image,
                args.node_list or args.image.parent / "ramdisk_node_list",
            )
        )

        with args.output.open("x") as stream:
            json.dump(report, stream, indent=2)
            stream.write("\n")

    except (ValueError, OSError) as error:
        raise SystemExit(f"Ramdisk inventory rejected: {error}")

    entry_count = len(report["entries"])

    print(
        f"PASS: Inventoried {entry_count} "
        "ENG ramdisk staging entries"
    )


if __name__ == "__main__":
    main()
