#!/usr/bin/env python3
"""Rebuild Ruby system_a with the Android 17 runtime APEX and Jaguar linker.

Run as root so fsck.erofs can preserve Android uid/gid, mode and SELinux xattrs.
The script only writes to a new output directory and never touches block devices.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess


PARTITION_SIZE = 1_133_674_496
EPOCH = 1_230_768_000


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def run(args):
    print("+", " ".join(map(str, args)), flush=True)
    subprocess.run(list(map(str, args)), check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--system-partition", type=Path, required=True,
                        help="unpacked Ruby system_a image, including its AVB hashtree footer")
    parser.add_argument("--runtime-apex", type=Path,
                        help="replace the runtime APEX; omit to retain the source image's APEX")
    parser.add_argument("--bootstrap-linker", type=Path,
                        help="replace the bootstrap linker; omit to retain the source image's linker")
    parser.add_argument("--bootstrap-lib-dir", type=Path,
                        help="Android 17 runtime APEX lib64/bionic directory to stage into system/lib64/bootstrap")
    parser.add_argument("--init-binary", type=Path,
                        help="Jaguar-compiled Android init binary to stage at system/bin/init")
    parser.add_argument("--replace-file", action="append", default=[],
                        metavar="SYSTEM_PATH=SOURCE",
                        help="replace one existing system file while preserving its metadata")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--avbtool", type=Path, required=True)
    parser.add_argument("--fec", type=Path, required=True,
                        help="fec host tool used by avbtool")
    parser.add_argument("--mkfs-erofs", default="mkfs.erofs")
    parser.add_argument("--fsck-erofs", default="fsck.erofs")
    parser.add_argument("--resume", action="store_true",
                        help="reuse a completed tree and EROFS image after an AVB-tool failure")
    args = parser.parse_args()

    if not any((args.runtime_apex, args.bootstrap_linker, args.bootstrap_lib_dir,
                args.init_binary, args.replace_file)):
        parser.error("Specify at least one replacement")

    if os.geteuid() != 0:
        raise SystemExit("Run this script through sudo to preserve Android ownership and SELinux xattrs")
    for name in ("system_partition", "runtime_apex", "bootstrap_linker", "avbtool"):
        if getattr(args, name) is None:
            continue
        path = getattr(args, name).resolve(strict=True)
        if not path.is_file():
            raise SystemExit(f"Expected a regular input file: {path}")
        setattr(args, name, path)
    if args.init_binary is not None:
        args.init_binary = args.init_binary.resolve(strict=True)
        if not args.init_binary.is_file():
            raise SystemExit(f"Expected a regular init binary: {args.init_binary}")
    if args.bootstrap_lib_dir is not None:
        args.bootstrap_lib_dir = args.bootstrap_lib_dir.resolve(strict=True)
        if not args.bootstrap_lib_dir.is_dir():
            raise SystemExit(f"Expected a directory: {args.bootstrap_lib_dir}")
    args.fec = args.fec.resolve(strict=True)
    output = args.output.resolve()
    if output.exists() and not args.resume:
        raise SystemExit(f"Refusing to overwrite existing candidate directory: {output}")
    if not output.exists() and args.resume:
        raise SystemExit(f"Cannot resume; candidate directory does not exist: {output}")
    output.mkdir(parents=True, exist_ok=True)
    tree = output / "tree"
    replacements = []
    if args.runtime_apex is not None:
        replacements.append((args.runtime_apex, tree / "system/apex/com.android.runtime.apex", 0, 0, 0o644))
    if args.bootstrap_linker is not None:
        replacements.append((args.bootstrap_linker, tree / "system/bin/bootstrap/linker64", 0, 2000, 0o755))
    if args.bootstrap_lib_dir is not None:
        for name in ("libc.so", "libdl.so", "libdl_android.so", "libm.so"):
            replacements.append((args.bootstrap_lib_dir / name,
                                 tree / "system/lib64/bootstrap" / name, 0, 0, 0o644))
        for source, destination, _, _, _ in replacements[-4:]:
            if not source.is_file():
                raise SystemExit(f"Missing Android runtime bootstrap library: {source}")
    if args.init_binary is not None:
        replacements.append((args.init_binary, tree / "system/bin/init", 0, 2000, 0o755))
    file_overrides = []
    for item in args.replace_file:
        if "=" not in item:
            raise SystemExit(f"Expected SYSTEM_PATH=SOURCE: {item}")
        target_name, source_name = item.split("=", 1)
        target_relative = Path(target_name)
        source = Path(source_name).resolve(strict=True)
        if (target_relative.is_absolute() or ".." in target_relative.parts
                or not target_relative.parts or target_relative.parts[0] != "system"
                or not source.is_file()):
            raise SystemExit(f"Invalid system file replacement: {item}")
        destination = tree / target_relative
        if any(destination == existing for _, existing, _, _, _ in replacements):
            raise SystemExit(f"Duplicate system replacement target: {target_name}")
        file_overrides.append((source, destination))
    replacement_records = []
    if not args.resume:
        run([args.fsck_erofs, "--extract=" + str(tree), "--preserve", "--xattrs",
             args.system_partition])
        for source, destination, uid, gid, mode in replacements:
            if not destination.is_file() or destination.is_symlink():
                raise SystemExit(f"Expected existing regular file in Ruby system tree: {destination}")
            label = os.getxattr(destination, "security.selinux", follow_symlinks=False)
            shutil.copyfile(source, destination, follow_symlinks=False)
            os.chown(destination, uid, gid, follow_symlinks=False)
            os.chmod(destination, mode, follow_symlinks=False)
            os.setxattr(destination, "security.selinux", label, follow_symlinks=False)
            if os.getxattr(destination, "security.selinux", follow_symlinks=False) != label:
                raise SystemExit(f"SELinux label did not survive replacement: {destination}")
    for source, destination in file_overrides:
        if not destination.is_file() or destination.is_symlink():
            raise SystemExit(f"Expected existing regular file in Ruby system tree: {destination}")
        original = destination.lstat()
        mode = original.st_mode & 0o7777
        label = os.getxattr(destination, "security.selinux", follow_symlinks=False)
        if not args.resume:
            shutil.copyfile(source, destination, follow_symlinks=False)
            os.chown(destination, original.st_uid, original.st_gid, follow_symlinks=False)
            os.chmod(destination, mode, follow_symlinks=False)
            os.setxattr(destination, "security.selinux", label, follow_symlinks=False)
            if os.getxattr(destination, "security.selinux", follow_symlinks=False) != label:
                raise SystemExit(f"SELinux label did not survive replacement: {destination}")
        replacements.append((source, destination, original.st_uid, original.st_gid, mode))
    for source, destination, uid, gid, mode in replacements:
        if not destination.is_file() or destination.is_symlink():
            raise SystemExit(f"Expected regular staged file: {destination}")
        if sha256(destination) != sha256(source):
            raise SystemExit(f"Staged file does not match input: {destination}")
        label = os.getxattr(destination, "security.selinux", follow_symlinks=False)
        if (os.lstat(destination).st_uid, os.lstat(destination).st_gid,
                os.stat(destination).st_mode & 0o7777) != (uid, gid, mode):
            raise SystemExit(f"Staged file ownership or mode differs: {destination}")
        replacement_records.append({
            "path": str(destination.relative_to(tree)),
            "source": str(source),
            "source_sha256": sha256(source),
            "uid": uid,
            "gid": gid,
            "mode": oct(mode),
            "selinux_label": label.decode(),
        })

    raw_image = output / "system-a.erofs"
    if not raw_image.is_file():
        uuid_text = subprocess.check_output(
            ["dump.erofs", "-s", str(args.system_partition)], text=True)
        uuid_line = next(line for line in uuid_text.splitlines() if line.startswith("Filesystem UUID:"))
        fs_uuid = uuid_line.split(":", 1)[1].strip()
        run([args.mkfs_erofs, "-zlz4hc,12", "-C65536", "-Efragments,dedupe,ztailpacking",
             "-U" + fs_uuid, "-T" + str(EPOCH), "--all-time", "--mount-point=/",
             raw_image, tree])
    uuid_text = subprocess.check_output(
        ["dump.erofs", "-s", str(raw_image)], text=True)
    uuid_line = next(line for line in uuid_text.splitlines() if line.startswith("Filesystem UUID:"))
    fs_uuid = uuid_line.split(":", 1)[1].strip()
    run([args.fsck_erofs, raw_image])

    image = output / "system-a-avb.img"
    shutil.copyfile(raw_image, image)
    salt = hashlib.sha256((sha256(raw_image) + "\n" + "\n".join(
        record["source_sha256"] for record in replacement_records)).encode()).hexdigest()
    environment = os.environ.copy()
    environment["PATH"] = str(args.fec.parent) + os.pathsep + environment.get("PATH", "")
    avb_command = ["python3", args.avbtool, "add_hashtree_footer", "--image", image,
                   "--partition_name", "system", "--partition_size", str(PARTITION_SIZE),
                   "--hash_algorithm", "sha256", "--salt", salt]
    print("+", " ".join(map(str, avb_command)), flush=True)
    subprocess.run(avb_command, check=True, env=environment)
    if image.stat().st_size != PARTITION_SIZE:
        raise SystemExit(f"AVB system candidate is {image.stat().st_size} bytes, expected {PARTITION_SIZE}")

    avb_info = subprocess.check_output(
        ["python3", args.avbtool, "info_image", "--image", str(image)], text=True)
    if "Partition Name:        system" not in avb_info or "Root Digest:" not in avb_info:
        raise SystemExit("Generated AVB system image lacks a system hashtree descriptor")
    report = {
        "format": "BOOT28-Ruby-system-a-development-candidate",
        "signed_or_avb_verified": False,
        "physical_storage_written": False,
        "source_system_partition": str(args.system_partition),
        "source_system_partition_sha256": sha256(args.system_partition),
        "filesystem_uuid": fs_uuid,
        "partition_size_bytes": PARTITION_SIZE,
        "replacements": replacement_records,
        "erofs_image": {
            "path": str(raw_image),
            "size_bytes": raw_image.stat().st_size,
            "sha256": sha256(raw_image),
            "compression": "lz4hc level 12, 64 KiB clusters, fragments/dedupe/ztailpacking",
        },
        "system_partition_image": {
            "path": str(image),
            "size_bytes": image.stat().st_size,
            "sha256": sha256(image),
            "avb_partition_name": "system",
            "avb_salt": salt,
            "avb_info": avb_info,
        },
        "limitations": [
            "Top-level vbmeta_a has not been rebuilt and development-signed",
            "The candidate has not been inserted into super or booted",
            "Runtime APEX activation and PS4 hardware have not been tested",
        ],
    }
    (output / "candidate.json").write_text(json.dumps(report, indent=2) + "\n")
    print("System candidate written:", output, flush=True)
    print("system-a.img SHA-256:", report["system_partition_image"]["sha256"], flush=True)


if __name__ == "__main__":
    main()
