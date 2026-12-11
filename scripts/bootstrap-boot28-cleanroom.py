#!/usr/bin/env python3
"""Recreate the pinned Android 17 BOOT28 source workspace."""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Callable
from urllib.parse import urljoin, urlsplit


REPO_URL = "https://gerrit.googlesource.com/git-repo"
REPO_REV = "v2.74.1"
PINNED_MANIFEST_SHA256 = "9c198bb3d1f42bad6ec813cd5660c75eafcfcbf6a4255fafceedfdd7d0afbadb"
PINNED_PROJECT_COUNT = 1087
MIN_SOURCE_GIB = 250
MIN_OUTPUT_GIB = 150
WORKSPACE_MARKER = ".boot28-cleanroom-owner.json"
OUTPUT_MARKER = ".boot28-output-owner.json"
REPORT_NAME = "boot28-setup-report.json"
MARKER_SCHEMA = 1

PATCH_SETS = {
    "core": [
        ("0001-ps4-legacy-kms-hwc3.patch", "external/drm_hwcomposer"),
        ("0002-x86_64-jaguar-variant.patch", "build/soong"),
        ("0003-cuttlefish-jaguar-build-context.patch", "device/google/cuttlefish"),
        ("0004-runtime-apex-protobuf.patch", "external/protobuf"),
        ("0005-minigbm-amdgpu-linear-backend.patch", "external/minigbm"),
        ("0008-lzma-keep-vaes-out-of-aes-dispatch.patch", "external/lzma"),
        ("0009-abseil-hash-legacy-aesni.patch", "external/abseil-cpp"),
        ("0010-zlib-legacy-pclmul-dispatch.patch", "external/zlib"),
        ("0011-ruby-absl-protobuf-abi.patch", "."),
        ("0012-siso-external-outdir-config-path.patch", "build/soong"),
        ("0013-ci-test-package-external-outdir.patch", "build/soong"),
        ("0014-jaguar-enable-aes-pclmul-baseline.patch", "build/soong"),
        ("0015-abseil-use-aesni-with-legacy-opcodes.patch", "external/abseil-cpp"),
        ("0016-angle-abseil-legacy-aesni.patch", "external/angle"),
        ("0017-hwui-ruby-system-abi.patch", "."),
        ("0018-ps4-eng-first-stage-debug-resources.patch", "system/core"),
        ("0019-soong-aconfig-sdk-validation.patch", "build/soong"),
        ("0020-minigbm-mesa-gbm-backend.patch", "external/minigbm"),
        ("0021-vold-ps4-storage-guard.patch", "system/vold"),
        ("0022-dex2oat-board-instruction-set-features.patch", "build/make"),
        ("0023-boringssl-sk-sort-and-dedup.patch", "external/boringssl"),
    ],
    "mesa-gbm": [
        ("0001-ps4-legacy-kms-hwc3.patch", "external/drm_hwcomposer"),
        ("0002-x86_64-jaguar-variant.patch", "build/soong"),
        ("0003-cuttlefish-jaguar-build-context.patch", "device/google/cuttlefish"),
        ("0004-runtime-apex-protobuf.patch", "external/protobuf"),
        ("0005-minigbm-amdgpu-linear-backend.patch", "external/minigbm"),
        ("0006-minigbm-amdgpu-mesa-gbm-allocator.patch", "external/minigbm"),
        ("0008-lzma-keep-vaes-out-of-aes-dispatch.patch", "external/lzma"),
        ("0009-abseil-hash-legacy-aesni.patch", "external/abseil-cpp"),
        ("0010-zlib-legacy-pclmul-dispatch.patch", "external/zlib"),
        ("0011-ruby-absl-protobuf-abi.patch", "."),
        ("0012-siso-external-outdir-config-path.patch", "build/soong"),
        ("0013-ci-test-package-external-outdir.patch", "build/soong"),
        ("0014-jaguar-enable-aes-pclmul-baseline.patch", "build/soong"),
        ("0015-abseil-use-aesni-with-legacy-opcodes.patch", "external/abseil-cpp"),
        ("0016-angle-abseil-legacy-aesni.patch", "external/angle"),
        ("0017-hwui-ruby-system-abi.patch", "."),
        ("0018-ps4-eng-first-stage-debug-resources.patch", "system/core"),
        ("0019-soong-aconfig-sdk-validation.patch", "build/soong"),
        ("0020-minigbm-mesa-gbm-backend.patch", "external/minigbm"),
        ("0021-vold-ps4-storage-guard.patch", "system/vold"),
        ("0022-dex2oat-board-instruction-set-features.patch", "build/make"),
        ("0023-boringssl-sk-sort-and-dedup.patch", "external/boringssl"),
    ],
    "all": [
        ("0001-ps4-legacy-kms-hwc3.patch", "external/drm_hwcomposer"),
        ("0002-x86_64-jaguar-variant.patch", "build/soong"),
        ("0003-cuttlefish-jaguar-build-context.patch", "device/google/cuttlefish"),
        ("0004-runtime-apex-protobuf.patch", "external/protobuf"),
        ("0005-minigbm-amdgpu-linear-backend.patch", "external/minigbm"),
        ("0006-minigbm-amdgpu-mesa-gbm-allocator.patch", "external/minigbm"),
        ("0007-aconfig-java-sdk-check-type.patch", "build/soong"),
        ("0008-lzma-keep-vaes-out-of-aes-dispatch.patch", "external/lzma"),
        ("0009-abseil-hash-legacy-aesni.patch", "external/abseil-cpp"),
        ("0010-zlib-legacy-pclmul-dispatch.patch", "external/zlib"),
        ("0011-ruby-absl-protobuf-abi.patch", "."),
        ("0012-siso-external-outdir-config-path.patch", "build/soong"),
        ("0013-ci-test-package-external-outdir.patch", "build/soong"),
        ("0014-jaguar-enable-aes-pclmul-baseline.patch", "build/soong"),
        ("0015-abseil-use-aesni-with-legacy-opcodes.patch", "external/abseil-cpp"),
        ("0016-angle-abseil-legacy-aesni.patch", "external/angle"),
        ("0017-hwui-ruby-system-abi.patch", "."),
        ("0018-ps4-eng-first-stage-debug-resources.patch", "system/core"),
        ("0019-soong-aconfig-sdk-validation.patch", "build/soong"),
        ("0020-minigbm-mesa-gbm-backend.patch", "external/minigbm"),
        ("0021-vold-ps4-storage-guard.patch", "system/vold"),
        ("0022-dex2oat-board-instruction-set-features.patch", "build/make"),
        ("0023-boringssl-sk-sort-and-dedup.patch", "external/boringssl"),
    ],
}


def run(argv: list[str], *, cwd: Path | None = None, check: bool = True,
        env: dict[str, str] | None = None,
        capture_output: bool = False) -> subprocess.CompletedProcess[str]:
    print("+ " + " ".join(shlex.quote(str(part)) for part in argv), flush=True)
    result = subprocess.run(
        [str(part) for part in argv], cwd=cwd, env=env, text=True,
        stdout=subprocess.PIPE if capture_output else None,
        stderr=subprocess.PIPE if capture_output else None, check=False,
    )
    if check and result.returncode:
        detail = (result.stderr or "").strip() if capture_output else ""
        suffix = f"\n{detail}" if detail else ""
        raise RuntimeError(f"command exited {result.returncode}: {argv[0]}{suffix}")
    return result


def verify_manifest(path: Path, *, expected_count: int = PINNED_PROJECT_COUNT,
                    expected_digest: str = PINNED_MANIFEST_SHA256) -> tuple[int, str]:
    root = ET.parse(path).getroot()
    projects = root.findall("project")
    if not projects:
        raise RuntimeError(f"manifest contains no projects: {path}")
    for project in projects:
        revision = project.get("revision", "")
        if not re.fullmatch(r"[0-9a-f]{40}", revision):
            name = project.get("name", "<unnamed>")
            raise RuntimeError(f"project {name} is not pinned to a 40-character commit")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if len(projects) != expected_count:
        raise RuntimeError(
            f"pinned manifest has {len(projects)} projects; expected {expected_count}"
        )
    if digest != expected_digest:
        raise RuntimeError(
            f"pinned manifest SHA-256 is {digest}; expected {expected_digest}"
        )
    return len(projects), digest


def normalize_repo_url(value: str) -> str:
    """Normalize harmless URL formatting without hiding host/repository changes."""
    value = value.strip().rstrip("/")
    if value.endswith(".git"):
        value = value[:-4]
    return value.rstrip("/")


def resolve_fetch_url(fetch: str, manifest_origin: str | None) -> str:
    """Resolve relative Repo remote fetch values against the manifest repository origin."""
    fetch = fetch.strip()
    parsed = urlsplit(fetch)
    if parsed.scheme or fetch.startswith("//"):
        return normalize_repo_url(fetch)
    if not manifest_origin:
        raise RuntimeError(
            f"manifest uses relative remote fetch {fetch!r}, but .repo/manifests origin is unavailable"
        )
    origin = normalize_repo_url(manifest_origin)
    return normalize_repo_url(urljoin(origin, fetch))


def project_identities(manifest_data: str | bytes,
                       manifest_origin: str | None = None) -> dict[str, dict[str, str]]:
    if isinstance(manifest_data, bytes):
        manifest_data = manifest_data.decode("utf-8")
    root = ET.fromstring(manifest_data)
    remotes = {node.get("name", ""): node.get("fetch", "")
               for node in root.findall("remote")}
    default = root.find("default")
    default_remote = default.get("remote", "") if default is not None else ""
    result: dict[str, dict[str, str]] = {}
    for project in root.findall("project"):
        name = project.get("name", "")
        path = project.get("path", name)
        remote_name = project.get("remote", default_remote)
        fetch = remotes.get(remote_name, "")
        base_url = resolve_fetch_url(fetch, manifest_origin) if fetch else ""
        url = normalize_repo_url(urljoin(base_url.rstrip("/") + "/", name.lstrip("/"))) if base_url else ""
        revision = project.get("revision", "").lower()
        if not path or path in result:
            raise RuntimeError(f"manifest contains an empty or duplicate project path: {path!r}")
        if not name or not url:
            raise RuntimeError(f"manifest project {path} has no resolvable upstream repository")
        if not re.fullmatch(r"[0-9a-f]{40}", revision):
            raise RuntimeError(f"manifest project {path} is not resolved to a 40-character commit")
        result[path] = {"name": name, "url": url, "revision": revision}
    return result


def compare_manifests(pinned_data: str | bytes,
                      resolved_data: str | bytes,
                      manifest_origin: str | None = None) -> dict[str, object]:
    pinned = project_identities(pinned_data)
    resolved = project_identities(resolved_data, manifest_origin)
    pinned_paths, resolved_paths = set(pinned), set(resolved)
    missing = sorted(pinned_paths - resolved_paths)
    extra = sorted(resolved_paths - pinned_paths)
    revision_mismatches = []
    repository_mismatches = []
    name_mismatches = []
    for path in sorted(pinned_paths & resolved_paths):
        expected, actual = pinned[path], resolved[path]
        if expected["revision"] != actual["revision"]:
            revision_mismatches.append({
                "path": path, "expected": expected["revision"],
                "actual": actual["revision"],
            })
        if expected["url"] != actual["url"]:
            repository_mismatches.append({
                "path": path, "expected": expected["url"],
                "actual": actual["url"],
            })
        if expected["name"] != actual["name"]:
            name_mismatches.append({
                "path": path, "expected": expected["name"],
                "actual": actual["name"],
            })
    return {
        "pinned_project_count": len(pinned),
        "resolved_project_count": len(resolved),
        "resolved_projects": resolved,
        "missing_paths": missing,
        "extra_paths": extra,
        "repository_mismatches": repository_mismatches,
        "name_mismatches": name_mismatches,
        "revision_mismatches": revision_mismatches,
        "matches": not (missing or extra or repository_mismatches
                        or name_mismatches or revision_mismatches),
    }


def verify_resolved_manifest(pinned_data: str | bytes,
                             resolved_data: str | bytes,
                             manifest_origin: str | None = None) -> dict[str, object]:
    comparison = compare_manifests(pinned_data, resolved_data, manifest_origin)
    linux_host_exclusions = {
        "prebuilts/clang/host/darwin-x86",
        "prebuilts/go/darwin-x86",
        "prebuilts/rust-toolchain/darwin",
    }
    if (
        sys.platform.startswith("linux")
        and set(comparison["missing_paths"]) == linux_host_exclusions
        and not any(comparison[key] for key in (
            "extra_paths", "repository_mismatches",
            "name_mismatches", "revision_mismatches",
        ))
    ):
        comparison["host_excluded_paths"] = sorted(linux_host_exclusions)
        comparison["full_manifest_matches"] = False
        comparison["matches"] = True
    if not comparison["matches"]:
        summary = ", ".join(
            f"{key}={len(comparison[key])}"
            for key in ("missing_paths", "extra_paths", "repository_mismatches",
                        "name_mismatches", "revision_mismatches")
            if comparison[key]
        )
        raise RuntimeError(f"resolved Repo manifest differs from the pinned source: {summary}")
    return comparison


def get_manifest_origin(source: Path) -> str | None:
    """Read the origin URL for this Repo checkout's manifest Git project."""
    manifest_project = source / ".repo" / "manifests"
    if not manifest_project.is_dir():
        return None
    result = run(["git", "-C", str(manifest_project), "remote", "get-url", "origin"],
                 check=False, capture_output=True)
    if result.returncode:
        return None
    origin = (result.stdout or "").strip()
    return origin or None


def atomic_json(path: Path, value: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(value, stream, indent=2, sort_keys=True)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def read_json(path: Path) -> dict[str, object] | None:
    if not path.exists():
        return None
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise RuntimeError(f"invalid ownership marker {path}: {error}") from error
    if not isinstance(value, dict):
        raise RuntimeError(f"invalid ownership marker {path}: expected JSON object")
    return value


def nonempty_directory(path: Path) -> bool:
    return path.is_dir() and next(path.iterdir(), None) is not None


def ensure_workspace_owned(workspace: Path, source: Path, output: Path,
                           manifest_digest: str, project_count: int,
                           profile: str, resume: bool,
                           allow_legacy_adoption: bool = False) -> dict[str, object]:
    """Claim a new cleanroom workspace or verify an existing claim before reuse."""
    workspace.mkdir(parents=True, exist_ok=True)
    if source.is_symlink():
        raise RuntimeError(f"refusing a redirected source workspace symlink: {source}")
    repo_metadata = source / ".repo"
    if repo_metadata.is_symlink():
        raise RuntimeError(f"refusing redirected Repo metadata symlink: {repo_metadata}")
    if source.exists() and not source.is_dir():
        raise RuntimeError(f"source workspace path exists and is not a directory: {source}")
    source_marker = workspace / WORKSPACE_MARKER
    expected = {
        "schema": MARKER_SCHEMA,
        "workspace": str(workspace),
        "source": str(source),
        "output": str(output),
        "manifest_sha256": manifest_digest,
        "project_count": project_count,
        "profile": profile,
    }
    actual = read_json(source_marker)
    if actual is None:
        if nonempty_directory(source):
            if not (resume and allow_legacy_adoption and (source / ".repo").is_dir()):
                raise RuntimeError(
                    f"refusing unowned nonempty source directory {source}; "
                    "a legacy workspace can be adopted only with --resume after its pinned "
                    "manifest is verified"
                )
            atomic_json(source_marker, {
                **expected, "created_utc": utc_now(), "adopted_legacy_workspace": True,
            })
        else:
            if resume:
                raise RuntimeError(
                    f"--resume requires this script's ownership marker or a verifiable "
                    f"legacy Repo workspace: {source_marker}"
                )
            atomic_json(source_marker, {**expected, "created_utc": utc_now()})
    else:
        if not resume:
            raise RuntimeError(
                f"workspace is already owned by BOOT28; pass --resume to continue: {source_marker}"
            )
        mismatches = [key for key, value in expected.items() if actual.get(key) != value]
        if mismatches:
            raise RuntimeError(
                "workspace ownership does not match this invocation: " + ", ".join(mismatches)
            )
        if nonempty_directory(source) and not (source / ".repo").is_dir():
            raise RuntimeError(
                f"owned source directory has files but no Repo metadata; refusing unrelated workspace: {source}"
            )
    return {**expected, "resume": resume}


def verify_legacy_workspace_manifest(source: Path, pinned_manifest: Path) -> dict[str, object]:
    """Permit explicit recovery of old script workspaces only when Repo metadata matches."""
    if (source / ".repo").is_symlink() or not (source / ".repo").is_dir():
        raise RuntimeError(f"legacy workspace has no Repo metadata: {source}")
    repo_root = (source / ".repo").resolve()
    repo_manifest = source / ".repo" / "manifest.xml"
    if not repo_manifest.is_file():
        raise RuntimeError(f"legacy workspace has no initialized Repo manifest: {repo_manifest}")
    resolved_manifest = repo_manifest.resolve()
    if resolved_manifest != repo_root and repo_root not in resolved_manifest.parents:
        raise RuntimeError(f"Repo manifest resolves outside its metadata directory: {repo_manifest}")
    return verify_resolved_manifest(pinned_manifest.read_bytes(), resolved_manifest.read_bytes())


def ensure_output_owned(output: Path, workspace: Path, manifest_digest: str) -> None:
    output.mkdir(parents=True, exist_ok=True)
    marker_path = output / OUTPUT_MARKER
    expected = {
        "schema": MARKER_SCHEMA,
        "workspace": str(workspace),
        "output": str(output),
        "manifest_sha256": manifest_digest,
    }
    actual = read_json(marker_path)
    if actual is None:
        other_entries = [entry for entry in output.iterdir() if entry.name != OUTPUT_MARKER]
        if other_entries:
            raise RuntimeError(
                f"refusing to use nonempty unowned build output directory: {output}"
            )
        # An empty output is safe to claim whether this is initial setup or a
        # retry that stopped before output ownership was recorded.
        atomic_json(marker_path, {**expected, "created_utc": utc_now()})
    else:
        mismatches = [key for key, value in expected.items() if actual.get(key) != value]
        if mismatches:
            raise RuntimeError(
                "build output ownership does not match this invocation: " + ", ".join(mismatches)
            )


def utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def allocated_bytes(root: Path,
                    seen_inodes: set[tuple[int, int]] | None = None) -> int:
    """Estimate allocated bytes below a tree, excluding symlinks and duplicate inodes."""
    if not root.exists():
        return 0
    seen = seen_inodes if seen_inodes is not None else set()
    total = 0
    stack = [root]
    while stack:
        current = stack.pop()
        try:
            entries = list(os.scandir(current)) if current.is_dir() and not current.is_symlink() else []
        except OSError as error:
            raise RuntimeError(f"cannot inspect existing data at {current}: {error}") from error
        for entry in entries:
            try:
                if entry.is_symlink():
                    continue
                info = entry.stat(follow_symlinks=False)
            except OSError as error:
                raise RuntimeError(f"cannot inspect existing data at {entry.path}: {error}") from error
            identity = (info.st_dev, info.st_ino)
            if identity not in seen:
                seen.add(identity)
                total += getattr(info, "st_blocks", 0) * 512 or info.st_size
            if entry.is_dir(follow_symlinks=False):
                stack.append(Path(entry.path))
    return total


def filesystem_device(path: Path) -> int:
    candidate = path
    while not candidate.exists():
        if candidate.parent == candidate:
            raise RuntimeError(f"no existing ancestor for storage path {path}")
        candidate = candidate.parent
    return candidate.stat().st_dev


def check_storage(source: Path, output: Path) -> dict[str, object]:
    source_parent = source.parent
    output_parent = output.parent
    source_dev = filesystem_device(source_parent)
    output_dev = filesystem_device(output_parent)
    seen_inodes: set[tuple[int, int]] = set()
    source_allocated = allocated_bytes(source, seen_inodes)
    output_allocated = allocated_bytes(output, seen_inodes)
    source_free = shutil.disk_usage(source_parent).free
    output_free = shutil.disk_usage(output_parent).free
    gib = 1024 ** 3
    if source_dev == output_dev:
        available_plus_existing = source_free + source_allocated + output_allocated
        required = (MIN_SOURCE_GIB + MIN_OUTPUT_GIB) * gib
        if available_plus_existing < required:
            raise RuntimeError(
                "source and output share a filesystem with only "
                f"{available_plus_existing / gib:.1f} GiB of free-plus-existing target data; "
                f"need {required / gib:.0f} GiB total"
            )
    else:
        source_available = source_free + source_allocated
        output_available = output_free + output_allocated
        if source_available < MIN_SOURCE_GIB * gib:
            raise RuntimeError(
                f"source filesystem has {source_available / gib:.1f} GiB of free-plus-existing "
                f"source data; need {MIN_SOURCE_GIB} GiB"
            )
        if output_available < MIN_OUTPUT_GIB * gib:
            raise RuntimeError(
                f"output filesystem has {output_available / gib:.1f} GiB of free-plus-existing "
                f"output data; need {MIN_OUTPUT_GIB} GiB"
            )
    return {
        "source_device": source_dev,
        "output_device": output_dev,
        "same_filesystem": source_dev == output_dev,
        "source_free_bytes": source_free,
        "output_free_bytes": output_free,
        "source_existing_allocated_bytes": source_allocated,
        "output_existing_allocated_bytes": output_allocated,
        "minimum_source_gib": MIN_SOURCE_GIB,
        "minimum_output_gib": MIN_OUTPUT_GIB,
        "accounting": "free bytes plus allocated bytes already present in managed source/output trees",
    }


def prepare_manifest_repo(manifest: Path, workspace: Path) -> Path:
    manifest_repo = workspace / ".boot28-pinned-manifest"
    git_dir = manifest_repo / ".git"
    workspace.mkdir(parents=True, exist_ok=True)
    if not manifest_repo.exists():
        manifest_repo.mkdir()
    elif git_dir.is_symlink() or not git_dir.is_dir():
        raise RuntimeError(f"refusing to use non-managed manifest directory: {manifest_repo}")

    if not git_dir.exists():
        run(["git", "-c", "init.defaultBranch=main", "init"], cwd=manifest_repo)
    else:
        top = run(["git", "rev-parse", "--show-toplevel"], cwd=manifest_repo,
                  capture_output=True)
        if Path(top.stdout.strip()).resolve() != manifest_repo.resolve():
            raise RuntimeError(f"manifest repository has an unexpected Git root: {manifest_repo}")
        existing_manifest = manifest_repo / "default.xml"
        if (not existing_manifest.is_file()
                or hashlib.sha256(existing_manifest.read_bytes()).digest()
                != hashlib.sha256(manifest.read_bytes()).digest()):
            raise RuntimeError(
                f"existing pinned-manifest repository does not contain the expected manifest: {manifest_repo}"
            )
        status = run(["git", "status", "--porcelain", "--untracked-files=all"],
                     cwd=manifest_repo, capture_output=True)
        if status.stdout.strip():
            raise RuntimeError(
                f"existing pinned-manifest repository has local changes: {manifest_repo}"
            )
    run(["git", "config", "user.name", "BOOT28 clean-room setup"], cwd=manifest_repo)
    run(["git", "config", "user.email", "boot28-cleanroom@localhost"], cwd=manifest_repo)
    shutil.copyfile(manifest, manifest_repo / "default.xml")
    run(["git", "add", "default.xml"], cwd=manifest_repo)
    staged = run(["git", "diff", "--cached", "--quiet"], cwd=manifest_repo, check=False)
    if staged.returncode:
        run(["git", "commit", "-m", "Pin Android 17 source revisions"], cwd=manifest_repo)
    run(["git", "checkout", "-B", "boot28-pinned"], cwd=manifest_repo)
    return manifest_repo


def split_patch(patch_data: str) -> tuple[str, list[tuple[str, str]]]:
    """Split a Git-format patch into its preamble and individual file sections."""
    lines = patch_data.splitlines(keepends=True)
    starts = [i for i, line in enumerate(lines) if line.startswith("diff --git ")]
    if not starts:
        raise RuntimeError("patch contains no diff --git sections")
    preamble = "".join(lines[:starts[0]])
    sections = []
    for index, start in enumerate(starts):
        end = starts[index + 1] if index + 1 < len(starts) else len(lines)
        match = re.match(r"diff --git a/(.+?) b/(.+)\s*$", lines[start].rstrip("\r\n"))
        if not match:
            raise RuntimeError(f"unsupported diff header in patch: {lines[start].rstrip()}")
        old_path, new_path = match.groups()
        if old_path != new_path:
            raise RuntimeError(f"rename/copy patch paths are not supported: {old_path} -> {new_path}")
        sections.append((old_path, "".join(lines[start:end])))
    return preamble, sections


def find_repo_project(source: Path, relative_file: str) -> tuple[Path, int]:
    """Find the deepest Repo project containing a source-relative file path."""
    candidate = source / relative_file
    if not candidate.exists() and not candidate.parent.exists():
        # For newly added files, ascend from the path without requiring the leaf.
        candidate = candidate.parent
    else:
        candidate = candidate.parent
    candidate = candidate.resolve(strict=False)
    source = source.resolve()
    while candidate == source or source in candidate.parents:
        marker = candidate / ".git"
        if marker.is_dir() or marker.is_file():
            project_path = candidate.relative_to(source)
            strip_components = len(project_path.parts) + 1  # a/<project>/... -> project-relative
            return candidate, strip_components
        if candidate == source:
            break
        candidate = candidate.parent
    raise RuntimeError(f"no Repo Git project contains patch path {relative_file}")


def apply_patch_group(base: Path, patch_data: str, strip_components: int,
                      files: list[str]) -> dict[str, object]:
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".patch",
                                     prefix="boot28-patch-", delete=False) as stream:
        stream.write(patch_data)
        temporary = Path(stream.name)
    try:
        prefix = ["git", "apply", f"-p{strip_components}"]
        forward = run([*prefix, "--check", str(temporary)], cwd=base, check=False,
                      capture_output=True)
        if forward.returncode == 0:
            run([*prefix, str(temporary)], cwd=base)
            status = "applied"
        else:
            reverse = run([*prefix, "--reverse", "--check", str(temporary)],
                          cwd=base, check=False, capture_output=True)
            if reverse.returncode == 0:
                status = "already_applied"
            else:
                detail = (forward.stderr or reverse.stderr or "").strip()
                suffix = f": {detail}" if detail else ""
                raise RuntimeError(
                    f"patch does not apply cleanly to Repo project {base}; "
                    f"source revisions or local edits differ{suffix}"
                )
    finally:
        temporary.unlink(missing_ok=True)
    return {"project": str(base), "strip_components": strip_components,
            "files": files, "status": status}


def apply_patch(source: Path, patch_file: Path, project_path: str,
                progress: Callable[[dict[str, object]], None] | None = None) -> dict[str, object]:
    patch_data = patch_file.read_text(encoding="utf-8")
    if project_path != ".":
        base = source / project_path
        marker = base / ".git"
        if not base.is_dir() or not (marker.is_dir() or marker.is_file()):
            raise RuntimeError(f"patch target is absent or is not a Repo Git project: {base}")
        _, sections = split_patch(patch_data)
        project_parts = Path(project_path).parts
        prefix_matches = [
            tuple(Path(old).parts[:len(project_parts)]) == project_parts
            for old, _ in sections
        ]
        if any(prefix_matches) and not all(prefix_matches):
            raise RuntimeError(
                f"{patch_file.name} mixes project-relative and AOSP-root-relative paths"
            )
        # Most patches are project-relative (a/Android.bp); a small number,
        # including 0007, are exported from the AOSP root (a/build/soong/...).
        strip_components = len(project_parts) + 1 if all(prefix_matches) else 1
        result = apply_patch_group(base, patch_data, strip_components,
                                   [old for old, _ in sections])
        result["patch"] = patch_file.name
        result["projects"] = [{key: value for key, value in result.items()
                               if key in ("project", "strip_components", "files", "status")}]
        if progress is not None:
            progress({"patch": patch_file.name, **result["projects"][0]})
        return result

    preamble, sections = split_patch(patch_data)
    groups: dict[tuple[Path, int], list[tuple[str, str]]] = {}
    for relative_file, section in sections:
        base, strip_components = find_repo_project(source, relative_file)
        groups.setdefault((base, strip_components), []).append((relative_file, section))

    results = []
    for (base, strip_components), grouped_sections in sorted(
            groups.items(), key=lambda item: str(item[0][0])):
        data = preamble + "".join(section for _, section in grouped_sections)
        result = apply_patch_group(base, data, strip_components,
                                   [file for file, _ in grouped_sections])
        results.append(result)
        if progress is not None:
            progress({"patch": patch_file.name, **result})
    status = "already_applied" if all(x["status"] == "already_applied" for x in results) else "applied"
    report = {"patch": patch_file.name, "status": status, "projects": results}
    print(f"{status.replace('_', ' ').title()} {patch_file.name}", flush=True)
    return report


def configure_out(source: Path, output: Path) -> None:
    output.mkdir(parents=True, exist_ok=True)
    link = source / "out"
    if link.is_symlink():
        if link.resolve(strict=False) != output.resolve():
            raise RuntimeError(f"{link} points somewhere else; refusing to replace it")
    elif link.exists():
        raise RuntimeError(f"{link} already exists and is not a symlink")
    else:
        link.symlink_to(output.resolve(), target_is_directory=True)


def ensure_disjoint_paths(source: Path, output: Path) -> None:
    if source == output or source in output.parents or output in source.parents:
        raise RuntimeError(
            f"source and output directories must not overlap: source={source}, output={output}"
        )


def ensure_output_avoids_reserved_paths(workspace: Path, output: Path) -> None:
    reserved = workspace / ".boot28-pinned-manifest"
    if output == reserved or output in reserved.parents or reserved in output.parents:
        raise RuntimeError(
            f"--out-dir overlaps the bootstrap's pinned manifest repository: {reserved}"
        )


def build_instructions(source: Path, jobs: int) -> str:
    targets = (
        "android.hardware.composer.hwc3-service.drm gralloc.minigbm libgbm "
        "com.android.runtime init_first_stage init_second_stage com.android.adbd apexd "
        "android.hardware.security.keymint-service.nonsecure"
    )
    commands = [
        f"source build/envsetup.sh && lunch aosp_cf_x86_64_pc-cp2a-userdebug && m -j{jobs} nothing",
        f"source build/envsetup.sh && lunch aosp_cf_x86_64_pc-cp2a-userdebug && m -j{jobs} {targets}",
    ]
    output = ["Fish build commands:", f"cd {shlex.quote(str(source))}", "set -gx OUT_DIR out"]
    output.extend(f"bash -c {shlex.quote(command)}" for command in commands)
    output.extend([
        "",
        "Bash build commands:",
        f"cd {shlex.quote(str(source))}",
        "export OUT_DIR=out",
    ])
    output.extend(f"bash -c {shlex.quote(command)}" for command in commands)
    return "\n".join(output)


def validate_jobs(jobs: int) -> None:
    if jobs < 1:
        raise ValueError("--jobs must be a positive integer")


def write_setup_report(workspace: Path, report: dict[str, object]) -> None:
    report["updated_utc"] = utc_now()
    atomic_json(workspace / REPORT_NAME, report)


def main() -> int:
    project = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", required=True, type=Path,
                        help="dedicated cleanroom workspace; source requires 250 GiB and output 150 GiB")
    parser.add_argument("--out-dir", type=Path,
                        help="build output directory; defaults to WORKSPACE/aosp-out")
    parser.add_argument("--manifest", type=Path,
                        default=project / "docs/BOOT28/aosp/manifests/android17-full-pinned.xml")
    parser.add_argument("--jobs", type=int, default=6)
    parser.add_argument("--profile", choices=sorted(PATCH_SETS), default="core",
                        help="core is the current linear Minigbm baseline; mesa-gbm/all include experiments")
    parser.add_argument("--resume", action="store_true",
                        help="resume an owned workspace, or adopt a legacy Repo workspace after manifest verification")
    parser.add_argument("--repo", default="repo", help="Repo launcher executable")
    args = parser.parse_args()

    try:
        validate_jobs(args.jobs)
    except ValueError as error:
        parser.error(str(error))
    manifest = args.manifest.expanduser().resolve()
    workspace = args.workspace.expanduser().resolve()
    source = workspace / "android17-full"
    output = (args.out_dir or workspace / "aosp-out").expanduser().resolve()
    try:
        ensure_disjoint_paths(source, output)
        ensure_output_avoids_reserved_paths(workspace, output)
    except RuntimeError as error:
        parser.error(str(error))
    if not manifest.is_file():
        parser.error(f"pinned manifest does not exist: {manifest}")
    if shutil.which(args.repo) is None:
        parser.error("Repo launcher not found; install repo before running this command")
    count, digest = verify_manifest(manifest)

    report: dict[str, object] = {
        "schema": 1,
        "status": "starting",
        "tool": Path(__file__).name,
        "repo_revision": REPO_REV,
        "profile": args.profile,
        "jobs": args.jobs,
        "workspace": str(workspace),
        "source": str(source),
        "output": str(output),
        "manifest": str(manifest),
        "manifest_sha256": digest,
        "project_count": count,
        "patches": [],
        "commands": [],
    }
    workspace_ready = False
    try:
        allow_legacy_adoption = False
        if (args.resume and not (workspace / WORKSPACE_MARKER).exists()
                and nonempty_directory(source)):
            report["legacy_workspace_manifest"] = verify_legacy_workspace_manifest(
                source, manifest
            )
            allow_legacy_adoption = True
        workspace_state = ensure_workspace_owned(
            workspace, source, output, digest, count, args.profile, args.resume,
            allow_legacy_adoption=allow_legacy_adoption,
        )
        workspace_ready = True
        report["workspace_ownership"] = workspace_state
        output.parent.mkdir(parents=True, exist_ok=True)
        ensure_output_owned(output, workspace, digest)
        print(
            "Estimating source/output storage; existing managed data is credited for resume.",
            flush=True,
        )
        report["storage"] = check_storage(source, output)
        write_setup_report(workspace, report)

        manifest_repo = prepare_manifest_repo(manifest, workspace)
        manifest_url = manifest_repo.resolve().as_uri()
        source.mkdir(parents=True, exist_ok=True)
        init_result = run([
            args.repo, "init", "--manifest-url", manifest_url,
            "--manifest-branch", "boot28-pinned", "--manifest-name", "default.xml",
            "--repo-url", REPO_URL, "--repo-rev", REPO_REV,
        ], cwd=source, check=False)
        report["commands"].append({"name": "repo_init", "returncode": init_result.returncode})
        write_setup_report(workspace, report)
        if init_result.returncode:
            raise RuntimeError(f"repo init exited with status {init_result.returncode}")

        sync_result = run([args.repo, "sync", "-j", str(args.jobs), "-c"],
                          cwd=source, check=False)
        report["commands"].append({"name": "repo_sync", "returncode": sync_result.returncode})
        write_setup_report(workspace, report)
        if sync_result.returncode:
            raise RuntimeError(f"repo sync exited with status {sync_result.returncode}")

        resolved = run([args.repo, "manifest", "-r"], cwd=source,
                       capture_output=True, check=False)
        report["commands"].append({
            "name": "repo_manifest_resolved",
            "returncode": resolved.returncode,
            "stderr": (resolved.stderr or "").strip(),
        })
        if resolved.returncode:
            write_setup_report(workspace, report)
            raise RuntimeError(
                f"repo manifest -r exited with status {resolved.returncode}: "
                f"{(resolved.stderr or '').strip()}"
            )
        manifest_origin = get_manifest_origin(source)
        report["manifest_origin"] = manifest_origin
        comparison = verify_resolved_manifest(
            manifest.read_bytes(), resolved.stdout, manifest_origin
        )
        report["resolved_manifest"] = comparison
        write_setup_report(workspace, report)

        patch_dir = project / "patches/aosp17"
        for name, subproject in PATCH_SETS[args.profile]:
            patch_file = patch_dir / name
            patch_record: dict[str, object] = {
                "patch": name,
                "sha256": hashlib.sha256(patch_file.read_bytes()).hexdigest(),
                "status": "in_progress",
                "project_results": [],
            }
            report["patches"].append(patch_record)

            def record_project_result(result: dict[str, object],
                                      record: dict[str, object] = patch_record) -> None:
                record["project_results"].append(result)  # type: ignore[union-attr]
                write_setup_report(workspace, report)

            patch_result = apply_patch(source, patch_file, subproject,
                                       progress=record_project_result)
            patch_record["status"] = patch_result["status"]
            write_setup_report(workspace, report)
        configure_out(source, output)

        report["status"] = "succeeded"
        report["completed_utc"] = utc_now()
        write_setup_report(workspace, report)
        print(f"\nPinned Android projects: {count}")
        print(f"Manifest SHA-256: {digest}")
        print(f"Repo tool revision: {REPO_REV}")
        print(f"Patch profile: {args.profile}")
        print(f"Android source: {source}")
        print(f"Build output: {output} (source/out symlink)")
        print(build_instructions(source, args.jobs))
        return 0
    except (OSError, RuntimeError, subprocess.SubprocessError) as error:
        report["status"] = "failed"
        report["error"] = str(error)
        report["failed_utc"] = utc_now()
        if workspace_ready:
            try:
                write_setup_report(workspace, report)
            except OSError as report_error:
                print(f"Could not write setup report: {report_error}", file=sys.stderr)
        raise
    except KeyboardInterrupt as error:
        report["status"] = "interrupted"
        report["error"] = "Interrupted by operator; rerun with --resume after reviewing the report."
        report["failed_utc"] = utc_now()
        if workspace_ready:
            try:
                write_setup_report(workspace, report)
            except OSError as report_error:
                print(f"Could not write setup report: {report_error}", file=sys.stderr)
        raise RuntimeError(report["error"]) from error


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, RuntimeError, subprocess.SubprocessError) as error:
        print(f"BOOT28 clean-room setup failed: {error}", file=sys.stderr)
        raise SystemExit(1)
