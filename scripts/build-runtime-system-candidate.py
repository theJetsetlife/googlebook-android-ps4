#!/usr/bin/env python3
"""Rebuild Ruby system_a with native ENG runtime and Jaguar linker updates.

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
import struct
import subprocess
import sys


# system_a takes the size of the source release's partition, checked against the reviewed layouts.
EPOCH = 1_230_768_000
SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
from boot28_eng_lp_geometry import known_sizes  # noqa: E402
BERBERIS_PROPERTIES = {
    "ro.dalvik.vm.native.bridge": "libndk_translation.so",
    "ro.dalvik.vm.isa.arm64": "x86_64",
    "ro.berberis.is_2nd_native_bridge": "true",
    "ro.berberis.version": "16.0.0",
}
BERBERIS_ELF_FILES = {
    "system/lib64/libndk_translation.so": (62, "x86_64"),
    "system/bin/ndk_translation_program_runner_binfmt_misc_arm64": (62, "x86_64"),
    "system/bin/berberis/arm64/app_process64": (183, "aarch64"),
    "system/bin/berberis/arm64/linker64": (183, "aarch64"),
    "system/lib64/berberis/arm64/libc.so": (183, "aarch64"),
}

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


def verify_berberis_candidate(tree, build_prop):
    """Fail closed unless the final system tree has a coherent ARM64 bridge."""
    from boot28_eng_native_authority import parse_properties

    properties = parse_properties(build_prop)
    for name, expected in BERBERIS_PROPERTIES.items():
        actual = properties.get(name)
        if actual != expected:
            raise SystemExit(
                f"ARM64 native-bridge gate failed: {name}={actual!r}, expected {expected!r}"
            )

    readelf = shutil.which("llvm-readelf") or shutil.which("readelf")
    if readelf is None:
        raise SystemExit("ARM64 native-bridge gate requires llvm-readelf or readelf")

    files = {}
    bridge_library = None
    for relative, (expected_machine, machine_name) in BERBERIS_ELF_FILES.items():
        path = _PRODUCT_HELPERS.safe_tree_path(tree, Path(relative))
        if path.is_symlink() or not path.is_file():
            raise SystemExit(f"ARM64 native-bridge gate requires regular file: {relative}")
        with path.open("rb") as stream:
            header = stream.read(64)
        if (len(header) < 64 or header[:4] != b"\x7fELF"
                or header[4] != 2 or header[5] != 1):
            raise SystemExit(f"ARM64 native-bridge gate found non-ELF64/little-endian file: {relative}")
        machine = struct.unpack_from("<H", header, 18)[0]
        if machine != expected_machine:
            raise SystemExit(
                f"ARM64 native-bridge gate found wrong ELF machine for {relative}: {machine}"
            )
        record = {
            "path": relative,
            "size_bytes": path.stat().st_size,
            "sha256": sha256(path),
            "elf_class": "ELF64",
            "elf_machine": machine_name,
        }
        files[relative] = record
        if relative == "system/lib64/libndk_translation.so":
            bridge_library = path

    symbol_output = subprocess.run(
        [readelf, "--dyn-syms", "--wide", str(bridge_library)],
        check=True, capture_output=True, text=True,
    ).stdout
    exported = False
    for line in symbol_output.splitlines():
        columns = line.split()
        if (columns and columns[-1].split("@", 1)[0] == "NativeBridgeItf"
                and "OBJECT" in columns and "UND" not in columns
                and ("GLOBAL" in columns or "WEAK" in columns)):
            exported = True
            break
    if not exported:
        raise SystemExit(
            "ARM64 native-bridge gate: libndk_translation.so does not export NativeBridgeItf"
        )
    files["system/lib64/libndk_translation.so"]["exports_NativeBridgeItf"] = True

    init_relative = "system/etc/init/berberis_arm_or_arm64.rc"
    init_path = _PRODUCT_HELPERS.safe_tree_path(tree, Path(init_relative))
    if init_path.is_symlink() or not init_path.is_file():
        raise SystemExit(f"ARM64 native-bridge gate requires regular file: {init_relative}")
    init_text = init_path.read_text(encoding="utf-8")
    required_init = (
        "mount binfmt_misc binfmt_misc /proc/sys/fs/binfmt_misc",
        "on property:ro.dalvik.vm.native.bridge=libndk_translation.so && property:ro.dalvik.vm.isa.arm64=x86_64",
        "copy /system/etc/binfmt_misc/arm64_exe /proc/sys/fs/binfmt_misc/register",
        "copy /system/etc/binfmt_misc/arm64_dyn /proc/sys/fs/binfmt_misc/register",
        "mount none /system/lib64/berberis/arm64 /system/lib64/arm64 bind",
    )
    missing_init = [line for line in required_init if line not in init_text]
    if missing_init:
        raise SystemExit(f"ARM64 native-bridge gate: Berberis init rules are incomplete: {missing_init}")

    binfmt_files = {}
    runner = "/system/bin/ndk_translation_program_runner_binfmt_misc_arm64:P"
    for name in ("arm64_exe", "arm64_dyn"):
        relative = f"system/etc/binfmt_misc/{name}"
        path = _PRODUCT_HELPERS.safe_tree_path(tree, Path(relative))
        if path.is_symlink() or not path.is_file():
            raise SystemExit(f"ARM64 native-bridge gate requires regular file: {relative}")
        contents = path.read_text(encoding="ascii").strip()
        if not contents.startswith(f":{name}:M::") or runner not in contents:
            raise SystemExit(f"ARM64 native-bridge gate found invalid handler in {relative}")
        binfmt_files[relative] = {
            "size_bytes": path.stat().st_size,
            "sha256": sha256(path),
            "handler": contents,
        }

    return {
        "status": "static product and artifact gates passed; runtime acceptance pending",
        "properties": BERBERIS_PROPERTIES,
        "readelf": readelf,
        "files": files,
        "init_rc": {
            "path": init_relative,
            "size_bytes": init_path.stat().st_size,
            "sha256": sha256(init_path),
        },
        "binfmt_handlers": binfmt_files,
        "physical_app_jni_acceptance": "pending G03/G04",
    }


def apply_isa_rewrite(tree, relative, captured_xattrs, label_is_native, scratch, precomputed=None):
    """Rewrite the BMI2 and AVX2 instructions of one system ELF; Jaguar (AMD family 16h) has neither.

    Sites with a bit-identical AVX encoding are patched in place, longer ones jump into stubs in an added
    segment, and the rest stay for the kernel emulator (see boot28_ndk_isa_rewrite.py). The rewrite is
    idempotent so --resume works: the report from the run that rewrote the file is reused when it is
    still on disk and matches the staged file.
    """
    import boot28_ndk_isa_rewrite as isa

    destination = _PRODUCT_HELPERS.safe_tree_path(tree, Path(relative))
    if destination.is_symlink() or not destination.is_file():
        raise SystemExit(f"Jaguar ISA rewrite requires a regular file: {relative}")
    scratch.mkdir(parents=True, exist_ok=True)
    unique = relative.strip("/").replace("/", "__")
    report_path = scratch / (unique + ".isa-rewrite.json")
    if report_path.is_file() and precomputed is None:
        record = json.loads(report_path.read_text())
        if record.get("output_sha256") == sha256(destination):
            record.update(path=relative, status="rewritten_earlier_in_this_output_directory")
            return record
    rewritten = scratch / (unique + ".jaguar")
    if precomputed is not None and precomputed.get("input_sha256") == sha256(destination):
        record = precomputed
    else:
        if not isa.find_sites(destination, True, True):
            return {"path": relative, "status": "already_free_of_bmi2_and_avx2",
                    "sha256": sha256(destination)}
        record = isa.rewrite(str(destination), str(rewritten), str(report_path))
    original = destination.lstat()
    label = captured_or_native_label(destination, relative, captured_xattrs)
    write_replacement(rewritten, destination, relative=relative, uid=original.st_uid,
                      gid=original.st_gid, mode=stat.S_IMODE(original.st_mode), label=label,
                      captured_xattrs=captured_xattrs, label_is_native=label_is_native)
    if sha256(destination) != record["output_sha256"]:
        raise SystemExit(f"Jaguar ISA rewrite did not stage the rewritten file: {relative}")
    if isa.count_remaining(destination).get("bmi2"):
        raise SystemExit(f"Jaguar ISA rewrite left BMI2 instructions in {relative}")
    record.update(path=relative, status="rewritten")
    return record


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
                        help="replace the runtime APEX with verified ENG output's APEX")
    parser.add_argument("--bootstrap-linker", type=Path,
                        help="replace the bootstrap linker with verified ENG output's linker")
    parser.add_argument("--bootstrap-lib-dir", type=Path,
                        help="Android 17 runtime APEX lib64/bionic directory to stage into system/lib64/bootstrap")
    parser.add_argument("--init-binary", type=Path,
                        help="Jaguar-compiled Android init binary to stage at system/bin/init")
    parser.add_argument("--system-build-prop", type=Path, required=True,
                        help="compiled PS4 eng system build.prop; only debug properties are merged")
    parser.add_argument("--replace-file", action="append", default=[],
                        metavar="SYSTEM_PATH=SOURCE",
                        help="replace one existing system file while preserving its metadata")
    parser.add_argument("--add-file", action="append", default=[],
                        metavar="SYSTEM_PATH=SOURCE,UID,GID,MODE,SELINUX_LABEL",
                        help="add a compiled file with explicit Android metadata")
    parser.add_argument("--add-symlink", action="append", default=[],
                        metavar="SYSTEM_PATH=TARGET,UID,GID,SELINUX_LABEL",
                        help="add a relative symlink with explicit Android metadata")
    parser.add_argument("--jaguar-isa-rewrite", "--jaguar-bmi2-rewrite", action="append", default=[],
                        dest="jaguar_isa_rewrite", metavar="SYSTEM_PATH",
                        help="rewrite the BMI2 and AVX2 instructions of one staged x86-64 ELF to "
                             "legacy/AVX sequences (Jaguar has neither extension)")
    parser.add_argument("--jaguar-isa-rewrite-all", action="store_true",
                        help="scan every x86-64 ELF in the staged tree and rewrite each one that holds "
                             "BMI2 or AVX2 instructions (the static recompiler, boot28_static_recompile.py)")
    parser.add_argument("--isa-jobs", type=int, default=4, metavar="N",
                        help="parallel scan and rewrite workers for --jaguar-isa-rewrite-all")
    parser.add_argument("--static-recompile-cache", type=Path,
                        default=Path(__file__).resolve().parents[1] / "work" / "static-recompile-cache",
                        help="scan cache keyed by file hash and tool hash")
    parser.add_argument("--cas-root", type=Path, default=(Path(os.environ["BOOT28_CAS"]) if os.environ.get("BOOT28_CAS") else None),
                        help="content-addressed store: cache recompile results across releases and builds")
    parser.add_argument("--apex-boringssl", action="store_true",
                        help="replace the x86-64-v3 BoringSSL in the Google APEXes listed in "
                             "boot28_eng_apex_boringssl.py with the source-built pair and re-sign them")
    parser.add_argument("--apex-jaguar-rewrite", action="store_true",
                        help="rewrite the BMI2 and AVX2 code inside the Google APEX payloads with the static "
                             "recompiler and repack each changed package (boot28_eng_apex_jaguar.py)")
    parser.add_argument("--apex-key-dir", type=Path,
                        help="engineering APEX key directory for --apex-boringssl and --apex-jaguar-rewrite")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--avbtool", type=Path, required=True)
    parser.add_argument("--fec", type=Path, required=True,
                        help="fec host tool used by avbtool")
    parser.add_argument("--mkfs-erofs", default="mkfs.erofs")
    parser.add_argument("--fsck-erofs", default="fsck.erofs")
    parser.add_argument("--resume", action="store_true",
                        help="disabled pending provenance-bound resume implementation")
    parser.add_argument("--allow-fakeroot", action="store_true",
                        help="allow fakeroot metadata emulation when FAKEROOTKEY is set")
    parser.add_argument("--aosp-out", type=Path, required=True)
    parser.add_argument("--build-evidence", type=Path, required=True)
    args = parser.parse_args()

    from boot28_eng_partition_inputs import verify_partition_inputs
    from boot28_eng_provenance import EvidenceError

    try:
        eng_provenance = verify_partition_inputs(args, "system")
    except (EvidenceError, OSError, ValueError) as error:
        raise SystemExit(f"ENG partition input rejected: {error}")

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
                ("ro.build.type", "ro.system.build.type", "ro.debuggable", "ro.secure",
                 "persist.logd.logpersistd", "persist.logd.logpersistd.buffer",
                 "persist.logd.logpersistd.size", "persist.logd.logpersistd.rotate_kbytes"))
            from boot28_eng_native_authority import authoritative
            merged = authoritative(
                build_prop_path.read_bytes(),
                args.system_build_prop.read_bytes(),
                'system',
            )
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
                "ro.build.type": "eng",
                "ro.system.build.type": "eng",
                "ro.debuggable": "1",
                "ro.secure": "0",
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
                for name in ("ro.build.type", "ro.system.build.type", "ro.debuggable", "ro.secure",
                             "persist.logd.logpersistd", "persist.logd.logpersistd.buffer",
                             "persist.logd.logpersistd.size",
                             "persist.logd.logpersistd.rotate_kbytes")
            }
            expected_properties = {
                "ro.build.type": "eng",
                "ro.system.build.type": "eng",
                "ro.debuggable": "1",
                "ro.secure": "0",
                "persist.logd.logpersistd": "logcatd",
                "persist.logd.logpersistd.buffer": "all",
                "persist.logd.logpersistd.size": "32",
                "persist.logd.logpersistd.rotate_kbytes": "4096",
            }
            if debug_properties != expected_properties:
                raise SystemExit(f"Resumed system tree lacks ENG properties: {debug_properties}")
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

    apex_boringssl = None
    apex_jaguar = None
    if args.apex_boringssl or args.apex_jaguar_rewrite:
        import boot28_eng_apex_boringssl as boringssl
        import boot28_eng_apex_jaguar as apex_isa
        import boot28_static_recompile as recompile
        from boot28_eng_apex_signing import archive_path
        from boot28_eng_provenance import EngEvidence
        if args.apex_key_dir is None:
            raise SystemExit("--apex-boringssl and --apex-jaguar-rewrite require --apex-key-dir")
        key_dir = args.apex_key_dir.resolve(strict=True)
        evidence = EngEvidence(args.aosp_out, args.build_evidence)
        sources = {payload: evidence.require_artifact("target/product/ps4/" + built)
                   for payload, built in boringssl.SOURCES.items()} if args.apex_boringssl else {}
        erofs_tools = [shutil.which(str(tool)) for tool in (args.fsck_erofs, args.mkfs_erofs)]
        if None in erofs_tools:
            raise SystemExit("EROFS tools unavailable for the APEX repack")
        apex_dir = tree / "system/apex"
        if args.apex_boringssl:
            for name in boringssl.PACKAGES:
                candidate = apex_dir / name
                if not candidate.is_file() or candidate.is_symlink():
                    raise SystemExit(f"Selected APEX missing from the system tree: {name}")
        cas = recompile.open_store(args.cas_root) if args.apex_jaguar_rewrite else None
        boringssl_records, jaguar_records = [], []
        with boringssl.temporary_directory(output) as temporary:
            temporary = Path(temporary)
            tools = boringssl.unpack_signing_tools(archive_path(evidence), temporary / "tools")
            for destination in sorted(apex_dir.glob("*.apex")):
                name = destination.name
                if destination.is_symlink() or not destination.is_file():
                    raise SystemExit(f"Unexpected APEX entry in the system tree: {name}")
                replacements = {}
                if args.apex_boringssl and name in boringssl.PACKAGES:
                    replacements.update({path: sources[path] for path in boringssl.PACKAGES[name]})
                if args.apex_jaguar_rewrite:
                    rewritten, jaguar_record = apex_isa.plan_package(
                        destination, temporary / "jaguar", erofs_tools[0], args.isa_jobs, cas)
                    overlap = set(rewritten) & set(replacements)
                    if overlap:
                        raise SystemExit(f"APEX file both replaced and rewritten: {name}: {sorted(overlap)}")
                    replacements.update(rewritten)
                    jaguar_records.append(jaguar_record)
                if not replacements:
                    continue
                relative = destination.relative_to(tree).as_posix()
                original = destination.lstat()
                label = captured_or_native_label(destination, relative, captured_xattrs)
                built, record = boringssl.repack_files(
                    destination, replacements, key_dir, tools, args.avbtool,
                    erofs_tools[0], erofs_tools[1], output / "apex-repack")
                write_replacement(built, destination, relative=relative, uid=original.st_uid,
                                  gid=original.st_gid, mode=stat.S_IMODE(original.st_mode),
                                  label=label, captured_xattrs=captured_xattrs,
                                  label_is_native=label_is_native)
                if sha256(destination) != record["output_sha256"]:
                    raise SystemExit(f"Repacked APEX was not staged intact: {name}")
                record["selinux_label"] = label.decode()
                if args.apex_boringssl and name in boringssl.PACKAGES:
                    boringssl_records.append(record)
                if args.apex_jaguar_rewrite and jaguar_records and jaguar_records[-1]["status"] == "rewritten":
                    jaguar_records[-1]["repack"] = record
                print(f"APEX repacked: {name} ({len(replacements)} files)", flush=True)
        if args.apex_boringssl:
            boringssl.write_ledger(output / "apex-boringssl.json", boringssl_records)
            apex_boringssl = boringssl.make_ledger(boringssl_records)
        if args.apex_jaguar_rewrite:
            apex_isa.write_ledger(output / "apex-jaguar.json", jaguar_records)
            apex_jaguar = apex_isa.make_ledger(jaguar_records)["summary"]
            if apex_jaguar["remaining_bmi2"]:
                raise SystemExit("Static recompile left BMI2 instructions in an APEX payload")

    isa_targets = list(args.jaguar_isa_rewrite)
    isa_precomputed = {}
    if args.jaguar_isa_rewrite_all:
        import boot28_static_recompile as recompile
        cas = recompile.open_store(args.cas_root)
        found = recompile.find_targets(tree, args.isa_jobs, cas.scan_dir if cas else args.static_recompile_cache)
        isa_targets += [name for name in sorted(found) if name not in isa_targets]
        isa_scratch = output / "jaguar-isa"
        isa_scratch.mkdir(parents=True, exist_ok=True)
        pending = []
        for name in sorted(found):
            staged = tree / name
            report = isa_scratch / (recompile.scratch_name(name) + ".isa-rewrite.json")
            if report.is_file() and json.loads(report.read_text()).get("output_sha256") == sha256(staged):
                continue
            pending.append((staged, isa_scratch / (recompile.scratch_name(name) + ".jaguar"), report))
        done = recompile.rewrite_many(pending, args.isa_jobs, cas)
        isa_precomputed = {str(item[0].relative_to(tree)): done[str(item[0])] for item in pending}
    isa_rewrites = [
        apply_isa_rewrite(tree, relative, captured_xattrs, label_is_native,
                          output / "jaguar-isa", isa_precomputed.get(relative))
        for relative in isa_targets
    ]
    static_recompile = None
    if args.jaguar_isa_rewrite_all:
        static_recompile = recompile.make_ledger("system", [
            recompile.ledger_entry(record["path"], record, record["status"])
            for record in isa_rewrites if "sites_found" in record],
            recompile.integrity_checked_modules(tree))
        (output / "jaguar-isa" / "static-recompile-ledger.json").write_text(
            json.dumps(static_recompile, indent=1, sort_keys=True) + "\n")
        if static_recompile["summary"]["remaining_bmi2"]:
            raise SystemExit("Static recompile left BMI2 instructions in the system tree")

    final_prop = (tree / "system/build.prop").read_bytes()
    from boot28_eng_properties import snapshot_properties
    system_property_snapshot = snapshot_properties(
        final_prop, "system", extra=BERBERIS_PROPERTIES.keys()
    )
    for name, expected_value in {
        "ro.build.type": "eng",
        "ro.system.build.type": "eng",
        "ro.debuggable": "1",
        "ro.secure": "0",
    }.items():
        actual_value = _PRODUCT_HELPERS.parse_build_property(final_prop, name)
        if actual_value != expected_value:
            raise SystemExit(f"ENG gate failed: {name}={actual_value}")
    native_bridge_report = verify_berberis_candidate(tree, final_prop)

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

    partition_size = args.system_partition.stat().st_size
    if partition_size not in known_sizes("system_a"):
        raise SystemExit("Source system_a size differs from every reviewed Ruby system_a partition")
    image = output / "system-a-avb.img"
    shutil.copyfile(raw_image, image)
    salt = hashlib.sha256((sha256(raw_image) + "\n" + "\n".join(
        record["source_sha256"] for record in replacement_records)).encode()).hexdigest()
    environment = os.environ.copy()
    environment["PATH"] = str(args.fec.parent) + os.pathsep + environment.get("PATH", "")
    avb_command = ["python3", args.avbtool, "add_hashtree_footer", "--image", image,
                   "--partition_name", "system", "--partition_size", str(partition_size),
                   "--hash_algorithm", "sha256", "--salt", salt]
    print("+", " ".join(map(str, avb_command)), flush=True)
    subprocess.run(avb_command, check=True, env=environment)
    if image.stat().st_size != partition_size:
        raise SystemExit(f"AVB system candidate is {image.stat().st_size} bytes, expected {partition_size}")

    avb_info = subprocess.check_output(
        ["python3", args.avbtool, "info_image", "--image", str(image)], text=True)
    if "Partition Name:        system" not in avb_info or "Root Digest:" not in avb_info:
        raise SystemExit("Generated AVB system image lacks a system hashtree descriptor")
    try:
        final_provenance = verify_partition_inputs(args, "system")
    except (EvidenceError, OSError, ValueError) as error:
        raise SystemExit(f"Final ENG provenance rejected: {error}")

    if final_provenance != eng_provenance:
        raise SystemExit("ENG inputs changed during partition construction")

    report = {
        "format": "BOOT28-Ruby-system-a-development-candidate",
        "eng_provenance": eng_provenance,
        "signed_or_avb_verified": False,
        "physical_storage_written": False,
        "metadata_execution_mode": "fakeroot" if fakeroot_active else "root",
        "source_system_partition": str(args.system_partition),
        "source_system_partition_sha256": sha256(args.system_partition),
        "filesystem_uuid": fs_uuid,
        "debug_properties": debug_properties if args.system_build_prop is not None else {},
        "avb_property_inputs": system_property_snapshot,
        "arm64_native_bridge": native_bridge_report,
        "jaguar_isa_rewrites": isa_rewrites,
        "static_recompile": static_recompile["summary"] if static_recompile else None,
        "apex_boringssl": apex_boringssl,
        "apex_jaguar": apex_jaguar,
        "static_recompile_cache": dict(recompile.LAST_STATS) if static_recompile else None,
        "host_selinux_xattr_handling": xattr_mode,
        "erofs_metadata_roundtrip": "passed; uid/gid/mode/content/mtime/xattrs match staged tree",
        "partition_size_bytes": partition_size,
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
