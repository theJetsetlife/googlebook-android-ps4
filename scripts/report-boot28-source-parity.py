#!/usr/bin/env python3
"""Compare the resolved Android 17 checkout with the committed source lock.

This report generator is read-only. It checks manifest metadata, parses an
existing ``repo status`` capture, and reverse-applies the full core-patch stack
to scratch copies of touched files. Stack order preserves overlapping patch
refinements. The active Android source tree is never modified.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import tempfile
import sys
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


EXPECTED_PROJECTS = 1087
EXPECTED_PIN_SHA256 = "9c198bb3d1f42bad6ec813cd5660c75eafcfcbf6a4255fafceedfdd7d0afbadb"
CORE_PATCHES = {
    "0001-ps4-legacy-kms-hwc3.patch": "external/drm_hwcomposer",
    "0002-x86_64-jaguar-variant.patch": "build/soong",
    "0003-cuttlefish-jaguar-build-context.patch": "device/google/cuttlefish",
    "0004-runtime-apex-protobuf.patch": "external/protobuf",
    "0005-minigbm-amdgpu-linear-backend.patch": "external/minigbm",
    "0008-lzma-keep-vaes-out-of-aes-dispatch.patch": "external/lzma",
    "0009-abseil-hash-legacy-aesni.patch": "external/abseil-cpp",
    "0010-zlib-legacy-pclmul-dispatch.patch": "external/zlib",
    # This patch spans external/abseil-cpp and external/protobuf. Its paths
    # are AOSP-root-relative, so its check is run from the manifest root.
    "0011-ruby-absl-protobuf-abi.patch": ".",
    "0012-siso-external-outdir-config-path.patch": "build/soong",
    "0013-ci-test-package-external-outdir.patch": "build/soong",
    "0014-jaguar-enable-aes-pclmul-baseline.patch": "build/soong",
    "0015-abseil-use-aesni-with-legacy-opcodes.patch": "external/abseil-cpp",
    "0016-angle-abseil-legacy-aesni.patch": "external/angle",
    "0017-hwui-ruby-system-abi.patch": ".",
    "0018-ps4-eng-first-stage-debug-resources.patch": "system/core",
    "0019-soong-aconfig-sdk-validation.patch": "build/soong",
    "0020-minigbm-mesa-gbm-backend.patch": "external/minigbm",
    "0021-vold-ps4-storage-guard.patch": "system/vold",
    "0022-dex2oat-board-instruction-set-features.patch": "build/make",
    "0023-boringssl-sk-sort-and-dedup.patch": "external/boringssl",
}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def run(args: list[str], *, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(args, cwd=cwd, text=True, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, check=False)


def manifest_remote_url(root: Path) -> str:
    result = run(["git", "-C", str(root / ".repo/manifests"),
                  "remote", "get-url", "origin"])
    if result.returncode != 0:
        raise RuntimeError("Cannot read .repo/manifests origin URL: " + result.stderr.strip())
    return result.stdout.strip()


def normalize_base(fetch: str, manifest_url: str) -> str:
    fetch = fetch.strip()
    if not fetch:
        return ""
    parsed = urllib.parse.urlparse(fetch)
    if parsed.scheme:
        resolved = fetch
    else:
        base = manifest_url
        if not base.endswith("/"):
            base = base.rsplit("/", 1)[0] + "/"
        resolved = urllib.parse.urljoin(base, fetch)
    parsed = urllib.parse.urlparse(resolved)
    path = parsed.path.rstrip("/")
    if path.endswith(".git"):
        path = path[:-4]
    return urllib.parse.urlunparse((parsed.scheme.lower(), parsed.netloc.lower(),
                                    path, "", "", ""))


def normalize_project_url(base: str, name: str) -> str:
    if not base:
        return ""
    url = urllib.parse.urljoin(base.rstrip("/") + "/", name)
    parsed = urllib.parse.urlparse(url)
    path = parsed.path.rstrip("/")
    if path.endswith(".git"):
        path = path[:-4]
    return urllib.parse.urlunparse((parsed.scheme.lower(), parsed.netloc.lower(),
                                    path, "", "", ""))


def read_manifest(path: Path, manifest_url: str) -> tuple[dict[str, dict[str, str]], dict[str, str]]:
    document = ET.parse(path).getroot()
    remotes = {item.attrib["name"]: item.attrib for item in document.findall("remote")}
    default_element = document.find("default")
    default = default_element.attrib if default_element is not None else {}
    entries: dict[str, dict[str, str]] = {}
    for project in document.findall("project"):
        name = project.attrib["name"]
        project_path = project.attrib.get("path", name)
        remote_name = project.attrib.get("remote", default.get("remote", ""))
        remote = remotes.get(remote_name, {})
        fetch = remote.get("fetch", "")
        base = normalize_base(fetch, manifest_url)
        revision = project.attrib.get("revision", default.get("revision", ""))
        if project_path in entries:
            raise RuntimeError(f"Duplicate project path in {path}: {project_path}")
        entries[project_path] = {
            "path": project_path,
            "name": name,
            "remote": remote_name,
            "fetch": fetch,
            "normalized_url": normalize_project_url(base, name),
            "revision": revision,
        }
    return entries, {"default_remote": default.get("remote", ""),
                     "default_revision": default.get("revision", "")}


def parse_repo_status(path: Path | None) -> list[dict[str, str]]:
    if path is None:
        return []
    lines = path.read_text(errors="replace").splitlines()
    current_project = ""
    changes: list[dict[str, str]] = []
    header = re.compile(r"^project\s+(.+?)\s+\(.*\)$")
    for line in lines:
        match = header.match(line)
        if match:
            current_project = match.group(1).strip().rstrip("/")
            continue
        if "\t" not in line:
            continue
        code, file_path = line.split("\t", 1)
        code = code[-2:]
        if code == "--":
            state = "untracked"
        elif code[1:] == "m" or "m" in code.lower():
            state = "modified"
        elif "a" in code.lower():
            state = "added"
        elif "d" in code.lower():
            state = "deleted"
        else:
            state = "other"
        changes.append({"project": current_project, "path": file_path,
                        "repo_status_code": code, "state": state})
    return changes


def check_patches(aosp_root: Path, patch_dir: Path) -> list[dict[str, Any]]:
    """Reverse the whole pinned patch stack in scratch to preserve overlap order.

    Some later patches refine the same hunk as an earlier patch. Checking each
    patch independently against the final tree incorrectly calls those earlier
    patches missing. This applies the complete stack in reverse order to copies
    of only the touched files, leaving the AOSP checkout untouched.
    """
    rows: dict[str, dict[str, Any]] = {}
    existing = []
    patch_paths: dict[str, set[str]] = {}
    for patch_name, project in CORE_PATCHES.items():
        patch = patch_dir / patch_name
        row = {"patch": patch_name, "project": project,
               "present": patch.is_file(), "reverse_apply_check": "not_run"}
        if patch.is_file():
            row["sha256"] = sha256(patch)
            existing.append((patch_name, project, patch))
            paths = set()
            for line in patch.read_text(errors="replace").splitlines():
                if line.startswith("--- a/") or line.startswith("+++ b/"):
                    path = line[6:].split("\t", 1)[0]
                    if path and path != "/dev/null":
                        candidate = Path(path)
                        if candidate.is_absolute() or ".." in candidate.parts:
                            raise RuntimeError(f"Unsafe path in core patch {patch_name}: {path}")
                        paths.add(path)
            patch_paths[patch_name] = paths
        rows[patch_name] = row

    with tempfile.TemporaryDirectory(prefix="boot28-core-patch-parity-") as temp_name:
        scratch = Path(temp_name)
        for patch_name, project, _ in existing:
            project_prefix = Path() if project == "." else Path(project)
            for relative in patch_paths[patch_name]:
                scratch_path = scratch / project_prefix / relative
                source_path = aosp_root / project_prefix / relative
                if source_path.is_file() and not scratch_path.exists():
                    scratch_path.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(source_path, scratch_path)

        for patch_name, project, patch in reversed(existing):
            command = ["git", "apply", "--reverse", "--check"]
            if project != ".":
                command.append(f"--directory={project}")
            checked = run(command + [str(patch)], cwd=scratch)
            if checked.returncode != 0:
                rows[patch_name]["reverse_apply_check"] = "fail"
                rows[patch_name]["diagnostic"] = checked.stderr.strip() or checked.stdout.strip()
                continue
            apply_command = ["git", "apply"]
            if project != ".":
                apply_command.append(f"--directory={project}")
            applied = run(apply_command + ["--reverse", str(patch)], cwd=scratch)
            if applied.returncode != 0:
                rows[patch_name]["reverse_apply_check"] = "fail"
                rows[patch_name]["diagnostic"] = applied.stderr.strip() or applied.stdout.strip()
                continue
            rows[patch_name]["reverse_apply_check"] = "pass"
            rows[patch_name]["diagnostic"] = ""

    return [rows[patch_name] for patch_name in CORE_PATCHES]


def patch_file_coverage(patch_dir: Path) -> set[str]:
    covered: set[str] = set()
    for patch_name, project in CORE_PATCHES.items():
        patch = patch_dir / patch_name
        if not patch.is_file():
            continue
        for line in patch.read_text(errors="replace").splitlines():
            if not line.startswith("diff --git a/"):
                continue
            match = re.match(r"diff --git a/(.+?) b/", line)
            if match:
                relpath = match.group(1)
                covered.add(relpath if project == "." else f"{project}/{relpath}")
    return covered


def verify_protobuf_patch_backup(aosp_root: Path, patch_dir: Path) -> dict[str, Any]:
    """Check whether Android.bp.orig is exactly patch 0004's intermediate state."""
    project = aosp_root / "external/protobuf"
    backup = project / "Android.bp.orig"
    if not backup.is_file():
        return {"present": False, "verified": False}
    base = run(["git", "-C", str(project), "show", "HEAD:Android.bp"])
    if base.returncode != 0:
        return {"present": True, "verified": False,
                "diagnostic": "Could not read pinned protobuf Android.bp"}
    try:
        with tempfile.TemporaryDirectory(prefix="boot28-protobuf-parity-") as temp_name:
            temp = Path(temp_name)
            (temp / "Android.bp").write_text(base.stdout)
            applied = run(["patch", "-p1", "--silent", "-i",
                           str(patch_dir / "0004-runtime-apex-protobuf.patch")], cwd=temp)
            equal = applied.returncode == 0 and (temp / "Android.bp").read_bytes() == backup.read_bytes()
    except OSError as error:
        return {"present": True, "verified": False, "diagnostic": str(error)}
    return {
        "present": True,
        "verified": equal,
        "sha256": sha256(backup),
        "description": "Untracked intermediate copy matching pinned external/protobuf/Android.bp after core patch 0004; not consumed by the Android build.",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--aosp-root", type=Path, required=True)
    parser.add_argument("--pinned-manifest", type=Path)
    parser.add_argument("--resolved-manifest", type=Path, required=True,
                        help="Existing output from repo manifest -r; no sync is performed")
    parser.add_argument("--repo-status", type=Path,
                        help="Existing repo status output captured from this checkout")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--allow-pin-change", action="store_true",
                        help="Permit a different pinned manifest digest/count for an intentional lock update")
    args = parser.parse_args()

    script_root = Path(__file__).resolve().parents[1]
    pinned = args.pinned_manifest or script_root / "docs/BOOT28/aosp/manifests/android17-full-pinned.xml"
    patch_dir = script_root / "patches/aosp17"
    root = args.aosp_root.resolve()
    pinned = pinned.resolve()
    resolved = args.resolved_manifest.resolve()
    manifest_url = manifest_remote_url(root)

    pinned_sha = sha256(pinned)
    if not args.allow_pin_change and pinned_sha != EXPECTED_PIN_SHA256:
        raise RuntimeError(f"Pinned manifest digest changed: expected {EXPECTED_PIN_SHA256}, got {pinned_sha}")

    locked, locked_defaults = read_manifest(pinned, manifest_url)
    active, active_defaults = read_manifest(resolved, manifest_url)
    locked_paths, active_paths = set(locked), set(active)
    entries: list[dict[str, Any]] = []
    for project_path in sorted(locked_paths | active_paths):
        pin = locked.get(project_path)
        current = active.get(project_path)
        if pin is None:
            state = "added_in_active"
        elif current is None:
            state = "missing_from_active"
        else:
            mismatches = []
            if pin["name"] != current["name"]:
                mismatches.append("name")
            if pin["normalized_url"] != current["normalized_url"]:
                mismatches.append("repository_url")
            if pin["revision"].lower() != current["revision"].lower():
                mismatches.append("revision")
            state = "match" if not mismatches else "mismatch"
        entries.append({
            "path": project_path,
            "state": state,
            "mismatches": [] if pin is None or current is None else mismatches,
            "pinned": pin,
            "active": current,
        })

    changes = parse_repo_status(args.repo_status)
    patches = check_patches(root, patch_dir)
    covered_files = patch_file_coverage(patch_dir)
    for change in changes:
        fullpath = f"{change['project']}/{change['path']}"
        change["covered_by_core_patch"] = fullpath in covered_files
        change["sha256"] = sha256(root / fullpath) if (root / fullpath).is_file() else None
    protobuf_backup = verify_protobuf_patch_backup(root, patch_dir)
    for change in changes:
        if change["project"] == "external/protobuf" and change["path"] == "Android.bp.orig":
            change["assessment"] = ("verified_intermediate_patch_backup" if protobuf_backup.get("verified")
                                    else "unverified_untracked_artifact")
    counts = {
        "pinned_projects": len(locked),
        "active_projects": len(active),
        "matching_projects": sum(row["state"] == "match" for row in entries),
        "added_in_active": sum(row["state"] == "added_in_active" for row in entries),
        "missing_from_active": sum(row["state"] == "missing_from_active" for row in entries),
        "project_mismatches": sum(row["state"] == "mismatch" for row in entries),
        "local_changes": len(changes),
        "local_modified": sum(row["state"] == "modified" for row in changes),
        "local_untracked": sum(row["state"] == "untracked" for row in changes),
        "core_patches": len(patches),
        "core_patches_verified": sum(row["reverse_apply_check"] == "pass" for row in patches),
    }
    expected_count = EXPECTED_PROJECTS if not args.allow_pin_change else len(locked)
    unexplained = []
    if len(locked) != expected_count:
        unexplained.append("pinned_project_count_changed")
    approved_host_exclusions = {
        "prebuilts/clang/host/darwin-x86",
        "prebuilts/go/darwin-x86",
        "prebuilts/rust-toolchain/darwin",
    }

    pinned_groups = {
        node.get("path", node.get("name")):
            set(node.get("groups", "").split(","))
        for node in ET.parse(pinned).getroot().findall("project")
    }

    approved_missing = {
        name for name in locked_paths - active_paths
        if sys.platform.startswith("linux")
        and name in approved_host_exclusions
        and {"notdefault", "platform-darwin"} <= pinned_groups.get(name, set())
    }

    unexpected_missing = (locked_paths - active_paths) - approved_missing

    counts["approved_host_exclusions"] = len(approved_missing)
    counts["unexpected_missing_projects"] = len(unexpected_missing)

    if counts["added_in_active"] or unexpected_missing or counts["project_mismatches"]:
        unexplained.append("source_revision_or_project_parity_mismatch")
    if counts["core_patches_verified"] != len(CORE_PATCHES):
        unexplained.append("one_or_more_core_patches_not_verified")
    for change in changes:
        if not change["covered_by_core_patch"] and change.get("assessment") != "verified_intermediate_patch_backup":
            unexplained.append(f"unaccounted_local_change:{change['project']}/{change['path']}")

    from boot28_eng_source_replay import verify_live_stack

    replay = verify_live_stack(
        root, active, patch_dir, CORE_PATCHES,
        covered_files, protobuf_backup,
    )

    counts["verified_live_projects"] = replay["projects"]
    counts["verified_replayed_files"] = replay["files"]

    report = {
        "schema_version": 1,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "method": "compare repo manifest -r export with pinned lock by project path, name, normalized upstream URL, and resolved commit; reverse-check core patches without modifying the checkout",
        "source": {
            "active_manifest_sha256": sha256(resolved),
            "pinned_manifest_sha256": pinned_sha,
            "expected_pinned_manifest_sha256": EXPECTED_PIN_SHA256,
            "active_raw_remote_metadata": active_defaults,
            "pinned_raw_remote_metadata": locked_defaults,
            "manifest_remote_url_used_for_relative_fetch_resolution": manifest_url,
            "remote_url_normalization_note": "The active export uses fetch='..' resolved against the manifest origin; the pinned lock stores the resulting absolute fetch URL. Raw XML hashes can differ while project URLs and source commits match.",
            "resolved_manifest_input": resolved.name,
            "repo_status_input": args.repo_status.name if args.repo_status else None,
        },
        "counts": counts,
        "unexplained_differences": unexplained,
        "projects": entries,
        "local_changes": changes,
        "untracked_intermediate_artifact": protobuf_backup,
        "core_patches": patches,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print(json.dumps({"output": str(args.output), "counts": counts,
                      "unexplained_differences": unexplained}, indent=2))
    return 0 if not unexplained else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, RuntimeError, ET.ParseError) as error:
        print(f"error: {error}", file=sys.stderr)
        sys.exit(2)
