#!/usr/bin/env python3
"""Repack Ruby's vendor EROFS with selected compiled BOOT28 artifacts.

The input AVB image is read-only. The output directory must be new. File
ownership, modes, timestamps and SELinux labels are inherited from each Ruby
destination path, while contents come from the compiled artifact.
"""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys


# vendor_a takes the size of the source release's partition (read from its AVB footer and checked
# against the reviewed layouts in boot28_eng_lp_geometry).
GBVENDOR_PARTITION_SIZE = 380_633_088
EPOCH = 1_230_768_000

# Added files that are loaded into arbitrary app and framework processes: the Mesa EGL/GLES and Vulkan
# drivers and the libraries they load. AOSP labels such vendor files same_process_hal_file; inheriting
# the parent directory's label would give lib64/hw/vulkan.radeon.so vendor_hal_file and the others
# vendor_file, which gpuservice, SurfaceFlinger and apps may not map.
SAME_PROCESS_HAL_ADDITIONS = {
    "lib64/egl/libEGL_mesa.so",
    "lib64/egl/libGLESv1_CM_mesa.so",
    "lib64/egl/libGLESv2_mesa.so",
    "lib64/libgallium_dri.so",
    "lib64/libgbm_mesa.so",
    "lib64/gbm/dri_gbm.so",
    "lib64/hw/vulkan.radeon.so",
}
SAME_PROCESS_HAL_LABEL = b"u:object_r:same_process_hal_file:s0"
SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
from boot28_eng_lp_geometry import known_sizes  # noqa: E402

_HELPERS_SPEC = importlib.util.spec_from_file_location(
    "boot28_vendor_image_helpers", SCRIPT_DIR / "build-product-partition-candidate.py")
if _HELPERS_SPEC is None or _HELPERS_SPEC.loader is None:
    raise RuntimeError("Could not load shared BOOT28 EROFS metadata helpers")
_HELPERS = importlib.util.module_from_spec(_HELPERS_SPEC)
sys.modules[_HELPERS_SPEC.name] = _HELPERS
_HELPERS_SPEC.loader.exec_module(_HELPERS)


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def run(command, *, env=None, capture=False, cwd=None):
    command = list(map(str, command))
    print("+", " ".join(command), flush=True)
    return subprocess.run(command, check=True, env=env, text=True,
                          capture_output=capture, cwd=cwd)


def parse_vendor_avb(text):
    def required(pattern, name):
        match = re.search(pattern, text, re.MULTILINE)
        if not match:
            raise SystemExit(f"Could not read vendor AVB {name}")
        return match.group(1)

    properties = re.findall(r"^\s*Prop: ([^ ]+) -> '([^']*)'\s*$", text,
                            re.MULTILINE)
    if required(r"^\s*Partition Name:\s+(\S+)\s*$", "partition") != "vendor":
        raise SystemExit("Source AVB image does not describe vendor")
    result = {
        "partition_size": int(required(r"^Image size:\s+(\d+) bytes$", "size")),
        "hash_algorithm": required(r"^\s*Hash Algorithm:\s+(\S+)\s*$", "hash algorithm"),
        "salt": required(r"^\s*Salt:\s+([0-9a-f]+)\s*$", "salt"),
        "fec_num_roots": int(required(r"^\s*FEC num roots:\s+(\d+)\s*$", "FEC roots")),
        "properties": properties,
    }
    if result["hash_algorithm"] != "sha256" or result["fec_num_roots"] < 1:
        raise SystemExit("Source vendor AVB parameters are unsupported")
    if len({key for key, _ in properties}) != len(properties):
        raise SystemExit("Source vendor AVB image has duplicate properties")
    return result


def parse_replacement(item):
    if "=" not in item:
        raise SystemExit(f"Expected vendor/path=SOURCE: {item}")
    target_name, source_name = item.split("=", 1)
    target = Path(target_name)
    if target.is_absolute() or ".." in target.parts or not target.parts:
        raise SystemExit(f"Unsafe vendor replacement path: {target_name}")
    if target.parts[0] == "vendor":
        target = Path(*target.parts[1:])
    source = Path(source_name).expanduser().resolve(strict=True)
    if not source.is_file() or source.is_symlink():
        raise SystemExit(f"Replacement source is not a regular file: {source}")
    return target, source


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source_group = parser.add_mutually_exclusive_group(required=True)
    source_group.add_argument("--source-vendor-image", type=Path,
                              help="AVB-footed logical vendor_a image")
    source_group.add_argument("--source-gbvendor-image", type=Path,
                              help="raw EROFS physical GBVENDOR image mounted at /vendor")
    parser.add_argument("--replacement", action="append", default=[],
                        metavar="VENDOR_PATH=SOURCE", required=True)
    parser.add_argument("--upsert", action="append", default=[],
                        metavar="VENDOR_PATH=SOURCE",
                        help="replace an existing file or add it when absent")
    parser.add_argument("--addition", action="append", default=[],
                        help="vendor/path=SOURCE: add a file that is not in the source image; "
                             "it gets uid/gid 0, mode 0644 and its parent directory's SELinux label")
    parser.add_argument("--jaguar-isa-rewrite", action="append", default=[], metavar="VENDOR_PATH",
                        help="rewrite the BMI2 and AVX2 instructions of one staged donor x86-64 ELF "
                             "to legacy/AVX sequences (Jaguar has neither); the file keeps its "
                             "owner, mode, timestamps and SELinux label")
    parser.add_argument("--jaguar-isa-rewrite-all", action="store_true",
                        help="scan every x86-64 ELF of the donor tree and rewrite each one that holds BMI2 "
                             "or AVX2 instructions (the static recompiler, boot28_static_recompile.py)")
    parser.add_argument("--isa-jobs", type=int, default=4, metavar="N",
                        help="parallel scan and rewrite workers for --jaguar-isa-rewrite-all")
    parser.add_argument("--static-recompile-cache", type=Path,
                        default=Path(__file__).resolve().parents[1] / "work" / "static-recompile-cache",
                        help="scan cache keyed by file hash and tool hash")
    parser.add_argument("--cas-root", type=Path, default=(Path(os.environ["BOOT28_CAS"]) if os.environ.get("BOOT28_CAS") else None),
                        help="content-addressed store: cache recompile results across releases and builds")
    parser.add_argument("--avbtool", type=Path, required=True)
    parser.add_argument("--fec", type=Path,
                        help="fec tool required when rebuilding logical vendor_a")
    parser.add_argument("--fsck-erofs", type=Path, required=True)
    parser.add_argument("--mkfs-erofs", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--allow-fakeroot", action="store_true",
                        help="allow fakeroot metadata emulation when FAKEROOTKEY is set")
    parser.add_argument("--aosp-out", type=Path, required=True)
    parser.add_argument("--build-evidence", type=Path, required=True)
    parser.add_argument("--vendor-build-prop", type=Path, required=True)
    args = parser.parse_args()

    from boot28_eng_vendor_inputs import (
        verify_vendor_inputs,
        verify_vendor_properties,
        PROPERTY_PATHS,
    )
    from boot28_eng_provenance import EvidenceError

    try:
        eng_provenance = verify_vendor_inputs(args)
    except (EvidenceError, OSError, ValueError) as error:
        raise SystemExit(f"ENG vendor input rejected: {error}")

    fakeroot_active = bool(os.environ.get("FAKEROOTKEY"))
    if os.geteuid() != 0 and not (args.allow_fakeroot and fakeroot_active):
        raise SystemExit(
            "Run this script through sudo, or use fakeroot with --allow-fakeroot"
        )
    is_gbvendor = args.source_gbvendor_image is not None
    source_image = (args.source_gbvendor_image if is_gbvendor
                    else args.source_vendor_image)
    source_image = source_image.expanduser().resolve(strict=True)
    if not source_image.is_file():
        raise SystemExit(f"Expected a regular source image: {source_image}")
    if is_gbvendor:
        args.source_gbvendor_image = source_image
    else:
        args.source_vendor_image = source_image
    for name in ("avbtool", "fsck_erofs", "mkfs_erofs"):
        path = getattr(args, name).expanduser().resolve(strict=True)
        if not path.is_file():
            raise SystemExit(f"Expected a regular input file: {path}")
        setattr(args, name, path)
    if not is_gbvendor:
        if args.fec is None:
            raise SystemExit("--fec is required when rebuilding AVB-footed vendor_a")
        args.fec = args.fec.expanduser().resolve(strict=True)
        if not args.fec.is_file():
            raise SystemExit(f"Expected a regular fec tool: {args.fec}")
    if is_gbvendor and source_image.stat().st_size > GBVENDOR_PARTITION_SIZE:
        raise SystemExit("Source GBVENDOR image is larger than its partition")
    if not is_gbvendor and source_image.stat().st_size not in known_sizes("vendor_a"):
        raise SystemExit("Source vendor image size differs from every reviewed Ruby vendor_a partition")
    replacements = [parse_replacement(item) for item in args.replacement]
    additions = [parse_replacement(item) for item in args.addition]
    upserts = [parse_replacement(item) for item in args.upsert]
    targets = [str(path) for path, _ in replacements + additions + upserts]
    if len(set(targets)) != len(targets):
        raise SystemExit("Duplicate vendor replacement or addition target")

    output = args.output.expanduser().resolve()
    if output.exists():
        raise SystemExit(f"Refusing to overwrite existing vendor candidate: {output}")
    output.mkdir(parents=True)
    tree = output / "tree"
    tree.mkdir()

    avb = None
    if not is_gbvendor:
        avb_info = run(["python3", args.avbtool, "info_image", "--image",
                        source_image], capture=True).stdout
        avb = parse_vendor_avb(avb_info)
        if avb["partition_size"] != source_image.stat().st_size:
            raise SystemExit("Source AVB footer has an unexpected vendor partition size")
    erofs_info = subprocess.check_output(
        ["dump.erofs", "-s", str(source_image)], text=True)
    uuid_match = re.search(r"^Filesystem UUID:\s+(\S+)\s*$", erofs_info,
                           re.MULTILINE)
    if not uuid_match:
        raise SystemExit("Could not read source vendor EROFS UUID")
    filesystem_uuid = uuid_match.group(1)

    label_xattr = output / "selinux-xattr-capture.so"
    source_sidecar = output / "selinux-source-xattrs.bin"
    roundtrip_sidecar = output / "selinux-roundtrip-xattrs.bin"
    native_labels = _HELPERS.host_supports_security_xattrs(output)
    if not native_labels:
        _HELPERS.compile_xattr_redirector(output)
        extraction_env = _HELPERS.xattr_capture_environment(label_xattr, source_sidecar)
    else:
        extraction_env = None
    run([args.fsck_erofs, "--extract=" + str(tree), "--xattrs", "--preserve-owner",
         "--preserve-perms", "--force", source_image], env=extraction_env)
    captured_xattrs = (_HELPERS.read_xattr_sidecar(source_sidecar, tree)
                       if not native_labels else {})

    for relative, source in upserts:
        destination = _HELPERS.safe_tree_path(tree, relative)
        if destination.exists() or destination.is_symlink():
            replacements.append((relative, source))
        else:
            additions.append((relative, source))

    isa_records = []
    isa_items = list(args.jaguar_isa_rewrite)
    isa_precomputed = {}
    static_ledger = None
    if args.jaguar_isa_rewrite_all:
        import boot28_static_recompile as recompile
        replaced = {str(name) for name, _ in replacements} | {str(name) for name, _ in additions}
        cas = recompile.open_store(args.cas_root)
        found = recompile.find_targets(tree, args.isa_jobs, cas.scan_dir if cas else args.static_recompile_cache)
        found = {name: info for name, info in found.items() if name not in replaced}
        wanted = {Path(item).relative_to("vendor").as_posix() if Path(item).parts[:1] == ("vendor",)
                  else Path(item).as_posix() for item in isa_items}
        isa_items += [name for name in sorted(found) if name not in wanted]
        scratch = output / "jaguar-isa"
        scratch.mkdir(exist_ok=True)
        done = recompile.rewrite_many(
            [(tree / name, scratch / recompile.scratch_name(name),
              scratch / (recompile.scratch_name(name) + ".isa-rewrite.json")) for name in sorted(found)],
            args.isa_jobs, cas)
        isa_precomputed = {name: done[str(tree / name)] for name in found}
    for item in isa_items:
        import boot28_ndk_isa_rewrite as isa
        relative = Path(item)
        if relative.is_absolute() or ".." in relative.parts or not relative.parts:
            raise SystemExit(f"Unsafe vendor rewrite path: {item}")
        if relative.parts[0] == "vendor":
            relative = Path(*relative.parts[1:])
        if str(relative) in targets:
            raise SystemExit(f"Vendor path is both replaced and rewritten: {relative}")
        targets.append(str(relative))
        donor = _HELPERS.safe_tree_path(tree, relative)
        if not donor.is_file() or donor.is_symlink():
            raise SystemExit(f"Jaguar ISA rewrite requires an existing regular donor file: {relative}")
        scratch = output / "jaguar-isa"
        scratch.mkdir(exist_ok=True)
        unique = relative.as_posix().replace("/", "__")
        rewritten = scratch / unique
        record = isa_precomputed.get(relative.as_posix())
        if record is None:
            record = isa.rewrite(str(donor), str(rewritten), str(scratch / (unique + ".isa-rewrite.json")))
        replacements.append((relative, rewritten))
        isa_records.append({
            "path": "/vendor/" + relative.as_posix(),
            "input_sha256": record["input_sha256"], "output_sha256": record["output_sha256"],
            "sites_found": record["sites_found"], "rewritten_by_stub": record["rewritten_by_stub"],
            "rewritten_in_place": record["rewritten_in_place"],
            "left_for_emulator": record["left_for_emulator"],
            "left_for_emulator_by_reason": record.get("left_for_emulator_by_reason", {}),
            "remaining_after_rewrite": record["remaining_after_rewrite"],
        })

    if args.jaguar_isa_rewrite_all:
        static_ledger = recompile.make_ledger("vendor", [
            recompile.ledger_entry(entry["path"].removeprefix("/vendor/"), entry, "rewritten")
            for entry in isa_records],
            recompile.integrity_checked_modules(tree))
        (output / "jaguar-isa" / "static-recompile-ledger.json").write_text(
            json.dumps(static_ledger, indent=1, sort_keys=True) + "\n")
        if static_ledger["summary"]["remaining_bmi2"]:
            raise SystemExit("Static recompile left BMI2 instructions in the vendor tree")

    property_candidates = []

    for relative in sorted(PROPERTY_PATHS):
        path = tree / relative

        if path.exists() or path.is_symlink():
            property_candidates.append(relative)

    if len(property_candidates) != 1:
        raise SystemExit(
            "Expected exactly one vendor build.prop; "
            f"found {property_candidates}"
        )

    property_relative = property_candidates[0]

    property_path = _HELPERS.safe_tree_path(
        tree, Path(property_relative)
    )

    if not property_path.is_file() or property_path.is_symlink():
        raise SystemExit("Vendor build.prop must be a regular file")

    original_properties = property_path.read_bytes()

    merged_properties = _HELPERS.merge_property(
        original_properties,
        "ro.vendor.build.type",
        "eng",
    )

    if any(
        line.strip().startswith(b"ro.build.type=")
        for line in original_properties.splitlines()
    ):
        merged_properties = _HELPERS.merge_property(
            merged_properties,
            "ro.build.type",
            "eng",
        )

    from boot28_eng_native_authority import authoritative
    merged_properties = authoritative(
        property_path.read_bytes(),
        args.vendor_build_prop.read_bytes(),
        'vendor',
    )
    _HELPERS.replace_file(property_path, merged_properties)

    from boot28_eng_properties import snapshot_properties
    vendor_property_record = {
        "avb_property_inputs": snapshot_properties(
            property_path.read_bytes(), "vendor"
        ),
        "path": property_relative,
        "properties": verify_vendor_properties(
            property_path.read_bytes()
        ),
        "sha256": sha256(property_path),
    }

    artifact_records = []
    for relative, source in replacements:
        destination = _HELPERS.safe_tree_path(tree, relative)
        if not destination.is_file() or destination.is_symlink():
            raise SystemExit(f"Replacement destination is not an existing regular Ruby file: {relative}")
        old = destination.lstat()
        key = relative.as_posix()
        label = captured_xattrs.get(key, {}).get("security.selinux")
        if label is None:
            try:
                label = os.getxattr(destination, "security.selinux", follow_symlinks=False)
            except OSError as error:
                raise SystemExit(f"Missing original SELinux label for {relative}: {error}") from error
        shutil.copyfile(source, destination, follow_symlinks=False)
        os.chown(destination, old.st_uid, old.st_gid, follow_symlinks=False)
        os.chmod(destination, stat.S_IMODE(old.st_mode), follow_symlinks=False)
        os.utime(destination, ns=(old.st_atime_ns, old.st_mtime_ns),
                 follow_symlinks=False)
        if native_labels:
            os.setxattr(destination, "security.selinux", label, follow_symlinks=False)
        else:
            captured_xattrs.setdefault(key, {})["security.selinux"] = label
        artifact_records.append({
            "path": "/vendor/" + key,
            "source": str(source),
            "sha256": sha256(source),
            "uid": old.st_uid,
            "gid": old.st_gid,
            "mode": oct(stat.S_IMODE(old.st_mode)),
            "selinux_label": label.decode("ascii"),
        })

    for relative, source in additions:
        # Newly required configuration subdirectories inherit their nearest
        # existing parent's owner, mode and SELinux context.
        for directory in reversed(list(relative.parents)[:-1]):
            dest_dir = _HELPERS.safe_tree_path(tree, directory)
            if dest_dir.exists():
                continue
            parent = dest_dir.parent
            parent_stat = parent.lstat()
            parent_key = parent.relative_to(tree).as_posix()
            label = captured_xattrs.get(parent_key, {}).get("security.selinux")
            if label is None:
                label = os.getxattr(parent, "security.selinux", follow_symlinks=False)
            dest_dir.mkdir(mode=stat.S_IMODE(parent_stat.st_mode))
            os.chown(dest_dir, parent_stat.st_uid, parent_stat.st_gid)
            os.utime(dest_dir, ns=(EPOCH * 10**9, EPOCH * 10**9))
            if native_labels:
                os.setxattr(dest_dir, "security.selinux", label, follow_symlinks=False)
            else:
                captured_xattrs.setdefault(directory.as_posix(), {})["security.selinux"] = label
        destination = _HELPERS.safe_tree_path(tree, relative)
        if destination.exists() or destination.is_symlink():
            raise SystemExit(f"Addition destination already exists in Ruby vendor: {relative}")
        parent = destination.parent
        if not parent.is_dir() or parent.is_symlink():
            raise SystemExit(f"Addition parent is not an existing Ruby directory: {relative}")
        parent_key = parent.relative_to(tree).as_posix()
        label = captured_xattrs.get(parent_key, {}).get("security.selinux")
        if label is None:
            try:
                label = os.getxattr(parent, "security.selinux", follow_symlinks=False)
            except OSError as error:
                raise SystemExit(f"Missing SELinux label for {parent_key}: {error}") from error
        parent_times = parent.lstat()
        shutil.copyfile(source, destination, follow_symlinks=False)
        # An added executable keeps its executable bit; every other addition is a plain file.
        added_mode = 0o755 if stat.S_IMODE(source.stat().st_mode) & 0o111 else 0o644
        os.chown(destination, 0, 0, follow_symlinks=False)
        os.chmod(destination, added_mode, follow_symlinks=False)
        os.utime(destination, ns=(EPOCH * 10**9, EPOCH * 10**9), follow_symlinks=False)
        os.utime(parent, ns=(parent_times.st_atime_ns, parent_times.st_mtime_ns),
                 follow_symlinks=False)
        key = relative.as_posix()
        if key in SAME_PROCESS_HAL_ADDITIONS:
            label = SAME_PROCESS_HAL_LABEL
        if native_labels:
            os.setxattr(destination, "security.selinux", label, follow_symlinks=False)
        else:
            captured_xattrs.setdefault(key, {})["security.selinux"] = label
        artifact_records.append({
            "path": "/vendor/" + key,
            "added": True,
            "source": str(source),
            "sha256": sha256(source),
            "uid": 0,
            "gid": 0,
            "mode": oct(added_mode),
            "selinux_label": label.decode("ascii"),
        })

    for relative, record in eng_provenance["verified_inputs"].items():
        if relative == "vendor_build_prop":
            continue

        destination = _HELPERS.safe_tree_path(
            tree, Path(relative)
        )

        if (
            not destination.is_file()
            or destination.is_symlink()
            or sha256(destination) != record["sha256"]
        ):
            raise SystemExit(
                f"Staged vendor artifact lacks ENG provenance: {relative}"
            )

    if sha256(property_path) != vendor_property_record["sha256"]:
        raise SystemExit("Vendor properties changed before packaging")

    verify_vendor_properties(property_path.read_bytes())

    before = _HELPERS.tree_inventory(tree, captured_xattrs)
    tar_path = output / "vendor-root.pax.tar"
    _HELPERS.write_erofs_tar(tree, tar_path, captured_xattrs)
    raw_image = output / "vendor.erofs"
    run([args.mkfs_erofs, "--tar=f", "-zlz4hc,12", "-C65536",
         "-U" + filesystem_uuid, "-T", str(EPOCH), "--mkfs-time",
         "--preserve-mtime", "-x2", "--mount-point=/vendor", raw_image, tar_path])
    run([args.fsck_erofs, "-p", raw_image])

    verify_tree = output / "roundtrip"
    roundtrip_env = (_HELPERS.xattr_capture_environment(label_xattr, roundtrip_sidecar)
                     if not native_labels else None)
    run([args.fsck_erofs, "--extract=" + str(verify_tree), "--xattrs",
         "--preserve-owner", "--preserve-perms", "--force", raw_image],
        env=roundtrip_env)
    verified_xattrs = (_HELPERS.read_xattr_sidecar(roundtrip_sidecar, verify_tree)
                       if not native_labels else {})
    after = _HELPERS.tree_inventory(verify_tree, verified_xattrs)
    if before != after:
        missing = sorted(before.keys() - after.keys())
        extra = sorted(after.keys() - before.keys())
        changed = sorted(path for path in before.keys() & after.keys()
                         if before[path] != after[path])
        raise SystemExit(json.dumps({"missing": missing[:20], "extra": extra[:20],
                                     "changed": changed[:20]}, indent=2))
    shutil.rmtree(verify_tree)

    try:
        final_provenance = verify_vendor_inputs(args)
    except (EvidenceError, OSError, ValueError) as error:
        raise SystemExit(f"Final ENG vendor provenance rejected: {error}")

    if final_provenance != eng_provenance:
        raise SystemExit("ENG vendor inputs changed during construction")

    if is_gbvendor:
        if raw_image.stat().st_size > GBVENDOR_PARTITION_SIZE:
            raise SystemExit("Rebuilt GBVENDOR EROFS image exceeds its GPT partition")
        report = {
            "format": "BOOT28-Ruby-GBVENDOR-development-candidate",
            "eng_provenance": eng_provenance,
            "merged_vendor_properties": vendor_property_record,
            "partition": "GBVENDOR",
            "mount_point": "/vendor",
            "source_gbvendor_image": str(source_image),
            "source_gbvendor_image_sha256": sha256(source_image),
            "gbvendor_erofs_image": str(raw_image),
            "gbvendor_erofs_sha256": sha256(raw_image),
            "gbvendor_erofs_size_bytes": raw_image.stat().st_size,
            "partition_size_bytes": GBVENDOR_PARTITION_SIZE,
            "filesystem_uuid": filesystem_uuid,
            "host_selinux_xattr_handling": (
                "native-security-xattrs" if native_labels else
                "security-xattrs-captured-and-restored-through-erofs-pax"),
            "erofs_metadata_roundtrip": "passed; uid/gid/mode/content/mtime/xattrs match staged tree",
            "tree_inventory_sha256": hashlib.sha256(json.dumps(
                before, sort_keys=True, separators=(",", ":")).encode()).hexdigest(),
            "replacements": artifact_records,
            "jaguar_isa_rewrites": isa_records,
            "static_recompile": static_ledger["summary"] if static_ledger else None,
            "static_recompile_cache": dict(recompile.LAST_STATS) if static_ledger else None,
            "avb_footer": "not applicable; GBVENDOR is a raw EROFS GPT partition",
            "physical_storage_written": False,
            "runtime_verified": False,
        }
        (output / "gbvendor-candidate.json").write_text(
            json.dumps(report, indent=2) + "\n")
        print("Rebuilt GBVENDOR EROFS candidate:", raw_image, flush=True)
        print("SHA-256:", report["gbvendor_erofs_sha256"], flush=True)
        return

    image = output / "vendor-a.img"
    shutil.copyfile(raw_image, image)
    salt = hashlib.sha256((sha256(raw_image) + "\n" + "\n".join(
        record["sha256"] for record in artifact_records)).encode()).hexdigest()
    environment = os.environ.copy()
    environment["PATH"] = str(args.fec.parent) + os.pathsep + environment.get("PATH", "")
    avb_command = ["python3", args.avbtool, "add_hashtree_footer", "--image", image,
                   "--partition_name", "vendor", "--partition_size", str(avb["partition_size"]),
                   "--hash_algorithm", avb["hash_algorithm"], "--salt", salt,
                   "--algorithm", "NONE", "--fec_num_roots", str(avb["fec_num_roots"])]
    for key, value in avb["properties"]:
        avb_command += ["--prop", f"{key}:{value}"]
    run(avb_command, env=environment)
    if image.stat().st_size != avb["partition_size"]:
        raise SystemExit("Rebuilt vendor AVB image does not match its original LP partition size")
    # avbtool resolves a hashtree descriptor's partition image by its logical
    # partition name (vendor.img), even when the input carries the -a suffix.
    # Keep the candidate's conventional partition alias beside the AVB image
    # and verify from that directory so the descriptor is checked against the
    # exact bytes that will be assembled.
    vendor_alias = output / "vendor.img"
    vendor_alias.symlink_to(image.name)
    run(["python3", args.avbtool, "verify_image", "--image", image], cwd=output)
    final_info = run(["python3", args.avbtool, "info_image", "--image", image],
                     capture=True).stdout
    final_avb = parse_vendor_avb(final_info)
    if final_avb["properties"] != avb["properties"]:
        raise SystemExit("Rebuilt vendor AVB footer did not preserve source properties")

    report = {
        "format": "BOOT28-Ruby-vendor-a-development-candidate",
        "eng_provenance": eng_provenance,
        "merged_vendor_properties": vendor_property_record,
        "source_vendor_image": str(source_image),
        "source_vendor_image_sha256": sha256(source_image),
        "vendor_image": str(image),
        "vendor_image_sha256": sha256(image),
        "vendor_erofs": str(raw_image),
        "vendor_erofs_sha256": sha256(raw_image),
        "vendor_erofs_size_bytes": raw_image.stat().st_size,
        "partition_size_bytes": avb["partition_size"],
        "filesystem_uuid": filesystem_uuid,
        "mount_point": "/vendor",
        "host_selinux_xattr_handling": (
            "native-security-xattrs" if native_labels else
            "security-xattrs-captured-and-restored-through-erofs-pax"),
        "erofs_metadata_roundtrip": "passed; uid/gid/mode/content/mtime/xattrs match staged tree",
        "tree_inventory_sha256": hashlib.sha256(json.dumps(
            before, sort_keys=True, separators=(",", ":")).encode()).hexdigest(),
        "replacements": artifact_records,
        "jaguar_isa_rewrites": isa_records,
        "static_recompile": static_ledger["summary"] if static_ledger else None,
        "static_recompile_cache": dict(recompile.LAST_STATS) if static_ledger else None,
        "avb_properties_preserved": dict(avb["properties"]),
        "avb_footer_verification": "passed",
        "physical_storage_written": False,
        "runtime_verified": False,
    }
    (output / "vendor-candidate.json").write_text(json.dumps(report, indent=2) + "\n")
    print("Rebuilt vendor candidate:", image, flush=True)
    print("Raw EROFS payload:", raw_image, flush=True)
    print("SHA-256:", report["vendor_image_sha256"], flush=True)


if __name__ == "__main__":
    main()
