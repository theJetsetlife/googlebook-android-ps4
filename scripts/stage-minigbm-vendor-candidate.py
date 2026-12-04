#!/usr/bin/env python3
"""Create a separate BOOT28 vendor overlay with the regenerated Minigbm stack."""

import argparse
import hashlib
import json
import shutil
from pathlib import Path


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def set_mode(path: Path, mode: int) -> None:
    path.chmod(mode)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-overlay", type=Path, required=True)
    parser.add_argument("--build-vendor", type=Path, required=True)
    parser.add_argument("--base-vendor-data", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--graph", type=Path,
                        help="Ninja graph the rebuilt Minigbm targets came from; omit "
                             "when the path is not retained for the record")
    args = parser.parse_args()

    if args.output.exists():
        raise SystemExit(f"Refusing to replace existing candidate: {args.output}")

    source_manifest = args.source_overlay / "BOOT28-HWC3-overlay.json"
    manifest = json.loads(source_manifest.read_text())
    old_overlay = args.source_overlay / "vendor"
    shutil.copytree(args.source_overlay, args.output, copy_function=shutil.copy2)

    artifacts = {
        "vendor/lib64/libminigbm_gralloc.so": "lib64/libminigbm_gralloc.so",
        "vendor/lib64/libminigbm_gralloc4_utils.so": "lib64/libminigbm_gralloc4_utils.so",
        "vendor/lib64/hw/mapper.minigbm.so": "lib64/hw/mapper.minigbm.so",
        "vendor/lib64/hw/gralloc.minigbm.so": "lib64/hw/gralloc.minigbm.so",
        "vendor/bin/hw/android.hardware.graphics.allocator-service.minigbm":
            "bin/hw/android.hardware.graphics.allocator-service.minigbm",
    }

    entries = manifest.setdefault("overlay", {})
    built_artifacts = {}
    for overlay_path, build_path in artifacts.items():
        source = args.build_vendor / build_path
        if not source.is_file():
            raise SystemExit(f"Missing built target artifact: {source}")
        destination = args.output / overlay_path
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, destination)

        executable = overlay_path.endswith("allocator-service.minigbm")
        mode = 0o755 if executable else 0o644
        set_mode(destination, mode)

        base = args.base_vendor_data / overlay_path.removeprefix("vendor/")
        old = old_overlay / overlay_path.removeprefix("vendor/")
        entry = {
            "source_sha256": sha256(source),
            "staged_sha256": sha256(destination),
            "mode": oct(mode),
            "replaces_base_sha256": sha256(base) if base.is_file() else None,
            "source_build": "Android 17 CP2A x86_64 Jaguar; regenerated graph with Minigbm patch 0006",
            "runtime_verified": False,
        }
        if old.is_file():
            entry["replaces_candidate_sha256"] = sha256(old)
        entries[overlay_path] = entry
        built_artifacts[overlay_path] = entry["staged_sha256"]

    manifest["minigbm_rebuilt_stack"] = {
        "graph": str(args.graph) if args.graph is not None else None,
        "targets": [
            "libminigbm_gralloc",
            "libminigbm_gralloc4_utils",
            "mapper.minigbm",
            "gralloc.minigbm",
            "android.hardware.graphics.allocator-service.minigbm",
        ],
        "compile_flags": ["-DDRV_AMDGPU", "-march=btver2", "-target x86_64-linux-android37"],
        "default_allocator_property": "debug.minigbm.amdgpu.linear_only=true",
        "mesa_gbm_candidate": "vendor/lib64/libgbm_mesa.so",
        "vintf_and_init_retained_from_base": [
            "vendor/etc/init/allocator.rc",
            "vendor/etc/vintf/manifest/allocator.xml",
            "vendor/etc/vintf/manifest/mapper.minigbm.xml",
        ],
        "artifact_sha256": built_artifacts,
        "runtime_verified": False,
        "ps4_tiled_allocation_verified": False,
    }
    manifest["graphics_overlay_status"] = (
        "HWC3 and Mesa GBM candidate with regenerated Jaguar Minigbm, Stable-C mapper, "
        "legacy gralloc module, and AIDL allocator staged; runtime and PS4 validation pending"
    )

    (args.output / "BOOT28-HWC3-overlay.json").write_text(
        json.dumps(manifest, indent=2) + "\n"
    )
    print(f"Staged {len(artifacts)} rebuilt Minigbm artifacts at {args.output}")


if __name__ == "__main__":
    main()
