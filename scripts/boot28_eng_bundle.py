"""Strict ENG artifact bundle contract."""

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
    "system/lib64/libcrypto.so": "target/product/ps4/system/lib64/libcrypto.so",
    "system/lib64/libssl.so": "target/product/ps4/system/lib64/libssl.so",
    "system/lib64/libz.so": "target/product/ps4/system/lib64/libz.so",
    "system/lib64/libhwui.so": "target/product/ps4/system/lib64/libhwui.so",
    "system/bin/vold": "target/product/ps4/system/bin/vold",
    "system/lib64/libaudioprocessing.so": "target/product/ps4/system/lib64/libaudioprocessing.so",
    "system/lib64/libaudioutils.so": "target/product/ps4/system/lib64/libaudioutils.so",
    "system/lib64/libblas.so": "target/product/ps4/system/lib64/libblas.so",
    "system/lib64/libFFTEm.so": "target/product/ps4/system/lib64/libFFTEm.so",
    "system/etc/init/timberslide.rc": "target/product/ps4/system/etc/init/timberslide.rc",
    "system/etc/init/udsattestation.rc": "target/product/ps4/system/etc/init/udsattestation.rc",
    "system/etc/init/misctrl.rc": "target/product/ps4/system/etc/init/misctrl.rc",
    "system/etc/init/bert_collector.rc": "target/product/ps4/system/etc/init/bert_collector.rc",
    "system/vendor/etc/init/suspend_notification_service.rc":
        "target/product/ps4/system/vendor/etc/init/suspend_notification_service.rc",
    "system/vendor/etc/init/suspend_diagnostics.rc":
        "target/product/ps4/system/vendor/etc/init/suspend_diagnostics.rc",
    "system/vendor/etc/init/touchpad-inhibitor-service.rc":
        "target/product/ps4/system/vendor/etc/init/touchpad-inhibitor-service.rc",
    "system/vendor/etc/init/hal_desktop_charge_control_default.rc":
        "target/product/ps4/system/vendor/etc/init/hal_desktop_charge_control_default.rc",
    "system/vendor/etc/init/storage_metrics_service.rc":
        "target/product/ps4/system/vendor/etc/init/storage_metrics_service.rc",
    "system/vendor/etc/init/android.hardware.health-service.android-desktop.rc":
        "target/product/ps4/system/vendor/etc/init/android.hardware.health-service.android-desktop.rc",
    "system/vendor/etc/init/android.hardware.camera.provider@2.7-service-legacy-wrapper.rc":
        "target/product/ps4/system/vendor/etc/init/android.hardware.camera.provider@2.7-service-legacy-wrapper.rc",
    "system/vendor/etc/init/android.hardware.camera.provider-usb-service.android-desktop.rc":
        "target/product/ps4/system/vendor/etc/init/android.hardware.camera.provider-usb-service.android-desktop.rc",
    "system/vendor/bin/hw/android.hardware.camera.provider-V1-external-service":
        "target/product/ps4/system/vendor/bin/hw/android.hardware.camera.provider-V1-external-service",
    "system/vendor/etc/init/android.hardware.camera.provider-V1-external-service.rc":
        "target/product/ps4/system/vendor/etc/init/android.hardware.camera.provider-V1-external-service.rc",
    "system/vendor/etc/vintf/manifest/android.hardware.camera.provider.external.xml":
        "target/product/ps4/system/vendor/etc/vintf/manifest/android.hardware.camera.provider.external.xml",
    "system/vendor/lib64/egl/libEGL_mesa.so":
        "target/product/ps4/system/vendor/lib64/egl/libEGL_mesa.so",
    "system/vendor/lib64/egl/libGLESv1_CM_mesa.so":
        "target/product/ps4/system/vendor/lib64/egl/libGLESv1_CM_mesa.so",
    "system/vendor/lib64/egl/libGLESv2_mesa.so":
        "target/product/ps4/system/vendor/lib64/egl/libGLESv2_mesa.so",
    "system/vendor/lib64/libgallium_dri.so":
        "target/product/ps4/system/vendor/lib64/libgallium_dri.so",
    "system/vendor/lib64/libgbm_mesa.so":
        "target/product/ps4/system/vendor/lib64/libgbm_mesa.so",
    "system/vendor/lib64/gbm/dri_gbm.so":
        "target/product/ps4/system/vendor/lib64/gbm/dri_gbm.so",
    "system/vendor/lib64/hw/vulkan.radeon.so":
        "target/product/ps4/system/vendor/lib64/hw/vulkan.radeon.so",
    "system/vendor/lib64/libcrypto.so":
        "target/product/ps4/system/vendor/lib64/libcrypto.so",
    "system/vendor/lib64/libssl.so":
        "target/product/ps4/system/vendor/lib64/libssl.so",
    "system/vendor/etc/permissions/android.hardware.camera.external.xml":
        "target/product/ps4/system/vendor/etc/permissions/android.hardware.camera.external.xml",
    "system/vendor/lib64/android.hardware.camera.device-V1-ndk.so":
        "target/product/ps4/system/vendor/lib64/android.hardware.camera.device-V1-ndk.so",
    "system/vendor/lib64/android.hardware.camera.metadata-V1-ndk.so":
        "target/product/ps4/system/vendor/lib64/android.hardware.camera.metadata-V1-ndk.so",
    "system/vendor/lib64/android.hardware.camera.provider-V1-external-impl.so":
        "target/product/ps4/system/vendor/lib64/android.hardware.camera.provider-V1-external-impl.so",
    "system/vendor/lib64/android.hardware.camera.provider-V1-ndk.so":
        "target/product/ps4/system/vendor/lib64/android.hardware.camera.provider-V1-ndk.so",
    "system/vendor/lib64/camera.device-external-impl.so":
        "target/product/ps4/system/vendor/lib64/camera.device-external-impl.so",
    "system/vendor/bin/crossystem":
        "target/product/ps4/system/vendor/bin/crossystem.ps4",
    "system/vendor/bin/hw/vendor.google.desktop.ec-executor":
        "target/product/ps4/system/vendor/bin/hw/vendor.google.desktop.ec-executor",
    "system/vendor/etc/init/ec-executor.rc":
        "target/product/ps4/system/vendor/etc/init/ec-executor.rc",
    "system/vendor/etc/vintf/manifest/vendor.google.desktop.ec-executor.xml":
        "target/product/ps4/system/vendor/etc/vintf/manifest/vendor.google.desktop.ec-executor.xml",
    "system/bin/fsck.exfat": "target/product/ps4/system/bin/fsck.exfat",
    "system/bin/mkfs.exfat": "target/product/ps4/system/bin/mkfs.exfat",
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
    "system/etc/init/hw/init.boot28-ps4.rc": "target/product/ps4/system/etc/init/hw/init.boot28-ps4.rc",
    "system/etc/bpf/bpfRingbufProg.bpf": "target/product/ps4/system/etc/bpf/bpfRingbufProg.bpf",
    "system/etc/bpf/memevents/bpfMemEventsTest.bpf":
        "target/product/ps4/system/etc/bpf/memevents/bpfMemEventsTest.bpf",
}

SYMLINKS = {
    "system/bin/logpersist.cat": ("target/product/ps4/system/bin/logpersist.cat", "logpersist.start"),
    "system/bin/logpersist.stop": ("target/product/ps4/system/bin/logpersist.stop", "logpersist.start"),
}

import json
from pathlib import Path

from boot28_eng_provenance import (
    EvidenceError,
    REQUIRED_CONFIGURATION,
    LUNCH_TARGET,
    regular_file,
    sha256,
)

BUNDLE_FORMAT = "BOOT28-PS4-ENG-artifact-bundle-v1"
EVIDENCE_PATH = "build-evidence/eng-build.json"


def verify_bundle(bundle):
    bundle = Path(bundle).resolve(strict=True)

    manifest = json.loads(
        regular_file(bundle, "artifact-manifest.json").read_text()
    )

    if manifest.get("format") != BUNDLE_FORMAT:
        raise EvidenceError("Strict ENG bundle format required")

    if manifest.get("target_product") != LUNCH_TARGET:
        raise EvidenceError("Incorrect ENG lunch target")

    if manifest.get("build_variant") != "eng":
        raise EvidenceError("ENG build variant required")

    for flag in (
        "private_keys_included",
        "adb_authorization_key_included",
        "generated_disk_images_included",
    ):
        if manifest.get(flag) is not False:
            raise EvidenceError(f"Invalid exclusion flag: {flag}")

    evidence = regular_file(bundle, EVIDENCE_PATH)

    if sha256(evidence) != manifest.get("build_evidence_sha256"):
        raise EvidenceError("Build evidence checksum mismatch")

    report = json.loads(evidence.read_text())

    if report.get("build_status") != 0:
        raise EvidenceError("Successful build required")

    if report.get("configuration") != REQUIRED_CONFIGURATION:
        raise EvidenceError("Incorrect ENG build configuration")

    inventory = report.get("artifact_inventory", {})
    records = manifest.get("compiled_artifacts", [])

    if len(records) != len(ARTIFACTS):
        raise EvidenceError("Incomplete compiled artifact inventory")

    seen = set()

    for record in records:
        relative = record["path"]

        if relative not in ARTIFACTS or relative in seen:
            raise EvidenceError(f"Unexpected artifact: {relative}")

        seen.add(relative)

        if record["source_out_path"] != ARTIFACTS[relative]:
            raise EvidenceError(f"Incorrect source path: {relative}")

        path = regular_file(bundle, relative)

        if path.stat().st_size != record["size_bytes"]:
            raise EvidenceError(f"Artifact size mismatch: {relative}")

        digest = sha256(path)

        if digest != record["sha256"]:
            raise EvidenceError(f"Artifact checksum mismatch: {relative}")

        if digest != inventory.get(ARTIFACTS[relative]):
            raise EvidenceError(f"Artifact lacks ENG provenance: {relative}")

    links = manifest.get("compiled_symlinks", [])

    if len(links) != len(SYMLINKS):
        raise EvidenceError("Incomplete symlink inventory")

    seen_links = set()
    recorded_links = report.get("symlink_inventory", {})

    for record in links:
        relative = record["path"]

        if relative not in SYMLINKS or relative in seen_links:
            raise EvidenceError(f"Unexpected symlink: {relative}")

        seen_links.add(relative)

        source_relative, expected_target = SYMLINKS[relative]
        path = bundle / relative

        if recorded_links.get(source_relative) != expected_target:
            raise EvidenceError(f"Symlink lacks ENG provenance: {relative}")

        if record["target"] != expected_target:
            raise EvidenceError(f"Incorrect symlink record: {relative}")

        if not path.is_symlink():
            raise EvidenceError(f"Missing required symlink: {relative}")

        if path.readlink().as_posix() != expected_target:
            raise EvidenceError(f"Incorrect symlink target: {relative}")

        target = path.resolve(strict=True)

        if not target.is_relative_to(bundle):
            raise EvidenceError(f"Escaping symlink: {relative}")

        if target.relative_to(bundle).as_posix() not in ARTIFACTS:
            raise EvidenceError(f"Unrecorded symlink target: {relative}")

    allowed = (
        set(ARTIFACTS)
        | set(SYMLINKS)
        | {"artifact-manifest.json", EVIDENCE_PATH}
    )

    actual = set()

    for path in bundle.rglob("*"):
        if path.is_symlink() or not path.is_dir():
            actual.add(path.relative_to(bundle).as_posix())

    if actual != allowed:
        raise EvidenceError(
            f"Unexpected or missing bundle contents: {actual ^ allowed}"
        )

    return len(records), len(links)
