#!/usr/bin/env python3
"""Pin and stage the PS4 Mesa vendor libraries as AOSP prebuilt modules.

Mesa 26.3.1 with the two PS4 patches is compiled for Android API 37 by
googlebook/boot25/build-graphics.py (scripts/build-boot28-mesa-api37.sh). Its
outputs are binaries, so they never enter this repository. This script records
their SHA-256 values in mesa/26.3.1/aosp/prebuilts.json (--pin), and copies the
pinned files with the committed Android.bp into the AOSP tree at
vendor/boot28/mesa (--stage). --check verifies a staged tree against the pins
and is what the G01 preflight runs.

The modules install into the vendor partition so the ENG build evidence records
them like every other vendor component; nothing is copied straight into an image.
"""

import argparse
import hashlib
import json
import shutil
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SPEC_DIR = REPO / "mesa/26.3.1/aosp"
PINS = SPEC_DIR / "prebuilts.json"
BLUEPRINT = SPEC_DIR / "Android.bp"
STAGED_RELATIVE = Path("vendor/boot28/mesa")
FORMAT = "BOOT28-mesa-prebuilts-v1"

# Vendor-relative install path -> AOSP module name. libEGL/libGLES load from lib64/egl, minigbm
# dlopens libgbm_mesa.so, which loads its backend from lib64/gbm, and the Vulkan loader reads
# ro.hardware.vulkan=radeon as lib64/hw/vulkan.radeon.so.
MODULES = {
    "lib64/egl/libEGL_mesa.so": "boot28_libEGL_mesa",
    "lib64/egl/libGLESv1_CM_mesa.so": "boot28_libGLESv1_CM_mesa",
    "lib64/egl/libGLESv2_mesa.so": "boot28_libGLESv2_mesa",
    "lib64/libgallium_dri.so": "boot28_libgallium_dri",
    "lib64/libgbm_mesa.so": "boot28_libgbm_mesa",
    "lib64/gbm/dri_gbm.so": "boot28_dri_gbm",
    "lib64/hw/vulkan.radeon.so": "boot28_vulkan_radeon",
}


def sha256(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def fail(message):
    raise SystemExit("FAIL: " + message)


def load_pins():
    pins = json.loads(PINS.read_text())
    if pins.get("format") != FORMAT:
        fail("Unexpected pin format")
    if set(pins.get("files", {})) != set(MODULES):
        fail("Pinned file set differs from the module list")
    return pins


def candidate_file(candidate, relative):
    path = (candidate / relative).resolve()
    if not path.is_relative_to(candidate.resolve()) or not path.is_file() or path.is_symlink():
        fail("Missing candidate file: " + relative)
    return path


def pin(args):
    candidate = args.candidate
    manifest = json.loads((candidate / "manifest.json").read_text())
    files = {}
    for relative in MODULES:
        path = candidate_file(candidate, relative)
        recorded = manifest.get("files", {}).get(relative, {}).get("sha256")
        digest = sha256(path)
        if recorded != digest:
            fail("Candidate manifest does not match file: " + relative)
        files[relative] = {"sha256": digest, "size": path.stat().st_size}
    pins = {
        "format": FORMAT,
        "builder": "googlebook/boot25/build-graphics.py --backend native --api-level 37",
        "vendor_build_prop_sha256": args.vendor_build_prop_sha256,
        "files": files,
    }
    PINS.write_text(json.dumps(pins, indent=2, sort_keys=True) + "\n")
    print("PINNED:", len(files), "files")


def stage(args):
    pins = load_pins()
    destination = args.aosp / STAGED_RELATIVE
    if destination.exists():
        shutil.rmtree(destination)
    destination.mkdir(parents=True)
    shutil.copyfile(BLUEPRINT, destination / "Android.bp")
    for relative, record in pins["files"].items():
        source = candidate_file(args.candidate, relative)
        if sha256(source) != record["sha256"]:
            fail("Candidate file differs from pin: " + relative)
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
    check(args)


def check(args):
    pins = load_pins()
    root = args.aosp / STAGED_RELATIVE
    expected = {"Android.bp"} | set(pins["files"])
    present = {
        path.relative_to(root).as_posix()
        for path in root.rglob("*")
        if path.is_file() or path.is_symlink()
    }
    if present != expected:
        fail("Staged Mesa tree differs: " + str(sorted(present ^ expected)))
    for path in root.rglob("*"):
        if path.is_symlink():
            fail("Unexpected symlink: " + str(path))
    if sha256(root / "Android.bp") != sha256(BLUEPRINT):
        fail("Staged Android.bp differs from the repository")
    for relative, record in pins["files"].items():
        if sha256(root / relative) != record["sha256"]:
            fail("Staged file differs from pin: " + relative)
    print("PASS: Staged Mesa prebuilts:", len(pins["files"]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    p = sub.add_parser("pin")
    p.add_argument("--candidate", type=Path, required=True)
    p.add_argument("--vendor-build-prop-sha256", required=True)
    s = sub.add_parser("stage")
    s.add_argument("--candidate", type=Path, required=True)
    s.add_argument("--aosp", type=Path, required=True)
    c = sub.add_parser("check")
    c.add_argument("--aosp", type=Path, required=True)
    args = parser.parse_args()
    {"pin": pin, "stage": stage, "check": check}[args.action](args)


if __name__ == "__main__":
    sys.exit(main())
