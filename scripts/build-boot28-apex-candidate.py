#!/usr/bin/env python3
"""Replace files inside an uncompressed APEX and re-sign it with development keys.

Ruby ships several Google APEXes whose bundled BoringSSL is built for an
x86-64-v3 baseline. This tool swaps such files for Jaguar-compatible builds
without touching anything else in the package:

1. extract apex_payload.img (EROFS) with ownership, modes, mtimes and SELinux
   labels, captured through a preload shim when the host cannot store
   security.* xattrs;
2. replace existing regular files only, keeping each file's metadata;
3. rebuild the EROFS with the source UUID and round-trip check the tree;
4. add the AVB hashtree footer with the source salt, hash and algorithm and
   the source apex.key property, signed by a development payload key, the same
   steps AOSP releasetools apex_utils.SignUncompressedApex performs;
5. replace apex_pubkey, drop the old JAR signature and sign the container with
   signapk (4 KiB alignment, as for APEX containers).

The result is a development APEX. It is not the Google-signed original, and
nothing here writes to a block device. Private keys are read from the paths
given and never copied into the output.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import subprocess
import sys
import zipfile

SCRIPT_DIR = Path(__file__).resolve().parent
_SPEC = importlib.util.spec_from_file_location(
    "boot28_apex_image_helpers", SCRIPT_DIR / "build-product-partition-candidate.py")
_HELPERS = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = _HELPERS
_SPEC.loader.exec_module(_HELPERS)

PAYLOAD = "apex_payload.img"
PUBKEY = "apex_pubkey"
SIGNATURE_ENTRY = re.compile(r"^META-INF/(MANIFEST\.MF|[^/]+\.(SF|RSA|DSA|EC))$")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def run(command, *, env=None, capture=False):
    print("+", " ".join(map(str, command)), flush=True)
    return subprocess.run(list(map(str, command)), check=True, env=env, text=True,
                          stdout=subprocess.PIPE if capture else None)


def parse_payload_avb(text: str) -> dict:
    def field(name):
        match = re.search(rf"^\s*{re.escape(name)}:\s+(.*?)\s*$", text, re.MULTILINE)
        if not match:
            raise SystemExit(f"APEX payload AVB footer has no '{name}'")
        return match.group(1)
    key = re.search(r"Prop: apex\.key -> '([^']+)'", text)
    if not key:
        raise SystemExit("APEX payload AVB footer has no apex.key property")
    return {"algorithm": field("Algorithm"), "salt": field("Salt"),
            "hash_algorithm": field("Hash Algorithm"),
            "original_size": int(field("Original image size").split()[0]),
            "tree_size": int(field("Tree Size").split()[0]),
            "apex_key": key.group(1)}


def parse_replacement(item: str) -> tuple[PurePosixPath, Path]:
    target, sep, source = item.partition("=")
    relative = PurePosixPath(target.lstrip("/"))
    if not sep or not target or relative.is_absolute() or ".." in relative.parts:
        raise SystemExit(f"Replacement must be PAYLOAD_PATH=SOURCE: {item}")
    source_path = Path(source).expanduser().resolve(strict=True)
    if not source_path.is_file():
        raise SystemExit(f"Replacement source is not a file: {source_path}")
    return relative, source_path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--apex", type=Path, required=True, help="uncompressed source .apex")
    parser.add_argument("--replacement", action="append", required=True,
                        metavar="PAYLOAD_PATH=SOURCE",
                        help="existing payload file to replace, e.g. lib64/libcrypto.so=...")
    parser.add_argument("--payload-key", type=Path, required=True,
                        help="development RSA private key (PEM) for the payload footer")
    parser.add_argument("--container-key", type=Path, required=True,
                        help="container key prefix; PREFIX.x509.pem and PREFIX.pk8 must exist")
    parser.add_argument("--signapk-jar", type=Path, required=True)
    parser.add_argument("--signapk-lib-dir", type=Path,
                        help="directory with signapk's native conscrypt library")
    parser.add_argument("--avbtool", type=Path, required=True)
    parser.add_argument("--fsck-erofs", type=Path, required=True)
    parser.add_argument("--mkfs-erofs", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--allow-fakeroot", action="store_true",
                        help="allow fakeroot metadata emulation when FAKEROOTKEY is set")
    args = parser.parse_args()

    if os.geteuid() != 0 and not (args.allow_fakeroot and os.environ.get("FAKEROOTKEY")):
        raise SystemExit("Run through sudo, or under fakeroot with --allow-fakeroot")
    apex = args.apex.expanduser().resolve(strict=True)
    cert = Path(str(args.container_key) + ".x509.pem").resolve(strict=True)
    pk8 = Path(str(args.container_key) + ".pk8").resolve(strict=True)
    payload_key = args.payload_key.expanduser().resolve(strict=True)
    replacements = [parse_replacement(item) for item in args.replacement]
    if len({str(t) for t, _ in replacements}) != len(replacements):
        raise SystemExit("Duplicate replacement target")

    output = args.output.expanduser().resolve()
    if output.exists():
        raise SystemExit(f"Refusing to overwrite existing output: {output}")
    output.mkdir(parents=True)
    work = output / "work"
    work.mkdir()

    with zipfile.ZipFile(apex) as source_zip:
        names = source_zip.namelist()
        if PAYLOAD not in names:
            raise SystemExit("Not an uncompressed APEX (no apex_payload.img)")
        source_payload = work / "source-payload.img"
        source_payload.write_bytes(source_zip.read(PAYLOAD))
    avb = parse_payload_avb(run(["python3", args.avbtool, "info_image", "--image",
                                 source_payload], capture=True).stdout)
    raw_source = work / "source.erofs"
    with source_payload.open("rb") as src, raw_source.open("wb") as dst:
        dst.write(src.read(avb["original_size"]))
    uuid = re.search(r"^Filesystem UUID:\s+(\S+)", subprocess.check_output(
        ["dump.erofs", "-s", str(raw_source)], text=True), re.MULTILINE).group(1)

    tree = work / "tree"
    label_shim = work / "selinux-xattr-capture.so"
    native = _HELPERS.host_supports_security_xattrs(work)
    if not native:
        _HELPERS.compile_xattr_redirector(work)
    env = None if native else _HELPERS.xattr_capture_environment(
        label_shim, work / "source-xattrs.bin")
    run([args.fsck_erofs, "--extract=" + str(tree), "--xattrs", "--preserve-owner",
         "--preserve-perms", "--force", raw_source], env=env)
    xattrs = {} if native else _HELPERS.read_xattr_sidecar(work / "source-xattrs.bin", tree)

    records = []
    for relative, source in replacements:
        destination = _HELPERS.safe_tree_path(tree, Path(relative))
        if not destination.is_file() or destination.is_symlink():
            raise SystemExit(f"Replacement target is not an existing regular file: {relative}")
        old = destination.lstat()
        key = relative.as_posix()
        label = (os.getxattr(destination, "security.selinux", follow_symlinks=False)
                 if native else xattrs.get(key, {}).get("security.selinux"))
        if label is None:
            raise SystemExit(f"No SELinux label recorded for {relative}")
        previous = sha256(destination)
        shutil.copyfile(source, destination)
        os.chown(destination, old.st_uid, old.st_gid, follow_symlinks=False)
        os.chmod(destination, stat.S_IMODE(old.st_mode), follow_symlinks=False)
        os.utime(destination, ns=(old.st_atime_ns, old.st_mtime_ns), follow_symlinks=False)
        if native:
            os.setxattr(destination, "security.selinux", label, follow_symlinks=False)
        records.append({"path": key, "source": str(source), "sha256": sha256(source),
                        "replaced_sha256": previous, "uid": old.st_uid, "gid": old.st_gid,
                        "mode": oct(stat.S_IMODE(old.st_mode)),
                        "selinux_label": label.decode("ascii").rstrip("\0")})

    before = _HELPERS.tree_inventory(tree, xattrs)
    tar_path = work / "payload.pax.tar"
    _HELPERS.write_erofs_tar(tree, tar_path, xattrs)
    raw = work / "payload.erofs"
    run([args.mkfs_erofs, "--tar=f", "-zlz4hc,12", "-U" + uuid, "-T", "0",
         "--mkfs-time", "--preserve-mtime", "-x2", raw, tar_path])
    run([args.fsck_erofs, "-p", raw])
    verify = work / "roundtrip"
    env = None if native else _HELPERS.xattr_capture_environment(
        label_shim, work / "roundtrip-xattrs.bin")
    run([args.fsck_erofs, "--extract=" + str(verify), "--xattrs", "--preserve-owner",
         "--preserve-perms", "--force", raw], env=env)
    after = _HELPERS.tree_inventory(
        verify, {} if native else _HELPERS.read_xattr_sidecar(work / "roundtrip-xattrs.bin", verify))
    if before != after:
        changed = sorted(p for p in before.keys() | after.keys() if before.get(p) != after.get(p))
        raise SystemExit("EROFS round trip changed: " + ", ".join(changed[:20]))

    payload = work / PAYLOAD
    shutil.copyfile(raw, payload)
    footer = ["python3", args.avbtool, "add_hashtree_footer", "--do_not_generate_fec",
              "--algorithm", avb["algorithm"], "--key", payload_key,
              "--prop", f"apex.key:{avb['apex_key']}", "--image", payload,
              "--salt", avb["salt"], "--hash_algorithm", avb["hash_algorithm"]]
    if avb["tree_size"] == 0:
        footer.append("--no_hashtree")
    run(footer)
    run(["python3", args.avbtool, "verify_image", "--image", payload, "--key", payload_key])
    pubkey = work / PUBKEY
    run(["python3", args.avbtool, "extract_public_key", "--key", payload_key, "--output", pubkey])

    unsigned = work / "unsigned.apex"
    with zipfile.ZipFile(apex) as source_zip, zipfile.ZipFile(unsigned, "w") as out_zip:
        for info in source_zip.infolist():
            if SIGNATURE_ENTRY.match(info.filename):
                continue
            entry = zipfile.ZipInfo(info.filename, date_time=info.date_time)
            entry.compress_type = info.compress_type
            entry.external_attr = info.external_attr
            if info.filename == PAYLOAD:
                data = payload.read_bytes()
            elif info.filename == PUBKEY:
                data = pubkey.read_bytes()
            else:
                data = source_zip.read(info.filename)
            out_zip.writestr(entry, data)

    signed = output / apex.name
    java = ["java"]
    if args.signapk_lib_dir:
        java.append(f"-Djava.library.path={args.signapk_lib_dir.resolve(strict=True)}")
    run(java + ["-jar", args.signapk_jar, "-a", "4096", "--align-file-size",
                cert, pk8, unsigned, signed])

    with zipfile.ZipFile(signed) as check_zip:
        final_payload = work / "final-payload.img"
        final_payload.write_bytes(check_zip.read(PAYLOAD))
        if check_zip.read(PUBKEY) != pubkey.read_bytes():
            raise SystemExit("Signed APEX carries an unexpected apex_pubkey")
        entries = [i.filename for i in check_zip.infolist()]
    run(["python3", args.avbtool, "verify_image", "--image", final_payload, "--key", payload_key])
    expected_entries = [n for n in names if not SIGNATURE_ENTRY.match(n)]
    missing = [n for n in expected_entries if n not in entries]
    if missing:
        raise SystemExit(f"Signed APEX lost entries: {missing}")

    report = {
        "format": "BOOT28-development-APEX-candidate",
        "source_apex": apex.name,
        "source_apex_sha256": sha256(apex),
        "apex_sha256": sha256(signed),
        "payload_erofs_sha256": sha256(raw),
        "payload_sha256": sha256(payload),
        "payload_avb": {k: avb[k] for k in ("algorithm", "salt", "hash_algorithm", "apex_key")},
        "payload_public_key_sha256": sha256(pubkey),
        "container_certificate_sha256": sha256(cert),
        "filesystem_uuid": uuid,
        "tree_inventory_sha256": hashlib.sha256(json.dumps(
            before, sort_keys=True, separators=(",", ":")).encode()).hexdigest(),
        "replacements": records,
        "erofs_metadata_roundtrip": "passed",
        "physical_storage_written": False,
        "runtime_verified": False,
    }
    (output / "apex-candidate.json").write_text(json.dumps(report, indent=2) + "\n")
    shutil.rmtree(work / "tree")
    shutil.rmtree(verify)
    print("APEX candidate:", signed, report["apex_sha256"], flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
