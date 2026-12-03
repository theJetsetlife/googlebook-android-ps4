#!/usr/bin/env python3
"""Rebuild the Android 17 Minigbm vendor tar as a Ruby-sized AVB partition.

Run as root to restore the tar's Android ownership and SELinux xattrs. Outputs
are created in a new directory; no block device or existing image is modified.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import tarfile


PARTITION_SIZE = 387_108_864
EPOCH = 1_230_768_000
CHUNK = 1024 * 1024


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(CHUNK), b""):
            digest.update(block)
    return digest.hexdigest()


def run(args, env=None):
    print("+", " ".join(map(str, args)), flush=True)
    subprocess.run(list(map(str, args)), check=True, env=env)


def inventory(root):
    records = {}
    for path in [root, *root.rglob("*")]:
        rel = "." if path == root else path.relative_to(root).as_posix()
        st = path.lstat()
        record = {"uid": st.st_uid, "gid": st.st_gid, "mode": st.st_mode & 0o7777}
        if path.is_symlink():
            record.update(type="symlink", target=os.readlink(path))
        elif path.is_file():
            record.update(type="file", size=st.st_size, sha256=sha256(path))
        elif path.is_dir():
            record.update(type="directory")
        else:
            record.update(type="special", device=st.st_rdev)
        attrs = {}
        for key in sorted(os.listxattr(path, follow_symlinks=False)):
            attrs[key] = os.getxattr(path, key, follow_symlinks=False).hex()
        record["xattrs"] = attrs
        records[rel] = record
    digest = hashlib.sha256(json.dumps(records, sort_keys=True, separators=(",", ":")).encode())
    return records, digest.hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--vendor-tar", type=Path, required=True)
    parser.add_argument("--reference-erofs", type=Path, required=True,
                        help="Ruby HWC3 EROFS image whose filesystem UUID is retained")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--avbtool", type=Path, required=True)
    parser.add_argument("--fec", type=Path, required=True)
    parser.add_argument("--mkfs-erofs", default="mkfs.erofs")
    parser.add_argument("--fsck-erofs", default="fsck.erofs")
    args = parser.parse_args()
    if os.geteuid() != 0:
        raise SystemExit("Run this script through sudo to restore Android metadata")
    for name in ("vendor_tar", "reference_erofs", "avbtool", "fec"):
        path = getattr(args, name).resolve(strict=True)
        if not path.is_file():
            raise SystemExit(f"Expected a regular input file: {path}")
        setattr(args, name, path)
    output = args.output.resolve()
    if output.exists():
        raise SystemExit(f"Refusing to overwrite existing candidate directory: {output}")

    with tarfile.open(args.vendor_tar, "r:*") as archive:
        for member in archive.getmembers():
            name = PurePosixPath(member.name)
            if name.is_absolute() or ".." in name.parts:
                raise SystemExit(f"Unsafe archive path: {member.name}")
            if not (member.isfile() or member.isdir() or member.issym()):
                raise SystemExit(f"Unsupported archive entry: {member.name}")
            if "SCHILY.xattr.security.selinux" not in member.pax_headers:
                raise SystemExit(f"Missing Android SELinux label in archive: {member.name}")

    output.mkdir(parents=True)
    tree = output / "tree"
    tree.mkdir()
    run(["tar", "--xattrs", "--xattrs-include=security.selinux", "--same-owner",
         "--same-permissions", "--numeric-owner", "-xf", args.vendor_tar,
         "-C", tree])
    before, before_digest = inventory(tree)
    if not before or "security.selinux" not in before["."].get("xattrs", {}):
        raise SystemExit("Tar extraction did not restore the root SELinux label")

    uuid_text = subprocess.check_output(["dump.erofs", "-s", str(args.reference_erofs)], text=True)
    uuid_line = next(line for line in uuid_text.splitlines() if line.startswith("Filesystem UUID:"))
    fs_uuid = uuid_line.split(":", 1)[1].strip()
    raw_image = output / "vendor.erofs"
    run([args.mkfs_erofs, "-zlz4hc,12", "-C65536", "-Efragments,dedupe,ztailpacking",
         "-U" + fs_uuid, "-T" + str(EPOCH), "--all-time", "--mount-point=/vendor",
         raw_image, tree])
    run([args.fsck_erofs, raw_image])

    verify_tree = output / "roundtrip"
    run([args.fsck_erofs, "--extract=" + str(verify_tree), "--preserve", "--xattrs", raw_image])
    after, after_digest = inventory(verify_tree)
    if before != after:
        missing = sorted(before.keys() - after.keys())
        extra = sorted(after.keys() - before.keys())
        changed = sorted(key for key in before.keys() & after.keys() if before[key] != after[key])
        raise SystemExit(json.dumps({"missing": missing[:20], "extra": extra[:20],
                                     "changed": changed[:20]}, indent=2))
    shutil.rmtree(verify_tree)

    image = output / "vendor-a-avb.img"
    shutil.copyfile(raw_image, image)
    salt = hashlib.sha256((sha256(raw_image) + "\n" + sha256(args.vendor_tar)).encode()).hexdigest()
    environment = os.environ.copy()
    environment["PATH"] = str(args.fec.parent) + os.pathsep + environment.get("PATH", "")
    avb_command = ["python3", args.avbtool, "add_hashtree_footer", "--image", image,
                   "--partition_name", "vendor", "--partition_size", str(PARTITION_SIZE),
                   "--hash_algorithm", "sha256", "--salt", salt]
    print("+", " ".join(map(str, avb_command)), flush=True)
    subprocess.run(avb_command, check=True, env=environment)
    if image.stat().st_size != PARTITION_SIZE:
        raise SystemExit(f"AVB vendor image is {image.stat().st_size} bytes, expected {PARTITION_SIZE}")
    avb_info = subprocess.check_output(
        ["python3", args.avbtool, "info_image", "--image", str(image)], text=True)
    if "Partition Name:        vendor" not in avb_info or "Root Digest:" not in avb_info:
        raise SystemExit("Generated AVB vendor image lacks a vendor hashtree descriptor")

    report = {
        "format": "BOOT28-Android17-Minigbm-vendor-a-development-candidate",
        "signed_or_avb_verified": False,
        "physical_storage_written": False,
        "source_vendor_tar": str(args.vendor_tar),
        "source_vendor_tar_sha256": sha256(args.vendor_tar),
        "reference_erofs": str(args.reference_erofs),
        "filesystem_uuid": fs_uuid,
        "partition_size_bytes": PARTITION_SIZE,
        "archive_entries": len(before),
        "source_tree_inventory_sha256": before_digest,
        "roundtrip_tree_inventory_sha256": after_digest,
        "erofs_image": {"path": str(raw_image), "size_bytes": raw_image.stat().st_size,
                        "sha256": sha256(raw_image)},
        "vendor_partition_image": {"path": str(image), "size_bytes": image.stat().st_size,
                                   "sha256": sha256(image), "avb_salt": salt,
                                   "avb_info": avb_info},
        "limitations": [
            "Top-level vbmeta_a has not been rebuilt and development-signed",
            "The candidate has not been inserted into super or booted",
            "Android runtime and PS4 hardware are not tested",
        ],
    }
    (output / "candidate.json").write_text(json.dumps(report, indent=2) + "\n")
    print("Vendor candidate written:", output, flush=True)
    print("vendor-a-avb.img SHA-256:", report["vendor_partition_image"]["sha256"], flush=True)


if __name__ == "__main__":
    main()
