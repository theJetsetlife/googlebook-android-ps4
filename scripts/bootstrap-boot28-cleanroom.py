#!/usr/bin/env python3
"""Recreate the pinned Android 17 BOOT28 source workspace."""

from __future__ import annotations

import argparse
import hashlib
import re
import shlex
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path


REPO_URL = "https://gerrit.googlesource.com/git-repo"
REPO_REV = "v2.74.1"
ANDROID_REMOTE = "https://android.googlesource.com/"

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
    ],
}


def run(argv: list[str], *, cwd: Path | None = None, check: bool = True,
        env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    print("+ " + " ".join(str(part) for part in argv), flush=True)
    result = subprocess.run(
        [str(part) for part in argv], cwd=cwd, env=env, text=True,
        stdout=None, stderr=None, check=False,
    )
    if check and result.returncode:
        raise RuntimeError(f"command exited {result.returncode}: {argv[0]}")
    return result


def free_gib(path: Path) -> float:
    return shutil.disk_usage(path).free / (1024 ** 3)


def check_space(path: Path, minimum_gib: int, label: str) -> None:
    available = free_gib(path)
    if available < minimum_gib:
        raise RuntimeError(
            f"{label} has {available:.1f} GiB free; at least {minimum_gib} GiB is required"
        )


def verify_manifest(path: Path) -> tuple[int, str]:
    root = ET.parse(path).getroot()
    projects = root.findall("project")
    if not projects:
        raise RuntimeError(f"manifest contains no projects: {path}")
    for project in projects:
        revision = project.get("revision", "")
        if not re.fullmatch(r"[0-9a-f]{40}", revision):
            name = project.get("name", "<unnamed>")
            raise RuntimeError(f"project {name} is not pinned to a 40-character commit")
    remotes = root.findall("remote")
    if not remotes or any(remote.get("fetch") != ANDROID_REMOTE for remote in remotes):
        raise RuntimeError("all manifest remotes must fetch from android.googlesource.com")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    return len(projects), digest


def prepare_manifest_repo(manifest: Path, workspace: Path) -> Path:
    manifest_repo = workspace / ".boot28-pinned-manifest"
    git_dir = manifest_repo / ".git"
    if not manifest_repo.exists():
        manifest_repo.mkdir()
    elif not git_dir.is_dir():
        raise RuntimeError(f"refusing to use non-managed manifest directory: {manifest_repo}")

    if not git_dir.exists():
        run(["git", "-c", "init.defaultBranch=main", "init"], cwd=manifest_repo)
    run(["git", "config", "user.name", "BOOT28 clean-room setup"], cwd=manifest_repo)
    run(["git", "config", "user.email", "boot28-cleanroom@localhost"], cwd=manifest_repo)
    shutil.copyfile(manifest, manifest_repo / "default.xml")
    run(["git", "add", "default.xml"], cwd=manifest_repo)
    staged = run(["git", "diff", "--cached", "--quiet"], cwd=manifest_repo, check=False)
    if staged.returncode:
        run(["git", "commit", "-m", "Pin Android 17 source revisions"], cwd=manifest_repo)
    run(["git", "checkout", "-B", "boot28-pinned"], cwd=manifest_repo)
    return manifest_repo


def apply_patch(source: Path, patch_file: Path, project_path: str) -> None:
    base = source if project_path == "." else source / project_path
    if not base.is_dir():
        raise RuntimeError(f"patch target is absent: {base}")
    forward = run(["git", "apply", "--check", str(patch_file)], cwd=base, check=False)
    if forward.returncode == 0:
        run(["git", "apply", str(patch_file)], cwd=base)
        print(f"Applied {patch_file.name}", flush=True)
        return
    reverse = run(
        ["git", "apply", "--reverse", "--check", str(patch_file)],
        cwd=base, check=False,
    )
    if reverse.returncode == 0:
        print(f"Already applied {patch_file.name}", flush=True)
        return
    raise RuntimeError(
        f"{patch_file.name} does not apply cleanly to {base}; source revisions or local edits differ"
    )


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


def main() -> int:
    project = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", required=True, type=Path,
                        help="new source workspace on a volume with at least 250 GiB free")
    parser.add_argument("--out-dir", type=Path,
                        help="build output directory; defaults to WORKSPACE/aosp-out")
    parser.add_argument("--manifest", type=Path,
                        default=project / "docs/BOOT28/aosp/manifests/android17-full-pinned.xml")
    parser.add_argument("--jobs", type=int, default=6)
    parser.add_argument("--profile", choices=sorted(PATCH_SETS), default="core",
                        help="core is the current linear Minigbm baseline; mesa-gbm/all include experiments")
    parser.add_argument("--resume", action="store_true",
                        help="continue repo sync in an existing source workspace created by this script")
    parser.add_argument("--repo", default="repo", help="Repo launcher executable")
    args = parser.parse_args()

    if args.jobs < 1 or args.jobs > 6:
        parser.error("--jobs must be between 1 and 6 for the documented host profile")
    manifest = args.manifest.resolve()
    workspace = args.workspace.expanduser().resolve()
    source = workspace / "android17-full"
    output = (args.out_dir or workspace / "aosp-out").expanduser().resolve()
    if output == source or output.is_relative_to(source):
        parser.error("--out-dir must be outside the Android source directory")
    if any(part.isspace() for part in str(source)) or any(part.isspace() for part in str(output)):
        parser.error("AOSP source and output paths must not contain whitespace")
    if not manifest.is_file():
        parser.error(f"pinned manifest does not exist: {manifest}")
    if shutil.which(args.repo) is None:
        parser.error("Repo launcher not found; install repo before running this command")
    count, digest = verify_manifest(manifest)

    workspace.mkdir(parents=True, exist_ok=True)
    output.parent.mkdir(parents=True, exist_ok=True)
    check_space(workspace, 250, "source workspace volume")
    check_space(output.parent, 150, "build output volume")

    source_existed = source.exists() and any(source.iterdir())
    if source_existed and not args.resume:
        parser.error(f"{source} is not empty; pass --resume only for this script's interrupted sync")
    if args.resume and not (source / ".repo").is_dir():
        parser.error("--resume requires an initialized Repo workspace at the expected source path")

    manifest_repo = prepare_manifest_repo(manifest, workspace)
    manifest_url = manifest_repo.resolve().as_uri()
    source.mkdir(parents=True, exist_ok=True)
    run([
        args.repo, "init", "--manifest-url", manifest_url,
        "--manifest-branch", "boot28-pinned", "--manifest-name", "default.xml",
        "--repo-url", REPO_URL, "--repo-rev", REPO_REV,
    ], cwd=source)
    run([args.repo, "sync", "-j", str(args.jobs), "-c"], cwd=source)

    patch_dir = project / "patches/aosp17"
    for name, subproject in PATCH_SETS[args.profile]:
        apply_patch(source, patch_dir / name, subproject)
    configure_out(source, output)

    print(f"\nPinned Android projects: {count}")
    print(f"Manifest SHA-256: {digest}")
    print(f"Repo tool revision: {REPO_REV}")
    print(f"Patch profile: {args.profile}")
    print(f"Android source: {source}")
    print(f"Build output: {output} (source/out symlink)")
    print("\nFish build commands:")
    print(f"cd {shlex.quote(str(source))}")
    print("set -gx OUT_DIR out")
    print(f"bash -c 'source build/envsetup.sh && lunch aosp_cf_x86_64_pc-cp2a-userdebug && m -j{args.jobs} nothing'")
    print(f"bash -c 'source build/envsetup.sh && lunch aosp_cf_x86_64_pc-cp2a-userdebug && m -j{args.jobs} android.hardware.composer.hwc3-service.drm gralloc.minigbm libgbm com.android.runtime init adbd apexd android.hardware.security.keymint-service.nonsecure'")
    print("\nBash build commands:")
    print(f"cd {shlex.quote(str(source))}")
    print("export OUT_DIR=out")
    print(f"bash -c 'source build/envsetup.sh && lunch aosp_cf_x86_64_pc-cp2a-userdebug && m -j{args.jobs} nothing'")
    print(f"bash -c 'source build/envsetup.sh && lunch aosp_cf_x86_64_pc-cp2a-userdebug && m -j{args.jobs} android.hardware.composer.hwc3-service.drm gralloc.minigbm libgbm com.android.runtime init adbd apexd android.hardware.security.keymint-service.nonsecure'")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, RuntimeError, subprocess.SubprocessError) as error:
        print(f"BOOT28 clean-room setup failed: {error}", file=sys.stderr)
        raise SystemExit(1)
