#!/usr/bin/env python3
"""Export only the open AOSP-built BOOT28 runtime files used for integration.

This convenience bundle deliberately excludes Ruby partitions, disk images,
ADB authorization keys, development signing keys, AVB images and firmware.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import stat


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
BUILD_REPORT = REPOSITORY_ROOT / "docs/BOOT28/build-reports/ps4-targeted-components-2026-12-04.json"
ARTIFACTS = {
    "system/bin/init": "target/product/ps4/system/bin/init",
    "ramdisk/init": "target/product/ps4/ramdisk/init",
    "system/bin/apexd": "target/product/ps4/system/bin/apexd",
    "system/bin/bootstrap/linker64": "target/product/ps4/system/bin/bootstrap/linker64",
    "system/apex/com.android.runtime.apex": "target/product/ps4/system/apex/com.android.runtime.apex",
    "system/apex/com.android.adbd.capex": "target/product/ps4/system/apex/com.android.adbd.capex",
    "system/lib64/bootstrap/libc.so": "target/product/ps4/system/lib64/bootstrap/libc.so",
    "system/lib64/bootstrap/libdl.so": "target/product/ps4/system/lib64/bootstrap/libdl.so",
    "system/lib64/bootstrap/libdl_android.so": "target/product/ps4/system/lib64/bootstrap/libdl_android.so",
    "system/lib64/bootstrap/libm.so": "target/product/ps4/system/lib64/bootstrap/libm.so",
    "system/vendor/bin/hw/android.hardware.composer.hwc3-service.drm":
        "target/product/ps4/system/vendor/bin/hw/android.hardware.composer.hwc3-service.drm",
    "system/vendor/lib64/drm_hwcomposer_atom_reporter.so":
        "target/product/ps4/system/vendor/lib64/drm_hwcomposer_atom_reporter.so",
    "system/vendor/lib64/libminigbm_gralloc.so":
        "target/product/ps4/system/vendor/lib64/libminigbm_gralloc.so",
    "system/vendor/lib64/libminigbm_gralloc4_utils.so":
        "target/product/ps4/system/vendor/lib64/libminigbm_gralloc4_utils.so",
    "system/vendor/lib64/hw/mapper.minigbm.so":
        "target/product/ps4/system/vendor/lib64/hw/mapper.minigbm.so",
    "system/vendor/bin/hw/android.hardware.graphics.allocator-service.minigbm":
        "target/product/ps4/system/vendor/bin/hw/android.hardware.graphics.allocator-service.minigbm",
    "system/bin/logpersist.start": "target/product/ps4/system/bin/logpersist.start",
    "system/bin/logcatd": "target/product/ps4/system/bin/logcatd",
    "system/etc/init/logcatd.rc": "target/product/ps4/system/etc/init/logcatd.rc",
}
SYMLINKS = {
    "system/bin/logpersist.cat": ("target/product/ps4/system/bin/logpersist.cat", "logpersist.start"),
    "system/bin/logpersist.stop": ("target/product/ps4/system/bin/logpersist.stop", "logpersist.start"),
}

EXPECTED_SHA256 = {
    "system/bin/init": "5b05647e75972a8ba893da431cff6c78d0a980a1216d1bc2891171352e8f8b8b",
    "ramdisk/init": "a3ec329ab98ac9b15e64bf27f840514c6e28947cac9418ec20c4d47bd1f9cb46",
    "system/bin/apexd": "6912deb3c5916498d834026ae407161904f8a11b2f4eb769cabcb6beac132035",
    "system/apex/com.android.runtime.apex": "af5711cf2346eccebde1d3956f5dc45ea1ed7c23010a205bbb4515388e6ebb6a",
    "system/apex/com.android.adbd.capex": "890fee92fcc846e0eb8f0f7dde3db2bbfc0f1fd89ead15d45c589d62b70e3c24",
    "system/vendor/bin/hw/android.hardware.composer.hwc3-service.drm":
        "a4bf2a058b2a5a45fb5a17687a41099a747d8e4d605d580c046218beeb33e853",
    "system/vendor/bin/hw/android.hardware.graphics.allocator-service.minigbm":
        "7bd2eec0818f6c440532ad0589ed9f33f825e43371c7869ef7adb2bfdd303958",
    "system/vendor/lib64/hw/mapper.minigbm.so":
        "a5f588b7ff4ad5bdeb1a7944f9e8c2430c0eef8bd1807ab14d3de6a90e552f97",
    "system/bin/logpersist.start": "a1d5005da60a997b5875b656fcab28449e3c47fa5c3f1a18fba1d52e63776d0a",
}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--aosp-out", type=Path, required=True,
                        help="AOSP OUT_DIR, for example /home/user/GB01/aosp-out")
    parser.add_argument("--output", type=Path,
                        default=REPOSITORY_ROOT / "artifacts/boot28-cp2a-userdebug-2026-12-04")
    args = parser.parse_args()

    out = args.aosp_out.expanduser().resolve(strict=True)
    if not out.is_dir():
        raise SystemExit(f"AOSP OUT_DIR is not a directory: {out}")
    output = args.output.expanduser().resolve()
    if not output.is_relative_to(REPOSITORY_ROOT):
        raise SystemExit("Artifact output must remain inside this cleanroom repository")
    if output.exists():
        raise SystemExit(f"Refusing to overwrite artifact bundle: {output}")
    if not BUILD_REPORT.is_file():
        raise SystemExit(f"Missing targeted build report: {BUILD_REPORT}")

    output.mkdir(parents=True)
    records = []
    for relative, source_relative in ARTIFACTS.items():
        source = out / source_relative
        if not source.is_file() or source.is_symlink():
            raise SystemExit(f"Missing expected regular AOSP build artifact: {source}")
        destination = output / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)
        digest = sha256(destination)
        expected = EXPECTED_SHA256.get(relative)
        if expected and digest != expected:
            raise SystemExit(
                f"Artifact hash differs from the successful PS4 build report for {relative}: "
                f"expected {expected}, got {digest}")
        records.append({
            "path": relative,
            "source_out_path": source_relative,
            "sha256": digest,
            "size_bytes": destination.stat().st_size,
            "mode": oct(stat.S_IMODE(destination.stat().st_mode)),
        })

    symlink_records = []
    for relative, (source_relative, required_target) in SYMLINKS.items():
        source = out / source_relative
        if not source.is_symlink() or source.readlink().as_posix() != required_target:
            raise SystemExit(f"Unexpected AOSP generated symlink: {source}")
        destination = output / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.symlink_to(required_target)
        symlink_records.append({"path": relative, "target": required_target})

    report = json.loads(BUILD_REPORT.read_text())
    evidence_dir = output / "build-evidence"
    evidence_dir.mkdir(parents=True, exist_ok=True)
    report_copy = evidence_dir / "ps4-targeted-components-2026-12-04.json"
    shutil.copy2(BUILD_REPORT, report_copy)
    ninja_source = out / ".ninja_log"
    if not ninja_source.is_file():
        raise SystemExit(f"Missing Ninja action journal: {ninja_source}")
    ninja_text = ninja_source.read_text(errors="strict")
    if not ninja_text.startswith("# ninja log v"):
        raise SystemExit("Unrecognized Ninja action journal format")
    if re.search(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----|/home/[^/]+/\.android/adbkey", ninja_text):
        raise SystemExit("Refusing to export a journal containing key material")
    ninja_copy = evidence_dir / "ninja-action-journal.txt"
    shutil.copy2(ninja_source, ninja_copy)
    ninja_records = max(0, len(ninja_text.splitlines()) - 1)
    manifest = {
        "format": "BOOT28-AOSP-compiled-artifact-bundle",
        "android_release": report["product"]["android_release"],
        "api_level": report["product"]["api_level"],
        "build_id": "CP2A.260605.016",
        "target_product": report["product"]["lunch_target"],
        "target_arch": report["product"]["target_arch"],
        "target_arch_variant": report["product"]["target_arch_variant"],
        "target_cpu_variant": report["product"]["target_cpu_variant"],
        "validation_level": "compiled; runtime activation and device behavior remain separate acceptance steps",
        "build_report": "docs/BOOT28/build-reports/ps4-targeted-components-2026-12-04.json",
        "build_report_sha256": sha256(BUILD_REPORT),
        "build_evidence": {
            "targeted_build_report": {
                "path": "build-evidence/ps4-targeted-components-2026-12-04.json",
                "sha256": sha256(report_copy),
            },
            "ninja_action_journal": {
                "path": "build-evidence/ninja-action-journal.txt",
                "sha256": sha256(ninja_copy),
                "ninja_log_format": ninja_text.splitlines()[0],
                "records_present_at_capture": ninja_records,
                "note": "Ninja action-output journal snapshot, not full compiler stdout/stderr; the build report records the exact target command and reported action count.",
            },
        },
        "compiled_artifacts": records,
        "compiled_symlinks": symlink_records,
        "excluded_private_or_device_material": [
            "ADB authorization key",
            "AVB private key",
            "APEX private signing keys",
            "Googlebook Ruby system/product/vendor images",
            "PS4 firmware and userdata",
            "assembled raw or logical partition images",
        ],
        "private_keys_included": False,
        "adb_authorization_key_included": False,
        "generated_disk_images_included": False,
        "physical_storage_written": False,
    }
    (output / "artifact-manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    (output / "README.md").write_text(
        "# BOOT28 Android 17 compiled runtime artifacts\n\n"
        "This bundle contains selected open AOSP outputs from the successful "
        "PS4 product build. Some files are staged in partition candidates; "
        "others remain compiled-only pending compatibility validation. Hashes and original OUT_DIR paths are "
        "recorded in `artifact-manifest.json`; selected hashes are checked "
        "against the successful target build report during export. The bundle "
        "also includes the build report and the captured Ninja action journal. "
        "These are compiled artifacts, not proof of Android runtime or PS4 "
        "hardware operation.\n\n"
        "The bundle excludes disk and partition images, Googlebook Ruby assets, "
        "firmware, userdata, ADB authorization material, and private AVB/APEX "
        "signing keys. Do not add those inputs to this directory.\n"
    )
    print(f"Exported {len(records)} AOSP binaries and {len(symlink_records)} symlinks to {output}")
    print("Private keys, ADB authorization keys, Ruby partitions and disk images were excluded.")


if __name__ == "__main__":
    main()
