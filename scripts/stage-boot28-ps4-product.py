#!/usr/bin/env python3
"""Validate local Ruby inputs and stage the BOOT28 PS4 product scaffold.

The default action is check-only. ``--apply`` copies only the tracked device
tree into an existing Android 17 Repo workspace. Proprietary files are not
copied; the local import manifest must explicitly keep its ``imports`` list
empty until individual assets pass compatibility review.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile
import xml.etree.ElementTree as ET


REPO_ROOT = Path(__file__).resolve().parents[1]
PRODUCT_ROOT = REPO_ROOT / "device/sony/ps4"
TEMPLATE_PATH = PRODUCT_ROOT / "local-imports.example.json"
LOCAL_MANIFEST_PATH = PRODUCT_ROOT / "local-imports.json"
PRODUCT_AOSP_RELATIVE = Path("device/sony/ps4")
PRODUCT_LUNCH_CHOICE = "gb01_ps4-cp2a-userdebug"
PREVIOUS_PRODUCT_LUNCH_CHOICE = "gb01_ps4-userdebug"
MANAGED_BACKUP_NAME = "ps4.boot28-pre-cp2a"


class ProductStageError(RuntimeError):
    """A fail-closed local input or staging error."""


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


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


def _expected_product_bytes(files: list[tuple[Path, Path]]) -> dict[str, bytes]:
    return {relative.as_posix(): source.read_bytes() for source, relative in files}


def _destination_matches(destination: Path, files: list[tuple[Path, Path]]) -> bool:
    return _directory_matches(destination, _expected_product_bytes(files))


def _destination_matches_previous_scaffold(destination: Path, files: list[tuple[Path, Path]]) -> bool:
    """Recognize only the prior scaffold, whose sole change is the lunch name."""
    expected = _expected_product_bytes(files)
    registration_path = Path("AndroidProducts.mk").as_posix()
    registration = expected.get(registration_path)
    current = PRODUCT_LUNCH_CHOICE.encode("ascii")
    previous = PREVIOUS_PRODUCT_LUNCH_CHOICE.encode("ascii")
    if registration is None or registration.count(current) != 1 or previous in registration:
        return False
    expected[registration_path] = registration.replace(current, previous, 1)
    return _directory_matches(destination, expected)


def _copy_to_staging_dir(parent: Path, files: list[tuple[Path, Path]]) -> tuple[Path, Path]:
    temporary_parent = Path(tempfile.mkdtemp(prefix=".boot28-ps4-product-", dir=parent))
    staged = temporary_parent / "ps4"
    for source, relative in files:
        target = staged / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
    if not _destination_matches(staged, files):
        shutil.rmtree(temporary_parent, ignore_errors=True)
        raise ProductStageError("Staged product tree failed byte-for-byte source comparison")
    return temporary_parent, staged


def stage_product(
    aosp_root: Path,
    *,
    apply: bool = False,
    replace_managed_scaffold: bool = False,
) -> dict:
    """Plan or stage the product, with a reversible opt-in managed replacement."""
    root = validate_aosp_workspace(aosp_root)
    files = collect_product_files()
    destination = root / PRODUCT_AOSP_RELATIVE
    if destination.exists() or destination.is_symlink():
        if _destination_matches(destination, files):
            return {"status": "already_staged", "destination": str(destination), "files": len(files)}
        if not replace_managed_scaffold or not _destination_matches_previous_scaffold(destination, files):
            raise ProductStageError(
                f"Refusing to overwrite or merge an existing product tree: {destination}"
            )
        backup = destination.with_name(MANAGED_BACKUP_NAME)
        if backup.exists() or backup.is_symlink():
            raise ProductStageError(f"Refusing to overwrite existing scaffold backup: {backup}")
        if not apply:
            return {
                "status": "replacement_ready",
                "destination": str(destination),
                "backup": str(backup),
                "files": len(files),
            }
        temporary_parent, staged = _copy_to_staging_dir(destination.parent, files)
        try:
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
            "files": len(files),
        }
    if not apply:
        return {"status": "check_passed", "destination": str(destination), "files": len(files)}

    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary_parent, staged = _copy_to_staging_dir(destination.parent, files)
    try:
        os.rename(staged, destination)
    finally:
        shutil.rmtree(temporary_parent, ignore_errors=True)
    return {"status": "staged", "destination": str(destination), "files": len(files)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--aosp-root", type=Path, help="Android 17 Repo workspace")
    parser.add_argument("--ruby-root", type=Path,
                        help="Local root containing the Ruby donor inputs; defaults to the configured environment variable")
    parser.add_argument("--manifest", type=Path, default=LOCAL_MANIFEST_PATH,
                        help=f"Local ignored manifest (default: {LOCAL_MANIFEST_PATH})")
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
        report = validate_local_manifest(args.manifest, ruby_root)
        stage = stage_product(
            args.aosp_root,
            apply=args.apply,
            replace_managed_scaffold=args.replace_managed_scaffold,
        )
        print(json.dumps({"inputs": report, "stage": stage}, indent=2, sort_keys=True))
        return 0
    except ProductStageError as error:
        parser.exit(2, f"error: {error}\n")


if __name__ == "__main__":
    raise SystemExit(main())
