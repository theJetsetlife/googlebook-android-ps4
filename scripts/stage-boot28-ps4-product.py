#!/usr/bin/env python3
"""Validate local Ruby inputs and stage the BOOT28 PS4 product scaffold.

The default action is check-only. ``--apply`` copies only the tracked device
tree into an existing Android 17 Repo workspace. Proprietary files are not
copied; the local import manifest must explicitly keep its ``imports`` list
empty until individual assets pass compatibility review.
"""

from __future__ import annotations

import argparse
import base64
import binascii
import hashlib
import json
import os
from pathlib import Path
import shutil
import struct
import tempfile
import xml.etree.ElementTree as ET


REPO_ROOT = Path(__file__).resolve().parents[1]
PRODUCT_ROOT = REPO_ROOT / "device/sony/ps4"
TEMPLATE_PATH = PRODUCT_ROOT / "local-imports.example.json"
LOCAL_MANIFEST_PATH = PRODUCT_ROOT / "local-imports.json"
PRODUCT_AOSP_RELATIVE = Path("device/sony/ps4")
PRODUCT_LUNCH_CHOICE = "gb01_ps4-cp2a-userdebug"
PREVIOUS_PRODUCT_LUNCH_CHOICE = "gb01_ps4-userdebug"
MANAGED_BACKUP_RELATIVE = Path(".boot28-local-backups/sony-ps4-pre-qemu-adb")
LEGACY_BACKUP_RELATIVE = Path("device/sony/ps4.boot28-pre-adbkeys")
LEGACY_BACKUP_DEST_RELATIVE = Path(".boot28-local-backups/sony-ps4-original-scaffold")
ADB_KEY_PRODUCT_BLOCK = (
    b"\n# Install the operator-supplied ADB public key on debuggable builds. The key is\n"
    b"# staged locally as device/sony/ps4/adb_keys and is never part of this source\n"
    b"# repository. build/make clears PRODUCT_ADB_KEYS for non-debuggable variants.\n"
    b"PRODUCT_ADB_KEYS := device/sony/ps4/adb_keys\n\n"
)
ADB_TCP_PRODUCT_BLOCK = (
    b"\n# This product is userdebug-only. ADB remains key-authenticated, while QEMU's\n"
    b"# restricted user network forwards the service only through a host loopback port.\n"
    b"PRODUCT_PRODUCT_PROPERTIES += \\\n"
    b"    persist.adb.tcp.port=5555\n"
)
LEGACY_ADB_KEY_PRODUCT_BLOCK = ADB_KEY_PRODUCT_BLOCK.replace(
    b"PRODUCT_ADB_KEYS := device/sony/ps4/adb_keys",
    b"PRODUCT_ADB_KEYS := $(LOCAL_PATH)/adb_keys",
)


class ProductStageError(RuntimeError):
    """A fail-closed local input or staging error."""


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def read_adb_public_key(path: Path) -> bytes:
    """Validate and normalize one Android-format ADB public key line."""
    if path.is_symlink():
        raise ProductStageError(f"Refusing symlink for ADB public key: {path}")
    try:
        resolved = path.resolve(strict=True)
        if not resolved.is_file():
            raise ProductStageError(f"ADB public key is not a regular file: {path}")
        lines = [line.strip() for line in resolved.read_text(encoding="ascii").splitlines()
                 if line.strip()]
    except ProductStageError:
        raise
    except (OSError, UnicodeError) as error:
        raise ProductStageError(f"Cannot read Android ADB public key {path}: {error}") from error
    if not lines:
        raise ProductStageError(f"ADB public key is empty: {path}")
    if len(lines) != 1:
        raise ProductStageError(f"ADB public key file must contain exactly one key: {path}")
    fields = lines[0].split()
    if fields[0].startswith("ssh-"):
        raise ProductStageError(
            "OpenSSH-formatted keys are not Android adbd keys; supply adbkey.pub"
        )
    try:
        decoded = base64.b64decode(fields[0], validate=True)
    except (binascii.Error, ValueError) as error:
        raise ProductStageError(f"ADB public key has an invalid base64 payload: {path}") from error
    # AOSP's android_pubkey_decode() expects a 2048-bit Android RSAPublicKey:
    # 64 modulus words, n0inv, modulus[256], rr[256], exponent.
    if len(decoded) != 524:
        raise ProductStageError(
            f"ADB public key payload must be a 524-byte Android RSA-2048 key: {path}"
        )
    if struct.unpack_from("<I", decoded)[0] != 64:
        raise ProductStageError(f"ADB public key has an invalid RSA modulus size: {path}")
    if struct.unpack_from("<I", decoded, 520)[0] not in (3, 65537):
        raise ProductStageError(f"ADB public key has an unsupported RSA exponent: {path}")
    line = fields[0]
    if len(fields) > 1:
        line += " " + " ".join(fields[1:])
    return (line + "\n").encode("ascii")


def _read_json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ProductStageError(f"Cannot read JSON manifest {path}: {error}") from error
    if not isinstance(data, dict):
        raise ProductStageError(f"Manifest must contain a JSON object: {path}")
    return data


def _required_paths(template: dict) -> list[tuple[str, str]]:
    files = template.get("required_files")
    if not isinstance(files, list) or not files:
        raise ProductStageError("The tracked local-import template has no required_files")
    result: list[tuple[str, str]] = []
    seen: set[str] = set()
    for item in files:
        if not isinstance(item, dict):
            raise ProductStageError("Each required_files entry must be an object")
        path = item.get("path")
        purpose = item.get("purpose")
        if not isinstance(path, str) or not isinstance(purpose, str):
            raise ProductStageError("Each required file needs string path and purpose fields")
        relative = Path(path)
        if relative.is_absolute() or ".." in relative.parts or not relative.parts:
            raise ProductStageError(f"Unsafe required-file path in template: {path}")
        normalized = relative.as_posix()
        if normalized in seen:
            raise ProductStageError(f"Duplicate required-file path in template: {normalized}")
        seen.add(normalized)
        result.append((normalized, purpose))
    return result


def _source_file(root: Path, relative_text: str) -> Path:
    relative = Path(relative_text)
    if relative.is_absolute() or ".." in relative.parts or not relative.parts:
        raise ProductStageError(f"Unsafe local source path: {relative_text}")
    root = root.resolve(strict=True)
    current = root
    for part in relative.parts:
        current = current / part
        if current.is_symlink():
            raise ProductStageError(f"Refusing symlink in local source path: {current}")
    try:
        resolved = current.resolve(strict=True)
    except OSError as error:
        raise ProductStageError(f"Required local Ruby input is missing: {relative_text}") from error
    if not resolved.is_relative_to(root) or not resolved.is_file():
        raise ProductStageError(f"Required input is not a regular file under the source root: {relative_text}")
    return resolved


def write_local_manifest(ruby_root: Path, *, destination: Path = LOCAL_MANIFEST_PATH) -> Path:
    """Create an ignored local manifest with hashes for the required inputs."""
    if destination.exists():
        raise ProductStageError(f"Refusing to overwrite local manifest: {destination}")
    template = _read_json(TEMPLATE_PATH)
    entries = []
    for relative, purpose in _required_paths(template):
        source = _source_file(ruby_root, relative)
        entries.append({
            "path": relative,
            "sha256": sha256_file(source),
            "purpose": purpose,
        })
    manifest = {
        "schema_version": 1,
        "local_only": True,
        "source_root_env": template.get("source_root_env"),
        "required_files": entries,
        "imports": [],
    }
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("x", encoding="utf-8") as stream:
        json.dump(manifest, stream, indent=2, sort_keys=True)
        stream.write("\n")
    return destination


def validate_local_manifest(manifest_path: Path, ruby_root: Path) -> dict:
    """Verify the local-only manifest against required paths and file hashes."""
    template = _read_json(TEMPLATE_PATH)
    manifest = _read_json(manifest_path)
    if manifest.get("schema_version") != 1 or manifest.get("local_only") is not True:
        raise ProductStageError("Local import manifest must be schema 1 and marked local_only")
    expected_env = template.get("source_root_env")
    if manifest.get("source_root_env") != expected_env:
        raise ProductStageError(f"Local import manifest must use source_root_env={expected_env!r}")

    expected = dict(_required_paths(template))
    entries = manifest.get("required_files")
    if not isinstance(entries, list):
        raise ProductStageError("Local import manifest needs a required_files array")
    provided: dict[str, dict] = {}
    for item in entries:
        if not isinstance(item, dict):
            raise ProductStageError("Each local required_files entry must be an object")
        path = item.get("path")
        if not isinstance(path, str) or path in provided:
            raise ProductStageError(f"Invalid or duplicate local input path: {path!r}")
        provided[path] = item
    if set(provided) != set(expected):
        missing = sorted(set(expected) - set(provided))
        extra = sorted(set(provided) - set(expected))
        raise ProductStageError(f"Local import manifest file list differs from template; missing={missing}, extra={extra}")

    verified = []
    for relative, purpose in _required_paths(template):
        item = provided[relative]
        if item.get("purpose") != purpose:
            raise ProductStageError(f"Purpose changed for required input {relative}")
        digest = item.get("sha256")
        if not isinstance(digest, str) or len(digest) != 64 or any(ch not in "0123456789abcdef" for ch in digest):
            raise ProductStageError(f"A local 64-character lowercase SHA-256 is required for {relative}")
        source = _source_file(ruby_root, relative)
        actual = sha256_file(source)
        if actual != digest:
            raise ProductStageError(f"SHA-256 mismatch for {relative}: expected {digest}, got {actual}")
        verified.append({"path": relative, "sha256": actual, "purpose": purpose})

    imports = manifest.get("imports")
    if imports != []:
        raise ProductStageError(
            "No proprietary Ruby import destinations are approved by this scaffold; imports must remain an empty array"
        )
    return {"schema_version": 1, "local_only": True, "required_files": verified, "imports": []}


def validate_aosp_workspace(aosp_root: Path) -> Path:
    """Reject non-AOSP paths and require the Android 17 PC reference tree."""
    try:
        root = aosp_root.resolve(strict=True)
    except OSError as error:
        raise ProductStageError(f"AOSP workspace does not exist: {aosp_root}") from error
    required = (
        Path(".repo/manifest.xml"),
        Path("build/make/core/main.mk"),
        Path("build/envsetup.sh"),
        Path("device/google/cuttlefish/AndroidProducts.mk"),
        Path("device/google/cuttlefish/vsoc_x86_64_only/pc/aosp_cf.mk"),
    )
    absent = [str(path) for path in required if not (root / path).is_file()]
    if absent:
        raise ProductStageError(
            f"Not a recognized Android 17/Cuttlefish Repo workspace at {root}; missing {', '.join(absent)}"
        )
    manifest_path = root / ".repo/manifest.xml"
    manifests_dir = (root / ".repo/manifests").resolve(strict=True)
    pending = [manifest_path]
    visited: set[Path] = set()
    project_count = 0
    while pending:
        current = pending.pop()
        try:
            resolved = current.resolve(strict=True)
            if current != manifest_path and not resolved.is_relative_to(manifests_dir):
                raise ProductStageError(f"Repo manifest include escapes .repo/manifests: {current}")
            if resolved in visited:
                raise ProductStageError(f"Repeated or cyclic Repo manifest include: {resolved}")
            visited.add(resolved)
            manifest_root = ET.parse(resolved).getroot()
        except ProductStageError:
            raise
        except (ET.ParseError, OSError) as error:
            raise ProductStageError(f"Cannot parse Repo manifest under {root}: {error}") from error
        if manifest_root.tag != "manifest":
            raise ProductStageError(f"Invalid Repo manifest root in {resolved}")
        project_count += len(manifest_root.findall("project"))
        for include in manifest_root.findall("include"):
            name = include.get("name")
            relative = Path(name) if isinstance(name, str) else Path()
            if not name or relative.is_absolute() or ".." in relative.parts:
                raise ProductStageError(f"Unsafe or empty Repo manifest include in {resolved}: {name!r}")
            pending.append(manifests_dir / relative)
    if project_count == 0:
        raise ProductStageError(f"Repo manifest and its includes have no project entries: {manifest_path}")
    cf_product = (root / required[4]).read_text(encoding="utf-8", errors="replace")
    if "PRODUCT_NAME := aosp_cf_x86_64_pc" not in cf_product:
        raise ProductStageError("The Cuttlefish PC compile reference is not the expected AOSP target")
    return root


def collect_product_files() -> list[tuple[Path, Path]]:
    """Return the explicitly stageable Android source files and relative names."""
    suffixes = {".mk", ".rc", ".xml", ".args"}
    files: list[tuple[Path, Path]] = []
    for source in sorted(PRODUCT_ROOT.rglob("*")):
        if not source.is_file() or source.is_symlink():
            continue
        relative = source.relative_to(PRODUCT_ROOT)
        if source.suffix in suffixes or source.name == "fstab.ps4":
            files.append((source, relative))
    if not files:
        raise ProductStageError(f"No stageable PS4 product files found under {PRODUCT_ROOT}")
    registration = (PRODUCT_ROOT / "AndroidProducts.mk").read_text(encoding="utf-8")
    if PRODUCT_LUNCH_CHOICE not in registration or PREVIOUS_PRODUCT_LUNCH_CHOICE in registration:
        raise ProductStageError(
            f"AndroidProducts.mk must register exactly the Android 17 choice {PRODUCT_LUNCH_CHOICE}"
        )
    return files


def _directory_matches(destination: Path, expected: dict[str, bytes]) -> bool:
    if not destination.is_dir() or destination.is_symlink():
        return False
    existing = {
        path.relative_to(destination).as_posix(): path
        for path in destination.rglob("*")
        if path.is_file() or path.is_symlink()
    }
    if set(existing) != set(expected):
        return False
    for relative, contents in expected.items():
        target = existing[relative]
        if target.is_symlink() or not target.is_file() or target.read_bytes() != contents:
            return False
    return True


def _expected_product_bytes(
    files: list[tuple[Path, Path]], adb_keys: bytes | None = None
) -> dict[str, bytes]:
    expected = {relative.as_posix(): source.read_bytes() for source, relative in files}
    if adb_keys is not None:
        expected["adb_keys"] = adb_keys
    return expected


def _destination_matches(
    destination: Path, files: list[tuple[Path, Path]], adb_keys: bytes | None = None
) -> bool:
    return _directory_matches(destination, _expected_product_bytes(files, adb_keys))


def _destination_matches_previous_scaffold(
    destination: Path,
    files: list[tuple[Path, Path]],
    adb_keys: bytes | None = None,
) -> bool:
    """Recognize only the known earlier scaffold variants for safe replacement."""
    expected = _expected_product_bytes(files)
    variants = [expected]
    device_mk_path = Path("device.mk").as_posix()
    device_mk = expected.get(device_mk_path)
    if device_mk is not None and device_mk.count(ADB_TCP_PRODUCT_BLOCK) == 1:
        old_without_tcp = dict(expected)
        old_without_tcp[device_mk_path] = device_mk.replace(ADB_TCP_PRODUCT_BLOCK, b"", 1)
        variants.append(old_without_tcp)

    for base in tuple(variants):
        device_mk = base.get(device_mk_path)
        if device_mk is None or device_mk.count(ADB_KEY_PRODUCT_BLOCK) != 1:
            continue
        for product_block in (ADB_KEY_PRODUCT_BLOCK, LEGACY_ADB_KEY_PRODUCT_BLOCK):
            old_with_key_line = dict(base)
            old_with_key_line[device_mk_path] = device_mk.replace(
                ADB_KEY_PRODUCT_BLOCK, product_block, 1
            )
            variants.append(old_with_key_line)
            old_keyless = dict(old_with_key_line)
            old_keyless[device_mk_path] = old_keyless[device_mk_path].replace(
                product_block, b"\n", 1
            )
            variants.append(old_keyless)
            if adb_keys is not None:
                old_with_staged_key = dict(old_with_key_line)
                old_with_staged_key["adb_keys"] = adb_keys
                variants.append(old_with_staged_key)

    # Also recognize the older lunch-name spelling for the exact same files.
    for variant in tuple(variants):
        registration_path = Path("AndroidProducts.mk").as_posix()
        old_registration = variant.get(registration_path)
        current = PRODUCT_LUNCH_CHOICE.encode("ascii")
        previous = PREVIOUS_PRODUCT_LUNCH_CHOICE.encode("ascii")
        if (old_registration is not None and old_registration.count(current) == 1
                and previous not in old_registration):
            old_lunch = dict(variant)
            old_lunch[registration_path] = old_registration.replace(current, previous, 1)
            variants.append(old_lunch)

    return any(_directory_matches(destination, variant) for variant in variants)


def _copy_to_staging_dir(
    parent: Path, files: list[tuple[Path, Path]], adb_keys: bytes
) -> tuple[Path, Path]:
    temporary_parent = Path(tempfile.mkdtemp(prefix=".boot28-ps4-product-", dir=parent))
    staged = temporary_parent / "ps4"
    for source, relative in files:
        target = staged / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
    (staged / "adb_keys").write_bytes(adb_keys)
    if not _destination_matches(staged, files, adb_keys):
        shutil.rmtree(temporary_parent, ignore_errors=True)
        raise ProductStageError("Staged product tree failed byte-for-byte source comparison")
    return temporary_parent, staged


def stage_product(
    aosp_root: Path,
    *,
    adb_public_key: Path,
    apply: bool = False,
    replace_managed_scaffold: bool = False,
) -> dict:
    """Plan or stage the product, with a reversible opt-in managed replacement."""
    root = validate_aosp_workspace(aosp_root)
    files = collect_product_files()
    adb_keys = read_adb_public_key(adb_public_key)
    destination = root / PRODUCT_AOSP_RELATIVE
    legacy_backup = root / LEGACY_BACKUP_RELATIVE
    legacy_backup_destination = root / LEGACY_BACKUP_DEST_RELATIVE
    migrate_legacy_backup = legacy_backup.exists() or legacy_backup.is_symlink()
    if migrate_legacy_backup:
        if legacy_backup.is_symlink() or not _destination_matches_previous_scaffold(
            legacy_backup, files, adb_keys
        ):
            raise ProductStageError(
                f"Refusing to move unrecognized product-discovery backup: {legacy_backup}"
            )
        if legacy_backup_destination.exists() or legacy_backup_destination.is_symlink():
            raise ProductStageError(
                f"Refusing to overwrite existing backup destination: {legacy_backup_destination}"
            )

    def move_legacy_backup() -> None:
        if migrate_legacy_backup:
            legacy_backup_destination.parent.mkdir(parents=True, exist_ok=True)
            os.rename(legacy_backup, legacy_backup_destination)

    if destination.exists() or destination.is_symlink():
        if _destination_matches(destination, files, adb_keys):
            if migrate_legacy_backup and not apply:
                return {
                    "status": "legacy_backup_move_ready",
                    "destination": str(destination),
                    "legacy_backup": str(legacy_backup),
                    "legacy_backup_destination": str(legacy_backup_destination),
                    "files": len(files) + 1,
                    "adb_public_key_staged": True,
                }
            move_legacy_backup()
            return {"status": "already_staged", "destination": str(destination),
                    "files": len(files) + 1, "adb_public_key_staged": True,
                    "legacy_backup_relocated": migrate_legacy_backup}
        if (not replace_managed_scaffold or not _destination_matches_previous_scaffold(
                destination, files, adb_keys)):
            raise ProductStageError(
                f"Refusing to overwrite or merge an existing product tree: {destination}"
            )
        backup = root / MANAGED_BACKUP_RELATIVE
        if backup.exists() or backup.is_symlink():
            raise ProductStageError(f"Refusing to overwrite existing scaffold backup: {backup}")
        if not apply:
            return {
                "status": "replacement_ready",
                "destination": str(destination),
                "backup": str(backup),
                "legacy_backup": str(legacy_backup) if migrate_legacy_backup else None,
                "legacy_backup_destination": str(legacy_backup_destination)
                if migrate_legacy_backup else None,
                "files": len(files) + 1,
            }
        temporary_parent, staged = _copy_to_staging_dir(destination.parent, files, adb_keys)
        try:
            backup.parent.mkdir(parents=True, exist_ok=True)
            move_legacy_backup()
            os.rename(destination, backup)
            try:
                os.rename(staged, destination)
            except OSError:
                os.rename(backup, destination)
                raise
        finally:
            shutil.rmtree(temporary_parent, ignore_errors=True)
        return {
            "status": "replaced",
            "destination": str(destination),
            "backup": str(backup),
            "files": len(files) + 1,
            "adb_public_key_staged": True,
            "legacy_backup_relocated": migrate_legacy_backup,
            "legacy_backup_destination": str(legacy_backup_destination)
            if migrate_legacy_backup else None,
        }
    if not apply:
        return {"status": "check_passed", "destination": str(destination),
                "files": len(files) + 1, "adb_public_key_validated": True,
                "legacy_backup": str(legacy_backup) if migrate_legacy_backup else None,
                "legacy_backup_destination": str(legacy_backup_destination)
                if migrate_legacy_backup else None}

    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary_parent, staged = _copy_to_staging_dir(destination.parent, files, adb_keys)
    try:
        move_legacy_backup()
        os.rename(staged, destination)
    finally:
        shutil.rmtree(temporary_parent, ignore_errors=True)
    return {"status": "staged", "destination": str(destination),
            "files": len(files) + 1, "adb_public_key_staged": True,
            "legacy_backup_relocated": migrate_legacy_backup}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--aosp-root", type=Path, help="Android 17 Repo workspace")
    parser.add_argument("--ruby-root", type=Path,
                        help="Local root containing the Ruby donor inputs; defaults to the configured environment variable")
    parser.add_argument("--manifest", type=Path, default=LOCAL_MANIFEST_PATH,
                        help=f"Local ignored manifest (default: {LOCAL_MANIFEST_PATH})")
    parser.add_argument("--adb-public-key", type=Path,
                        help="local Android adbkey.pub to stage as product/etc/security/adb_keys; never committed")
    parser.add_argument("--write-local-manifest", action="store_true",
                        help="Create the ignored manifest with current local hashes; never stages files")
    parser.add_argument("--apply", action="store_true",
                        help="Stage the source tree into AOSP after all checks; default is check-only")
    parser.add_argument("--replace-managed-scaffold", action="store_true",
                        help="Replace only the exact prior scaffold, after preserving it as a sibling backup")
    args = parser.parse_args(argv)

    try:
        template = _read_json(TEMPLATE_PATH)
        env_name = template.get("source_root_env")
        ruby_root = args.ruby_root or (Path(os.environ[env_name]) if isinstance(env_name, str) and os.environ.get(env_name) else None)
        if ruby_root is None:
            raise ProductStageError(
                f"Local Ruby source root is required; set {env_name} or pass --ruby-root"
            )
        if args.write_local_manifest:
            path = write_local_manifest(ruby_root, destination=args.manifest)
            print(f"Wrote local-only import manifest: {path}")
            return 0
        if args.aosp_root is None:
            raise ProductStageError("--aosp-root is required unless --write-local-manifest is used")
        if args.adb_public_key is None:
            raise ProductStageError(
                "--adb-public-key is required to stage the userdebug product's authenticated ADB key"
            )
        report = validate_local_manifest(args.manifest, ruby_root)
        stage = stage_product(
            args.aosp_root,
            adb_public_key=args.adb_public_key,
            apply=args.apply,
            replace_managed_scaffold=args.replace_managed_scaffold,
        )
        print(json.dumps({"inputs": report, "stage": stage}, indent=2, sort_keys=True))
        return 0
    except ProductStageError as error:
        parser.exit(2, f"error: {error}\n")


if __name__ == "__main__":
    raise SystemExit(main())
