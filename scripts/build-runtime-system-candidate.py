#!/usr/bin/env python3
"""Rebuild Ruby system_a with the Android 17 runtime APEX and Jaguar linker.

Run as root so fsck.erofs can preserve Android uid/gid, mode and SELinux xattrs.
For unprivileged cleanroom hosts, run under fakeroot and pass --allow-fakeroot.
The script only writes to a new output directory and never touches block devices.
"""
import argparse
import importlib.util
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys


PARTITION_SIZE = 1_133_674_496
EPOCH = 1_230_768_000
SCRIPT_DIR = Path(__file__).resolve().parent

_PRODUCT_HELPERS_SPEC = importlib.util.spec_from_file_location(
    "boot28_product_image_helpers", SCRIPT_DIR / "build-product-partition-candidate.py")
if _PRODUCT_HELPERS_SPEC is None or _PRODUCT_HELPERS_SPEC.loader is None:
    raise RuntimeError("Could not load shared BOOT28 EROFS metadata helpers")
_PRODUCT_HELPERS = importlib.util.module_from_spec(_PRODUCT_HELPERS_SPEC)
sys.modules[_PRODUCT_HELPERS_SPEC.name] = _PRODUCT_HELPERS
_PRODUCT_HELPERS_SPEC.loader.exec_module(_PRODUCT_HELPERS)


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def run(args, *, env=None):
    print("+", " ".join(map(str, args)), flush=True)
    subprocess.run(list(map(str, args)), check=True, env=env)


def captured_or_native_label(path, relative, captured_xattrs):
    if "security.selinux" in captured_xattrs.get(relative, {}):
        return captured_xattrs[relative]["security.selinux"]
    try:
        return os.getxattr(path, "security.selinux", follow_symlinks=False)
    except OSError as error:
        raise SystemExit(f"Missing SELinux label for {path}: {error}") from error


def write_replacement(source, destination, *, relative, uid, gid, mode, label,
                      captured_xattrs, label_is_native):
    original = destination.lstat()
    shutil.copyfile(source, destination, follow_symlinks=False)
    os.chown(destination, uid, gid, follow_symlinks=False)
    os.chmod(destination, mode, follow_symlinks=False)
    os.utime(destination, ns=(original.st_atime_ns, original.st_mtime_ns),
             follow_symlinks=False)
    if label_is_native:
        os.setxattr(destination, "security.selinux", label, follow_symlinks=False)
    else:
        captured_xattrs.setdefault(relative, {})["security.selinux"] = label


def merge_property_data(original, compiled, names):
    selected = {}
    for name in names:
        selected[name] = _PRODUCT_HELPERS.parse_build_property(compiled, name)
    result = original
    for name, value in selected.items():
        result = _PRODUCT_HELPERS.merge_property(result, name, value)
    return result, selected


def parse_add_file(item):
    if "=" not in item:
        raise SystemExit(f"Expected SYSTEM_PATH=SOURCE,UID,GID,MODE,SELINUX_LABEL: {item}")
    target_name, metadata = item.split("=", 1)
    fields = metadata.split(",", 4)
    if len(fields) != 5:
        raise SystemExit(f"Expected SYSTEM_PATH=SOURCE,UID,GID,MODE,SELINUX_LABEL: {item}")
    target = Path(target_name)
    source = Path(fields[0]).expanduser().resolve(strict=True)
    if (target.is_absolute() or ".." in target.parts or not target.parts
            or target.parts[0] != "system" or not source.is_file() or source.is_symlink()):
        raise SystemExit(f"Invalid new system file specification: {item}")
    try:
        uid, gid = int(fields[1]), int(fields[2])
        mode = int(fields[3], 8)
    except ValueError as error:
        raise SystemExit(f"Invalid ownership or mode in new system file: {item}") from error
    label = fields[4].encode("ascii")
    if not label.startswith(b"u:object_r:") or not label.endswith(b":s0"):
        raise SystemExit(f"Invalid SELinux label in new system file: {item}")
    return target, source, uid, gid, mode, label


def parse_add_symlink(item):
    if "=" not in item:
        raise SystemExit(f"Expected SYSTEM_PATH=RELATIVE_TARGET,UID,GID,SELINUX_LABEL: {item}")
    target_name, metadata = item.split("=", 1)
    fields = metadata.split(",", 3)
    if len(fields) != 4:
        raise SystemExit(f"Expected SYSTEM_PATH=RELATIVE_TARGET,UID,GID,SELINUX_LABEL: {item}")
    path = Path(target_name)
    link_target = Path(fields[0])
    if (path.is_absolute() or ".." in path.parts or not path.parts
            or path.parts[0] != "system" or link_target.is_absolute()
            or ".." in link_target.parts):
        raise SystemExit(f"Invalid new system symlink specification: {item}")
    try:
        uid, gid = int(fields[1]), int(fields[2])
    except ValueError as error:
        raise SystemExit(f"Invalid ownership in new system symlink: {item}") from error
    label = fields[3].encode("ascii")
    if not label.startswith(b"u:object_r:") or not label.endswith(b":s0"):
        raise SystemExit(f"Invalid SELinux label in new system symlink: {item}")
    return path, fields[0], uid, gid, label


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
    parser.add_argument("--system-build-prop", type=Path,
                        help="compiled PS4 userdebug system build.prop; only debug properties are merged")
    parser.add_argument("--replace-file", action="append", default=[],
                        metavar="SYSTEM_PATH=SOURCE",
                        help="replace one existing system file while preserving its metadata")
    parser.add_argument("--add-file", action="append", default=[],
                        metavar="SYSTEM_PATH=SOURCE,UID,GID,MODE,SELINUX_LABEL",
                        help="add a compiled file with explicit Android metadata")
    parser.add_argument("--add-symlink", action="append", default=[],
                        metavar="SYSTEM_PATH=TARGET,UID,GID,SELINUX_LABEL",
                        help="add a relative symlink with explicit Android metadata")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--avbtool", type=Path, required=True)
    parser.add_argument("--fec", type=Path, required=True,
                        help="fec host tool used by avbtool")
    parser.add_argument("--mkfs-erofs", default="mkfs.erofs")
    parser.add_argument("--fsck-erofs", default="fsck.erofs")
    parser.add_argument("--resume", action="store_true",
                        help="reuse a completed tree and EROFS image after an AVB-tool failure")
    parser.add_argument("--allow-fakeroot", action="store_true",
                        help="allow fakeroot metadata emulation when FAKEROOTKEY is set")
    args = parser.parse_args()

    if not any((args.runtime_apex, args.bootstrap_linker, args.bootstrap_lib_dir,
                args.init_binary, args.system_build_prop, args.replace_file,
                args.add_file, args.add_symlink)):
        parser.error("Specify at least one replacement")

    fakeroot_active = bool(os.environ.get("FAKEROOTKEY"))
    if os.geteuid() != 0 and not (args.allow_fakeroot and fakeroot_active):
        raise SystemExit(
            "Run this script through sudo, or use fakeroot with --allow-fakeroot"
        )
    for name in ("system_partition", "runtime_apex", "bootstrap_linker", "system_build_prop", "avbtool"):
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
    if args.system_build_prop is not None and not args.system_build_prop.is_file():
        raise SystemExit(f"Expected a regular system build.prop: {args.system_build_prop}")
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
    additions = [parse_add_file(item) for item in args.add_file]
    symlinks = [parse_add_symlink(item) for item in args.add_symlink]
    add_paths = [str(path) for path, *_ in additions] + [str(path) for path, *_ in symlinks]
    if len(set(add_paths)) != len(add_paths):
        raise SystemExit("Duplicate new system file or symlink target")
    if any(str(path) in {str(destination.relative_to(tree)) for _, destination, *_ in replacements}
           for path, *_ in additions + symlinks):
        raise SystemExit("A new system file duplicates a replacement target")
    replacement_records = []
    xattr_mode = "native-security-xattrs"
    captured_xattrs = {}
    xattr_capture_library = None
    source_xattr_sidecar = output / "selinux-source-xattrs.bin"
    verify_xattr_sidecar = output / "selinux-roundtrip-xattrs.bin"
    label_is_native = True
    debug_properties = {}
    if not args.resume:
        if not _PRODUCT_HELPERS.host_supports_security_xattrs(output):
            xattr_capture_library = _PRODUCT_HELPERS.compile_xattr_redirector(output)
            label_is_native = False
            xattr_mode = "security-xattrs-captured-and-restored-through-erofs-pax"
        extract_env = (_PRODUCT_HELPERS.xattr_capture_environment(
            xattr_capture_library, source_xattr_sidecar) if xattr_capture_library else None)
        run([args.fsck_erofs, "--extract=" + str(tree), "--preserve", "--xattrs",
             args.system_partition], env=extract_env)
        if xattr_capture_library is not None:
            captured_xattrs = _PRODUCT_HELPERS.read_xattr_sidecar(source_xattr_sidecar, tree)
        if args.system_build_prop is not None:
            build_prop_path = _PRODUCT_HELPERS.safe_tree_path(
                tree, Path("system/build.prop"))
            if not build_prop_path.is_file() or build_prop_path.is_symlink():
                raise SystemExit("Source system image is missing /system/build.prop")
            original = build_prop_path.lstat()
            label = captured_or_native_label(build_prop_path, "system/build.prop", captured_xattrs)
            merged, debug_properties = merge_property_data(
                build_prop_path.read_bytes(), args.system_build_prop.read_bytes(),
                ("ro.build.type", "ro.debuggable", "ro.secure",
                 "persist.logd.logpersistd", "persist.logd.logpersistd.buffer",
                 "persist.logd.logpersistd.size", "persist.logd.logpersistd.rotate_kbytes"))
            build_prop_path.write_bytes(merged)
            os.chown(build_prop_path, original.st_uid, original.st_gid, follow_symlinks=False)
            os.chmod(build_prop_path, stat.S_IMODE(original.st_mode), follow_symlinks=False)
            os.utime(build_prop_path, ns=(original.st_atime_ns, original.st_mtime_ns),
                     follow_symlinks=False)
            if label_is_native:
                os.setxattr(build_prop_path, "security.selinux", label, follow_symlinks=False)
            else:
                captured_xattrs.setdefault("system/build.prop", {})["security.selinux"] = label
            expected_properties = {
                "ro.build.type": "userdebug",
                "ro.debuggable": "1",
                "ro.secure": "1",
                "persist.logd.logpersistd": "logcatd",
                "persist.logd.logpersistd.buffer": "all",
                "persist.logd.logpersistd.size": "32",
                "persist.logd.logpersistd.rotate_kbytes": "4096",
            }
            if debug_properties != expected_properties:
                raise SystemExit(f"Compiled system debug properties are unexpected: {debug_properties}")
        else:
            debug_properties = {}
        for source, destination, uid, gid, mode in replacements:
            destination = _PRODUCT_HELPERS.safe_tree_path(
                tree, destination.relative_to(tree))
            if not destination.is_file() or destination.is_symlink():
                raise SystemExit(f"Expected existing regular file in Ruby system tree: {destination}")
            relative = destination.relative_to(tree).as_posix()
            label = captured_or_native_label(destination, relative, captured_xattrs)
            write_replacement(source, destination, uid=uid, gid=gid, mode=mode,
                              relative=relative, label=label,
                              captured_xattrs=captured_xattrs,
                              label_is_native=label_is_native)
    else:
        if not tree.is_dir():
            raise SystemExit(f"Cannot resume without staged system tree: {tree}")
        if source_xattr_sidecar.is_file():
            xattr_capture_library = output / "selinux-xattr-capture.so"
            if not xattr_capture_library.is_file():
                raise SystemExit("Resume sidecar exists without its SELinux xattr capture library")
            label_is_native = False
            xattr_mode = "security-xattrs-captured-and-restored-through-erofs-pax"
            captured_xattrs = _PRODUCT_HELPERS.read_xattr_sidecar(source_xattr_sidecar, tree)
        elif not _PRODUCT_HELPERS.host_supports_security_xattrs(output):
            raise SystemExit("Cannot resume system extraction: SELinux xattrs are neither native nor captured")
        if args.system_build_prop is not None:
            prop_path = _PRODUCT_HELPERS.safe_tree_path(
                tree, Path("system/build.prop"))
            if not prop_path.is_file() or prop_path.is_symlink():
                raise SystemExit("Resumed system tree is missing /system/build.prop")
            debug_properties = {
                name: _PRODUCT_HELPERS.parse_build_property(prop_path.read_bytes(), name)
                for name in ("ro.build.type", "ro.debuggable", "ro.secure",
                             "persist.logd.logpersistd", "persist.logd.logpersistd.buffer",
                             "persist.logd.logpersistd.size",
                             "persist.logd.logpersistd.rotate_kbytes")
            }
            expected_properties = {
                "ro.build.type": "userdebug",
                "ro.debuggable": "1",
                "ro.secure": "1",
                "persist.logd.logpersistd": "logcatd",
                "persist.logd.logpersistd.buffer": "all",
                "persist.logd.logpersistd.size": "32",
                "persist.logd.logpersistd.rotate_kbytes": "4096",
            }
            if debug_properties != expected_properties:
                raise SystemExit(f"Resumed system tree lacks userdebug properties: {debug_properties}")
    for source, destination in file_overrides:
        destination = _PRODUCT_HELPERS.safe_tree_path(
            tree, destination.relative_to(tree))
        if not destination.is_file() or destination.is_symlink():
            raise SystemExit(f"Expected existing regular file in Ruby system tree: {destination}")
        original = destination.lstat()
        mode = original.st_mode & 0o7777
        relative = destination.relative_to(tree).as_posix()
        label = captured_or_native_label(destination, relative, captured_xattrs)
        if not args.resume:
            write_replacement(source, destination, relative=relative,
                              uid=original.st_uid, gid=original.st_gid, mode=mode,
                              label=label, captured_xattrs=captured_xattrs,
                              label_is_native=label_is_native)
        replacements.append((source, destination, original.st_uid, original.st_gid, mode))
    addition_records = []
    for relative, source, uid, gid, mode, label in additions:
        destination = _PRODUCT_HELPERS.safe_tree_path(tree, relative)
        if not args.resume:
            if destination.exists() or destination.is_symlink():
                raise SystemExit(f"Refusing to overwrite existing system path: {relative}")
            shutil.copyfile(source, destination)
            os.chown(destination, uid, gid, follow_symlinks=False)
            os.chmod(destination, mode, follow_symlinks=False)
            os.utime(destination, ns=(EPOCH * 1_000_000_000, EPOCH * 1_000_000_000),
                     follow_symlinks=False)
            if label_is_native:
                os.setxattr(destination, "security.selinux", label, follow_symlinks=False)
            else:
                captured_xattrs.setdefault(relative.as_posix(), {})["security.selinux"] = label
        else:
            if not destination.is_file() or destination.is_symlink():
                raise SystemExit(f"Resumed system tree is missing added regular file: {relative}")
            actual = destination.lstat()
            if (sha256(destination) != sha256(source) or
                    (actual.st_uid, actual.st_gid, stat.S_IMODE(actual.st_mode)) !=
                    (uid, gid, mode)):
                raise SystemExit(f"Resumed system addition differs from its source metadata: {relative}")
            if captured_or_native_label(destination, relative.as_posix(), captured_xattrs) != label:
                raise SystemExit(f"Resumed system addition has an unexpected SELinux label: {relative}")
        addition_records.append({
            "path": relative.as_posix(), "kind": "file", "source": str(source),
            "source_sha256": sha256(source), "uid": uid, "gid": gid,
            "mode": oct(mode), "selinux_label": label.decode("ascii"),
        })
    for relative, link_target, uid, gid, label in symlinks:
        destination = _PRODUCT_HELPERS.safe_tree_path(tree, relative)
        if not args.resume:
            if destination.exists() or destination.is_symlink():
                raise SystemExit(f"Refusing to overwrite existing system path: {relative}")
            os.symlink(link_target, destination)
            os.chown(destination, uid, gid, follow_symlinks=False)
            os.utime(destination, ns=(EPOCH * 1_000_000_000, EPOCH * 1_000_000_000),
                     follow_symlinks=False)
            if label_is_native:
                os.setxattr(destination, "security.selinux", label, follow_symlinks=False)
            else:
                captured_xattrs.setdefault(relative.as_posix(), {})["security.selinux"] = label
        else:
            if not destination.is_symlink() or os.readlink(destination) != link_target:
                raise SystemExit(f"Resumed system tree symlink differs from its specification: {relative}")
            actual = destination.lstat()
            if (actual.st_uid, actual.st_gid, stat.S_IMODE(actual.st_mode)) != (uid, gid, 0o777):
                raise SystemExit(f"Resumed system symlink has unexpected ownership or mode: {relative}")
            if captured_or_native_label(destination, relative.as_posix(), captured_xattrs) != label:
                raise SystemExit(f"Resumed system symlink has an unexpected SELinux label: {relative}")
        addition_records.append({
            "path": relative.as_posix(), "kind": "symlink", "target": link_target,
            "uid": uid, "gid": gid, "mode": "0o777",
            "selinux_label": label.decode("ascii"),
        })
    for source, destination, uid, gid, mode in replacements:
        if not destination.is_file() or destination.is_symlink():
            raise SystemExit(f"Expected regular staged file: {destination}")
        if sha256(destination) != sha256(source):
            raise SystemExit(f"Staged file does not match input: {destination}")
        if (os.lstat(destination).st_uid, os.lstat(destination).st_gid,
                os.stat(destination).st_mode & 0o7777) != (uid, gid, mode):
            raise SystemExit(f"Staged file ownership or mode differs: {destination}")
        relative = destination.relative_to(tree).as_posix()
        label = captured_or_native_label(destination, relative, captured_xattrs)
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
        tar_path = output / "system-root.pax.tar"
        _PRODUCT_HELPERS.write_erofs_tar(tree, tar_path, captured_xattrs)
        run([args.mkfs_erofs, "--tar=f", "-zlz4hc,12", "-C65536", "-U" + fs_uuid,
             "-T", str(EPOCH), "--mkfs-time", "--preserve-mtime", "-x2",
             "--mount-point=/", raw_image, tar_path])
    uuid_text = subprocess.check_output(
        ["dump.erofs", "-s", str(raw_image)], text=True)
    uuid_line = next(line for line in uuid_text.splitlines() if line.startswith("Filesystem UUID:"))
    fs_uuid = uuid_line.split(":", 1)[1].strip()
    run([args.fsck_erofs, raw_image])
    verify_tree = output / "system-roundtrip"
    verify_env = (_PRODUCT_HELPERS.xattr_capture_environment(
        xattr_capture_library, verify_xattr_sidecar) if xattr_capture_library else None)
    run([args.fsck_erofs, "--extract=" + str(verify_tree), "--preserve", "--xattrs",
         raw_image], env=verify_env)
    verified_xattrs = (_PRODUCT_HELPERS.read_xattr_sidecar(verify_xattr_sidecar, verify_tree)
                       if xattr_capture_library is not None else {})
    before = _PRODUCT_HELPERS.tree_inventory(tree, captured_xattrs)
    after = _PRODUCT_HELPERS.tree_inventory(verify_tree, verified_xattrs)
    if before != after:
        changed = sorted(path for path in before.keys() & after.keys()
                         if before[path] != after[path])
        raise SystemExit(json.dumps({
            "missing": sorted(before.keys() - after.keys())[:20],
            "extra": sorted(after.keys() - before.keys())[:20],
            "changed": changed[:20],
        }, indent=2))
    shutil.rmtree(verify_tree)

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
        "metadata_execution_mode": "fakeroot" if fakeroot_active else "root",
        "source_system_partition": str(args.system_partition),
        "source_system_partition_sha256": sha256(args.system_partition),
        "filesystem_uuid": fs_uuid,
        "debug_properties": debug_properties if args.system_build_prop is not None else {},
        "host_selinux_xattr_handling": xattr_mode,
        "erofs_metadata_roundtrip": "passed; uid/gid/mode/content/mtime/xattrs match staged tree",
        "partition_size_bytes": PARTITION_SIZE,
        "replacements": replacement_records,
        "additions": addition_records,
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
