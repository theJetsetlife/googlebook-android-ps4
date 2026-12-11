#!/usr/bin/env python3
"""Rebuild Ruby's product EROFS with the compiled BOOT28 ADB setting.

The source partition is read-only. The script extracts its EROFS tree with
ownership and xattrs, adds the Android ADB authorization key, merges the
compiled TCP property into the existing Ruby build.prop, then regenerates the
product AVB hashtree footer. Run as root or under fakeroot so SELinux labels
and file ownership survive extraction and repacking. Only a new output
directory is written.
"""
import argparse
import base64
import errno
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import struct
import subprocess
import tarfile


ADB_PROPERTY = "persist.adb.tcp.port"
ADB_KEYS_SELINUX = b"u:object_r:adb_keys_file:s0"
SELINUX_CAPTURE_PREFIX = "user.boot28."
EPOCH = 1_230_768_000
CHUNK = 1024 * 1024
SCRIPT_DIR = Path(__file__).resolve().parent


class ProductImageError(RuntimeError):
    pass


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(CHUNK), b""):
            digest.update(block)
    return digest.hexdigest()


def run(command, *, capture=False, env=None):
    command = list(map(str, command))
    print("+", " ".join(command), flush=True)
    return subprocess.run(command, check=True, text=True, capture_output=capture, env=env)


def parse_android_adb_keys(data: bytes) -> bytes:
    lines = [line.strip() for line in data.decode("ascii").splitlines() if line.strip()]
    if len(lines) != 1:
        raise ProductImageError("compiled adb_keys must contain exactly one key line")
    fields = lines[0].split()
    if len(fields) < 1:
        raise ProductImageError("compiled adb_keys has no Android public key")
    try:
        payload = base64.b64decode(fields[0], validate=True)
    except (ValueError, base64.binascii.Error) as error:
        raise ProductImageError("compiled adb_keys is not valid base64") from error
    if len(payload) != 524:
        raise ProductImageError("ADB authorization key is not a 2048-bit Android RSA key")
    words, _n0inv = struct.unpack_from("<II", payload)
    exponent = struct.unpack_from("<I", payload, 520)[0]
    if words != 64 or exponent not in (3, 65537):
        raise ProductImageError("ADB authorization key has an unsupported Android RSA layout")
    return data if data.endswith(b"\n") else data + b"\n"


def parse_build_property(data: bytes, name: str) -> str:
    try:
        lines = data.decode("utf-8").splitlines()
    except UnicodeDecodeError as error:
        raise ProductImageError(f"{name} is not UTF-8") from error
    values = []
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        if key.strip() == name:
            values.append(value.strip())
    if not values or len(set(values)) != 1:
        raise ProductImageError(f"{name} must occur with one unambiguous value in the compiled product build.prop")
    return values[0]


def merge_property(data: bytes, name: str, value: str) -> bytes:
    try:
        lines = data.decode("utf-8").splitlines(keepends=True)
    except UnicodeDecodeError as error:
        raise ProductImageError("Ruby product build.prop is not UTF-8") from error
    output = []
    inserted = False
    for line in lines:
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            key = stripped.split("=", 1)[0].strip()
            if key == name:
                if not inserted:
                    output.append(f"{name}={value}\n")
                    inserted = True
                continue
        output.append(line)
    if not inserted:
        if output and not output[-1].endswith(("\n", "\r")):
            output.append("\n")
        output.append(f"{name}={value}\n")
    return "".join(output).encode("utf-8")


def parse_avb_info(text: str):
    def required(pattern, label):
        match = re.search(pattern, text, re.MULTILINE)
        if not match:
            raise ProductImageError(f"could not read {label} from source product AVB footer")
        return match.group(1)

    partition_name = required(r"^\s*Partition Name:\s+(\S+)\s*$", "partition name")
    if partition_name != "product":
        raise ProductImageError(f"source AVB footer describes {partition_name}, not product")
    size = int(required(r"^Image size:\s+(\d+) bytes$", "partition size"))
    original_size = int(required(r"^Original image size:\s+(\d+) bytes$", "original image size"))
    algorithm = required(r"^\s*Hash Algorithm:\s+(\S+)\s*$", "hash algorithm")
    salt = required(r"^\s*Salt:\s+([0-9a-f]+)\s*$", "salt")
    roots = int(required(r"^\s*FEC num roots:\s+(\d+)\s*$", "FEC root count"))
    properties = re.findall(r"^\s*Prop: ([^ ]+) -> '([^']*)'\s*$", text, re.MULTILINE)
    if algorithm != "sha256" or roots <= 0:
        raise ProductImageError("source product AVB hashtree parameters are unsupported")
    if len({key for key, _ in properties}) != len(properties):
        raise ProductImageError("source product AVB footer contains duplicate properties")
    return {
        "partition_size": size,
        "original_image_size": original_size,
        "hash_algorithm": algorithm,
        "salt": salt,
        "fec_num_roots": roots,
        "properties": properties,
    }


def replace_file(path: Path, data: bytes, *, mode=None, selinux=None,
                 selinux_xattr_name="security.selinux"):
    if path.is_symlink():
        raise ProductImageError(f"Refusing to replace symlink in product image: {path}")
    if path.exists() and not path.is_file():
        raise ProductImageError(f"Refusing to replace non-regular product image path: {path}")
    old_stat = path.stat() if path.exists() else None
    if old_stat is None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch(mode=0o644)
        os.chown(path, 0, 0)
        os.chmod(path, 0o644 if mode is None else mode)
    with path.open("wb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    if old_stat is not None:
        os.chown(path, old_stat.st_uid, old_stat.st_gid)
        os.chmod(path, stat.S_IMODE(old_stat.st_mode))
        os.utime(path, ns=(old_stat.st_atime_ns, old_stat.st_mtime_ns))
    if mode is not None:
        os.chmod(path, mode)
    if selinux is not None:
        os.setxattr(path, selinux_xattr_name, selinux, follow_symlinks=False)
    if old_stat is None:
        os.utime(path, ns=(EPOCH * 1_000_000_000, EPOCH * 1_000_000_000),
                 follow_symlinks=False)


def host_supports_security_xattrs(path: Path) -> bool:
    probe = path / ".boot28-security-xattr-probe"
    probe.touch(mode=0o600)
    try:
        label = os.getxattr(path, "security.selinux", follow_symlinks=False)
        os.setxattr(probe, "security.selinux", label, follow_symlinks=False)
        return True
    except OSError as error:
        if error.errno in (errno.EOPNOTSUPP, errno.ENOTSUP, errno.ENODATA):
            return False
        raise
    finally:
        probe.unlink(missing_ok=True)


def compile_xattr_redirector(output: Path) -> Path:
    source = SCRIPT_DIR / "selinux-xattr-capture.c"
    if not source.is_file():
        raise ProductImageError(f"Missing SELinux xattr capture source: {source}")
    library = output / "selinux-xattr-capture.so"
    run(["cc", "-shared", "-fPIC", "-O2", "-Wall", "-Wextra",
         "-o", library, source, "-ldl"])
    return library


def xattr_capture_environment(library: Path, sidecar: Path) -> dict:
    environment = os.environ.copy()
    existing = environment.get("LD_PRELOAD")
    environment["LD_PRELOAD"] = str(library) + (os.pathsep + existing if existing else "")
    environment["BOOT28_XATTR_SIDECAR"] = str(sidecar)
    return environment


def canonical_xattr_name(name: str) -> str:
    if name == SELINUX_CAPTURE_PREFIX + "selinux":
        return "security.selinux"
    if name.startswith(SELINUX_CAPTURE_PREFIX + "security."):
        return name.removeprefix(SELINUX_CAPTURE_PREFIX)
    return name


def read_xattr_sidecar(sidecar: Path, root: Path) -> dict:
    if not sidecar.is_file():
        return {}
    data = sidecar.read_bytes()
    offset = 0
    root_path = Path(os.path.abspath(os.path.normpath(root)))
    captured = {}
    while offset < len(data):
        newline = data.find(b"\n", offset)
        if newline < 0:
            raise ProductImageError(f"Truncated SELinux xattr sidecar: {sidecar}")
        try:
            path_size, name_size, value_size = map(int, data[offset:newline].split())
        except ValueError as error:
            raise ProductImageError(f"Malformed SELinux xattr sidecar: {sidecar}") from error
        offset = newline + 1
        end = offset + path_size
        path_text = os.fsdecode(data[offset:end])
        if end >= len(data) or data[end:end + 1] != b"\n":
            raise ProductImageError(f"Malformed path record in SELinux xattr sidecar: {sidecar}")
        offset = end + 1
        end = offset + name_size
        try:
            name = data[offset:end].decode("ascii")
        except UnicodeDecodeError as error:
            raise ProductImageError(f"Non-ASCII xattr name in sidecar: {sidecar}") from error
        if end >= len(data) or data[end:end + 1] != b"\n":
            raise ProductImageError(f"Malformed xattr name in sidecar: {sidecar}")
        offset = end + 1
        end = offset + value_size
        value = data[offset:end]
        if end >= len(data) or data[end:end + 1] != b"\n":
            raise ProductImageError(f"Malformed xattr value in sidecar: {sidecar}")
        offset = end + 1
        path = Path(os.path.abspath(os.path.normpath(path_text)))
        try:
            relative = path.relative_to(root_path)
        except ValueError as error:
            raise ProductImageError(f"Captured xattr path escapes its extraction root: {path}") from error
        if not name.startswith("security."):
            raise ProductImageError(f"Unexpected xattr in SELinux sidecar: {name}")
        key = "." if not relative.parts else relative.as_posix()
        captured.setdefault(key, {})[name] = value
    return captured


def tree_entries(root: Path):
    yield root
    for directory, subdirectories, files in os.walk(root, topdown=True,
                                                     followlinks=False):
        subdirectories.sort()
        files.sort()
        base = Path(directory)
        yield from (base / name for name in subdirectories)
        yield from (base / name for name in files)


def safe_tree_path(root: Path, relative: Path) -> Path:
    """Resolve an image-tree path without following symlinked directories."""
    relative = Path(relative)
    if relative.is_absolute() or ".." in relative.parts or not relative.parts:
        raise ProductImageError(f"Unsafe image-tree path: {relative}")
    if root.is_symlink() or not root.is_dir():
        raise ProductImageError(f"Image-tree root is not a real directory: {root}")
    current = root
    for part in relative.parts[:-1]:
        current = current / part
        if current.is_symlink() or not current.is_dir():
            raise ProductImageError(f"Image-tree parent is not a real directory: {current}")
    return root / relative


def write_erofs_tar(root: Path, destination: Path, captured_xattrs=None):
    captured_xattrs = captured_xattrs or {}
    with tarfile.open(destination, "w", format=tarfile.PAX_FORMAT) as archive:
        for path in tree_entries(root):
            relative = "." if path == root else path.relative_to(root).as_posix()
            info = archive.gettarinfo(str(path), arcname=relative)
            info.pax_headers = dict(info.pax_headers or {})
            mtime_ns = path.lstat().st_mtime_ns
            mtime_seconds, mtime_fraction = divmod(mtime_ns, 1_000_000_000)
            info.pax_headers["mtime"] = (
                f"{mtime_seconds}.{mtime_fraction:09d}" if mtime_fraction
                else str(mtime_seconds))
            attributes = {}
            for name in os.listxattr(path, follow_symlinks=False):
                target_name = canonical_xattr_name(name)
                attributes[target_name] = os.getxattr(path, name, follow_symlinks=False)
            for name, value in captured_xattrs.get(relative, {}).items():
                if name in attributes and attributes[name] != value:
                    raise ProductImageError(f"Conflicting captured xattr on {relative}: {name}")
                attributes[name] = value
            for name, value in attributes.items():
                key = "LIBARCHIVE.xattr." + name
                info.pax_headers[key] = base64.b64encode(value).decode("ascii")
            if info.isfile():
                with path.open("rb") as stream:
                    archive.addfile(info, stream)
            elif info.isdir() or info.issym() or info.islnk() or info.ischr() or info.isblk() or info.isfifo():
                archive.addfile(info)
            else:
                raise ProductImageError(f"Unsupported filesystem entry in product tree: {relative}")


def tree_inventory(root: Path, captured_xattrs=None):
    captured_xattrs = captured_xattrs or {}
    inventory = {}
    for path in tree_entries(root):
        relative = "." if path == root else path.relative_to(root).as_posix()
        info = path.lstat()
        record = {
            "uid": info.st_uid,
            "gid": info.st_gid,
            "mode": stat.S_IMODE(info.st_mode),
            "mtime_ns": info.st_mtime_ns,
        }
        if stat.S_ISLNK(info.st_mode):
            record.update(type="symlink", target=os.readlink(path))
        elif stat.S_ISREG(info.st_mode):
            record.update(type="file", size=info.st_size, sha256=sha256(path))
        elif stat.S_ISDIR(info.st_mode):
            record.update(type="directory")
        elif stat.S_ISFIFO(info.st_mode):
            record.update(type="fifo")
        elif stat.S_ISCHR(info.st_mode):
            record.update(type="char", device=info.st_rdev)
        elif stat.S_ISBLK(info.st_mode):
            record.update(type="block", device=info.st_rdev)
        else:
            raise ProductImageError(f"Unsupported filesystem entry in product tree: {relative}")
        attrs = {}
        for name in sorted(os.listxattr(path, follow_symlinks=False)):
            canonical = canonical_xattr_name(name)
            attrs[canonical] = os.getxattr(path, name, follow_symlinks=False).hex()
        for name, value in captured_xattrs.get(relative, {}).items():
            if name in attrs and attrs[name] != value.hex():
                raise ProductImageError(f"Conflicting captured xattr on {relative}: {name}")
            attrs[name] = value.hex()
        record["xattrs"] = attrs
        inventory[relative] = record
    return inventory


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-product-image", type=Path, required=True,
                        help="AVB-footed product_a logical partition image")
    parser.add_argument("--adb-keys", type=Path, required=True,
                        help="compiled AOSP system/product/etc/security/adb_keys")
    parser.add_argument("--product-build-prop", type=Path, required=True,
                        help="compiled AOSP product-build.prop for the PS4 eng product")
    parser.add_argument("--avbtool", type=Path, default=Path("avbtool"))
    parser.add_argument("--fec", type=Path, required=True,
                        help="fec host tool used by avbtool")
    parser.add_argument("--fsck-erofs", type=Path, default=Path("fsck.erofs"))
    parser.add_argument("--mkfs-erofs", type=Path, default=Path("mkfs.erofs"))
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--aosp-out", type=Path, required=True)
    parser.add_argument("--build-evidence", type=Path, required=True)
    args = parser.parse_args()

    from boot28_eng_partition_inputs import verify_partition_inputs
    from boot28_eng_provenance import EvidenceError

    try:
        eng_provenance = verify_partition_inputs(args, "product")
    except (EvidenceError, OSError, ValueError) as error:
        raise SystemExit(f"ENG partition input rejected: {error}")

    if os.geteuid() != 0:
        raise SystemExit("Run as root to preserve Android ownership and SELinux xattrs")
    for name in ("source_product_image", "adb_keys", "product_build_prop"):
        path = getattr(args, name).expanduser().resolve(strict=True)
        if not path.is_file():
            raise SystemExit(f"Expected a regular file: {path}")
        setattr(args, name, path)
    for name in ("avbtool", "fec", "fsck_erofs", "mkfs_erofs"):
        value = getattr(args, name)
        if value.parent == Path("."):
            resolved = shutil.which(str(value))
            if not resolved:
                raise SystemExit(f"Required tool not found on PATH: {value}")
            setattr(args, name, Path(resolved).resolve(strict=True))
        else:
            setattr(args, name, value.resolve(strict=True))

    adb_keys = parse_android_adb_keys(args.adb_keys.read_bytes())
    compiled_prop = args.product_build_prop.read_bytes()
    tcp_port = parse_build_property(compiled_prop, ADB_PROPERTY)
    if not tcp_port.isdigit() or not 1 <= int(tcp_port) <= 65535:
        raise SystemExit(f"Invalid compiled {ADB_PROPERTY} value: {tcp_port!r}")
    build_type = parse_build_property(compiled_prop, "ro.build.type")
    if build_type != "eng":
        raise SystemExit(f"Expected compiled PS4 product to be eng, got {build_type!r}")

    output = args.output_dir.expanduser().resolve()
    if output.exists():
        raise SystemExit(f"Refusing to overwrite existing product candidate: {output}")
    output.mkdir(parents=True)
    tree = output / "product-root"
    tree.mkdir()
    source_info = run([args.avbtool, "info_image", "--image", args.source_product_image], capture=True).stdout
    avb = parse_avb_info(source_info)
    if args.source_product_image.stat().st_size != avb["partition_size"]:
        raise SystemExit("Source product image length differs from its AVB partition size")
    erofs_info = subprocess.check_output(["dump.erofs", "-s", str(args.source_product_image)], text=True)
    uuid_match = re.search(r"^Filesystem UUID:\s+(\S+)\s*$", erofs_info, re.MULTILINE)
    if not uuid_match:
        raise ProductImageError("could not read the source product EROFS filesystem UUID")
    filesystem_uuid = uuid_match.group(1)

    xattr_mode = "native-security-xattrs"
    extract_environment = None
    label_xattr_name = "security.selinux"
    source_xattr_sidecar = output / "selinux-source-xattrs.bin"
    verify_xattr_sidecar = output / "selinux-roundtrip-xattrs.bin"
    captured_xattrs = {}
    xattr_capture_library = None
    if not host_supports_security_xattrs(output):
        xattr_capture_library = compile_xattr_redirector(output)
        extract_environment = xattr_capture_environment(xattr_capture_library,
                                                        source_xattr_sidecar)
        label_xattr_name = None
        xattr_mode = "security-xattrs-captured-and-restored-through-erofs-pax"
    run([args.fsck_erofs, "--extract=" + str(tree), "--xattrs", "--preserve-owner",
         "--preserve-perms", "--force", args.source_product_image], env=extract_environment)
    if xattr_capture_library is not None:
        captured_xattrs = read_xattr_sidecar(source_xattr_sidecar, tree)
    build_prop_path = safe_tree_path(tree, Path("etc/build.prop"))
    if not build_prop_path.is_file() or build_prop_path.is_symlink():
        raise SystemExit("Source product image is missing /etc/build.prop")
    build_prop_stat = build_prop_path.stat()
    merged_prop = merge_property(build_prop_path.read_bytes(), ADB_PROPERTY, tcp_port)
    merged_prop = merge_property(merged_prop, "ro.build.type", build_type)
    scoped_type = parse_build_property(compiled_prop, "ro.product.build.type")
    if scoped_type != "eng":
        raise SystemExit("Compiled product partition is not ENG")
    merged_prop = merge_property(
        merged_prop, "ro.product.build.type", scoped_type
    )
    from boot28_eng_native_authority import authoritative
    merged_prop = authoritative(
        build_prop_path.read_bytes(),
        args.product_build_prop.read_bytes(),
        'product',
    )
    replace_file(build_prop_path, merged_prop)
    from boot28_eng_properties import snapshot_properties
    product_property_snapshot = snapshot_properties(
        build_prop_path.read_bytes(),
        "product",
        extra=(ADB_PROPERTY,),
    )
    os.utime(build_prop_path, ns=(build_prop_stat.st_atime_ns, build_prop_stat.st_mtime_ns))

    keys_path = safe_tree_path(tree, Path("etc/security/adb_keys"))
    replace_file(keys_path, adb_keys, mode=0o644,
                 selinux=ADB_KEYS_SELINUX if label_xattr_name else None,
                 selinux_xattr_name=label_xattr_name or "security.selinux")
    if label_xattr_name is None:
        captured_xattrs.setdefault("etc/security/adb_keys", {})["security.selinux"] = ADB_KEYS_SELINUX

    erofs = output / "product.erofs"
    tree_before = tree_inventory(tree, captured_xattrs)
    tar_path = output / "product-root.pax.tar"
    write_erofs_tar(tree, tar_path, captured_xattrs)
    run([args.mkfs_erofs, "--tar=f", "-zlz4hc,12", "-C65536", "-U" + filesystem_uuid,
         "-T", str(EPOCH), "--mkfs-time", "--preserve-mtime", "-x2",
         "--mount-point=/product", erofs, tar_path])
    run([args.fsck_erofs, "-p", erofs])
    verify_tree = output / "product-roundtrip"
    run([args.fsck_erofs, "--extract=" + str(verify_tree), "--xattrs", "--preserve-owner",
         "--preserve-perms", "--force", erofs],
        env=(xattr_capture_environment(xattr_capture_library, verify_xattr_sidecar)
             if xattr_capture_library is not None else None))
    verified_xattrs = (read_xattr_sidecar(verify_xattr_sidecar, verify_tree)
                       if xattr_capture_library is not None else {})
    tree_after = tree_inventory(verify_tree, verified_xattrs)
    if tree_before != tree_after:
        missing = sorted(tree_before.keys() - tree_after.keys())
        extra = sorted(tree_after.keys() - tree_before.keys())
        changed = sorted(key for key in tree_before.keys() & tree_after.keys()
                         if tree_before[key] != tree_after[key])
        raise ProductImageError(json.dumps({"missing": missing[:20], "extra": extra[:20],
                                            "changed": changed[:20]}, indent=2))
    product_image = output / "product.img"
    shutil.copyfile(erofs, product_image)
    command = [args.avbtool, "add_hashtree_footer", "--image", product_image,
               "--partition_name", "product", "--partition_size", str(avb["partition_size"]),
               "--hash_algorithm", avb["hash_algorithm"], "--salt", avb["salt"],
               "--algorithm", "NONE", "--fec_num_roots", str(avb["fec_num_roots"])]
    for key, value in avb["properties"]:
        command += ["--prop", f"{key}:{value}"]
    avb_environment = os.environ.copy()
    avb_environment["PATH"] = (
        str(args.fec.parent)
        + os.pathsep
        + avb_environment.get("PATH", "")
    )
    run(command, env=avb_environment)
    if product_image.stat().st_size != avb["partition_size"]:
        raise SystemExit("Rebuilt product image does not fill its original LP partition")
    run([args.avbtool, "verify_image", "--image", product_image])
    final_info = run([args.avbtool, "info_image", "--image", product_image], capture=True).stdout
    final_avb = parse_avb_info(final_info)
    if final_avb["partition_size"] != avb["partition_size"]:
        raise SystemExit("Rebuilt product AVB footer has an unexpected partition size")
    if final_avb["properties"] != avb["properties"]:
        raise SystemExit("Rebuilt product AVB footer did not preserve the original properties")
    if parse_build_property((tree / "etc/build.prop").read_bytes(), ADB_PROPERTY) != tcp_port:
        raise SystemExit("Merged product build.prop does not contain the compiled ADB TCP property")
    if keys_path.read_bytes() != adb_keys:
        raise SystemExit("Staged product adb_keys differs from the compiled AOSP artifact")
    if label_xattr_name and os.getxattr(keys_path, label_xattr_name) != ADB_KEYS_SELINUX:
        raise SystemExit("Staged product adb_keys has an unexpected SELinux label")
    if not label_xattr_name and captured_xattrs.get("etc/security/adb_keys", {}).get(
            "security.selinux") != ADB_KEYS_SELINUX:
        raise SystemExit("Staged product adb_keys has an unexpected SELinux label")

    try:
        final_provenance = verify_partition_inputs(args, "product")
    except (EvidenceError, OSError, ValueError) as error:
        raise SystemExit(f"Final ENG provenance rejected: {error}")

    if final_provenance != eng_provenance:
        raise SystemExit("ENG inputs changed during partition construction")

    report = {
        "format": "BOOT28-Ruby-product-partition-candidate",
        "eng_provenance": eng_provenance,
        "source_product_image": str(args.source_product_image),
        "source_product_image_sha256": sha256(args.source_product_image),
        "compiled_adb_keys": str(args.adb_keys),
        "compiled_adb_keys_sha256": sha256(args.adb_keys),
        "compiled_product_build_prop": str(args.product_build_prop),
        "compiled_product_build_prop_sha256": sha256(args.product_build_prop),
        "merged_properties": {
            name: product_property_snapshot["properties"][name]
            for name in (
                ADB_PROPERTY,
                "ro.build.type",
                "ro.product.build.type",
            )
        },
        "avb_property_inputs": product_property_snapshot,
        "product_image": str(product_image),
        "product_image_sha256": sha256(product_image),
        "product_image_size_bytes": product_image.stat().st_size,
        "partition_size_bytes": avb["partition_size"],
        "filesystem_uuid": filesystem_uuid,
        "metadata_execution_mode": (
            "fakeroot" if os.environ.get("FAKEROOTKEY") else "root"
        ),
        "mount_point": "/product",
        "erofs_compression": "lz4hc level 12, 64 KiB clusters; LZ4-compatible payloads",
        "source_tree_tar": str(tar_path),
        "source_tree_tar_sha256": sha256(tar_path),
        "host_selinux_xattr_handling": xattr_mode,
        "erofs_xattr_roundtrip": "passed; uid/gid/mode/content/xattrs match staged tree",
        "adb_keys_selinux_label": ADB_KEYS_SELINUX.decode("ascii"),
        "avb_properties_preserved": dict(avb["properties"]),
        "avb_footer_verification": "passed",
        "ownership_and_xattrs_preserved": True,
        "physical_storage_written": False,
        "runtime_verified": False,
    }
    (output / "product-candidate.json").write_text(json.dumps(report, indent=2) + "\n")
    print("Rebuilt product candidate:", product_image, flush=True)
    print("SHA-256:", report["product_image_sha256"], flush=True)


if __name__ == "__main__":
    try:
        main()
    except ProductImageError as error:
        raise SystemExit(str(error)) from error
