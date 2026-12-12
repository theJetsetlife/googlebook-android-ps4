"""Strict ENG provenance for logical vendor and physical GBVENDOR."""

from pathlib import Path

from boot28_eng_provenance import (
    EngEvidence,
    EvidenceError,
    REQUIRED_CONFIGURATION,
    LUNCH_TARGET,
    regular_file,
    safe_relative,
    sha256,
)

PREFIX = "target/product/ps4/"

GRAPHICS_ARTIFACTS = {
    "bin/hw/android.hardware.composer.hwc3-service.drm",
    "lib64/drm_hwcomposer_atom_reporter.so",
    "lib64/libminigbm_gralloc.so",
    "lib64/libminigbm_gralloc4_utils.so",
    "lib64/hw/mapper.minigbm.so",
    "lib64/hw/gralloc.minigbm.so",
    "bin/hw/android.hardware.graphics.allocator-service.minigbm",
}

# Init declarations Ruby ships for services that cannot run on PlayStation 4 hardware. Both vendor
# partitions replace them with the device/sony/ps4 overrides, which only add "disabled".
SERVICE_OVERRIDES = {
    "etc/init/android.hardware.camera.provider@2.7-service-legacy-wrapper.rc",
    "etc/init/android.hardware.camera.provider-usb-service.android-desktop.rc",
    "etc/init/suspend_notification_service.rc",
    "etc/init/suspend_diagnostics.rc",
    "etc/init/touchpad-inhibitor-service.rc",
    "etc/init/hal_desktop_charge_control_default.rc",
    "etc/init/storage_metrics_service.rc",
    "etc/init/android.hardware.health-service.android-desktop.rc",
}

# PS4-native replacements for ChromeOS hardware services, compiled from device/sony/ps4/ec. Both
# vendor partitions replace Ruby's executor binary, init declaration and VINTF fragment with them.
NATIVE_SERVICES = {
    "bin/crossystem",
    "bin/hw/vendor.google.desktop.ec-executor",
    "etc/init/ec-executor.rc",
    "etc/vintf/manifest/vendor.google.desktop.ec-executor.xml",
    # AOSP external (USB/UVC) camera provider, built for Jaguar. None of these files exist in the donor
    # vendor partitions, so the component policy adds them.
    "bin/hw/android.hardware.camera.provider-V1-external-service",
    "etc/init/android.hardware.camera.provider-V1-external-service.rc",
    "etc/vintf/manifest/android.hardware.camera.provider.external.xml",
    "etc/permissions/android.hardware.camera.external.xml",
    "lib64/android.hardware.camera.device-V1-ndk.so",
    "lib64/android.hardware.camera.metadata-V1-ndk.so",
    "lib64/android.hardware.camera.provider-V1-external-impl.so",
    "lib64/android.hardware.camera.provider-V1-ndk.so",
    "lib64/camera.device-external-impl.so",
}

# PS4 GPU driver: Mesa 26.3.1 (RadeonSI EGL/GLES, GBM backend, RADV), pinned prebuilts installed by the
# AOSP build from vendor/boot28/mesa. Ruby ships no Mesa (it uses ANGLE on Intel Vulkan), so both vendor
# partitions add them; without an EGL driver SurfaceFlinger aborts at start.
MESA_ARTIFACTS = {
    "lib64/egl/libEGL_mesa.so",
    "lib64/egl/libGLESv1_CM_mesa.so",
    "lib64/egl/libGLESv2_mesa.so",
    "lib64/libgallium_dri.so",
    "lib64/libgbm_mesa.so",
    "lib64/gbm/dri_gbm.so",
    "lib64/hw/vulkan.radeon.so",
}

# Ruby's vendor BoringSSL is built for an x86-64-v3 baseline: SHA-256 calls SHA-NI directly and ADX and
# BMI2 are assumed, so every vendor process traps into the kernel emulator. Both vendor partitions replace
# the pair with the source-built vendor variants, which select those paths from CPUID. Every BoringSSL
# symbol a vendor binary imports is exported by the source-built pair.
BORINGSSL_ARTIFACTS = {
    "lib64/libcrypto.so",
    "lib64/libssl.so",
}

VENDOR_ARTIFACTS = GRAPHICS_ARTIFACTS | SERVICE_OVERRIDES | NATIVE_SERVICES | MESA_ARTIFACTS | BORINGSSL_ARTIFACTS

PROPERTY_PATHS = {
    "build.prop",
    "etc/build.prop",
}

EVIDENCE_FILES = (
    "product-build-configuration.txt",
    "build-environment.txt",
    "build-summary.txt",
    "artifact-sha256.txt",
    "resolved-manifest.xml",
    "source-parity.json",
    "source-input-check.txt",
    "build.log",
)


# Vendor files built under a different install name because another module owns the real one
# (the upstream ChromeOS crossystem installs vendor/bin/crossystem).
SOURCE_ALIASES = {
    "bin/crossystem": "bin/crossystem.ps4",
}


def vendor_sources(relative):
    return {
        PREFIX + "vendor/" + relative,
        PREFIX + "system/vendor/" + relative,
        PREFIX + "vendor/" + SOURCE_ALIASES.get(relative, relative),
        PREFIX + "system/vendor/" + SOURCE_ALIASES.get(relative, relative),
    }


def verify_vendor_properties(data):
    properties = {}

    for line in data.decode("utf-8").splitlines():
        line = line.strip()

        if not line or line.startswith("#") or "=" not in line:
            continue

        key, value = line.split("=", 1)

        if key not in ("ro.vendor.build.type", "ro.build.type"):
            continue

        if key in properties:
            raise EvidenceError(f"Duplicate vendor property: {key}")

        properties[key] = value

    if properties.get("ro.vendor.build.type") != "eng":
        raise EvidenceError("Compiled vendor properties must be ENG")

    if properties.get("ro.build.type", "eng") != "eng":
        raise EvidenceError("Non-ENG global vendor build type")

    return properties


def verify_vendor_inputs(args):
    evidence = EngEvidence(
        args.aosp_out,
        args.build_evidence,
    )

    partition = (
        "GBVENDOR"
        if args.source_gbvendor_image is not None
        else "vendor"
    )

    inputs = {}

    prop = evidence.require_source(args.vendor_build_prop)
    prop_relative = prop.relative_to(evidence.out_dir).as_posix()

    allowed_properties = set()

    for relative in PROPERTY_PATHS:
        allowed_properties.update(vendor_sources(relative))

    if prop_relative not in allowed_properties:
        raise EvidenceError("Incorrect compiled vendor property source")

    properties = verify_vendor_properties(prop.read_bytes())

    inputs["vendor_build_prop"] = {
        "source_out_path": prop_relative,
        "sha256": evidence.artifacts[prop_relative],
    }

    targets = set()

    for operation in ("replacement", "addition", "upsert"):
        for item in getattr(args, operation, ()):
            if "=" not in item:
                raise EvidenceError(f"Malformed vendor input: {item}")

            destination, source = item.split("=", 1)

            if destination.startswith("vendor/"):
                destination = destination.removeprefix("vendor/")

            safe_relative(destination)

            if destination in PROPERTY_PATHS:
                raise EvidenceError(
                    "Vendor properties require --vendor-build-prop"
                )

            if destination in targets:
                raise EvidenceError(
                    f"Duplicate vendor destination: {destination}"
                )

            targets.add(destination)

            path = evidence.require_source(source)
            relative = path.relative_to(evidence.out_dir).as_posix()

            if relative not in vendor_sources(destination):
                raise EvidenceError(
                    f"Incorrect compiled vendor source: {destination}"
                )

            if destination == "odm/etc/build.prop":
                from boot28_eng_native_authority import validate_native
                validate_native(path.read_bytes(), "odm")

            inputs[destination] = {
                "source_out_path": relative,
                "sha256": evidence.artifacts[relative],
                "operation": operation,
            }

    if partition == "GBVENDOR":
        missing = GRAPHICS_ARTIFACTS - targets

        if missing:
            raise EvidenceError(
                f"Incomplete ENG graphics stack: {sorted(missing)}"
            )

    missing = SERVICE_OVERRIDES - targets

    if missing:
        raise EvidenceError(
            f"Incomplete PS4 service overrides: {sorted(missing)}"
        )

    missing = NATIVE_SERVICES - targets

    if missing:
        raise EvidenceError(
            f"Incomplete PS4 native services: {sorted(missing)}"
        )

    missing = MESA_ARTIFACTS - targets

    if missing:
        raise EvidenceError(
            f"Incomplete PS4 GPU driver: {sorted(missing)}"
        )

    missing = BORINGSSL_ARTIFACTS - targets

    if missing:
        raise EvidenceError(
            f"Incomplete Jaguar vendor BoringSSL: {sorted(missing)}"
        )

    return {
        "partition": partition,
        "build_variant": "eng",
        "lunch_target": LUNCH_TARGET,
        "out_dir": str(evidence.out_dir),
        "evidence_dir": str(evidence.evidence_dir),
        "configuration": {
            key: evidence.configuration[key]
            for key in REQUIRED_CONFIGURATION
        },
        "evidence_sha256": {
            name: sha256(
                regular_file(evidence.evidence_dir, name)
            )
            for name in EVIDENCE_FILES
        },
        "compiled_properties": properties,
        "verified_inputs": inputs,
        "compiled_artifact_fallback_allowed": False,
    }
