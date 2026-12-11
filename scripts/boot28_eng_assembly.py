"""Fail-closed ENG partition acceptance for final BOOT28 assembly."""

import json
from pathlib import Path

from boot28_eng_provenance import (
    EngEvidence,
    EvidenceError,
    REQUIRED_CONFIGURATION,
    LUNCH_TARGET,
    regular_file,
    sha256,
)

from boot28_eng_vendor_inputs import GRAPHICS_ARTIFACTS, NATIVE_SERVICES, SERVICE_OVERRIDES

from boot28_eng_apex_integration import (
    signed_mode, verify_signed_inputs, verify_system_readback,
)

FORMATS = {
    "system": "BOOT28-Ruby-system-a-development-candidate",
    "product": "BOOT28-Ruby-product-partition-candidate",
    "vendor": "BOOT28-Ruby-vendor-a-development-candidate",
    "system_ext": "BOOT28-Ruby-system-ext-development-candidate",
    "GBVENDOR": "BOOT28-Ruby-GBVENDOR-development-candidate",
}

REQUIRED_INPUTS = {
    "system": {
        "system_build_prop",
        "runtime_apex",
        "bootstrap_linker",
        "init_binary",
        "system/lib64/bootstrap/libc.so",
        "system/lib64/bootstrap/libdl.so",
        "system/lib64/bootstrap/libdl_android.so",
        "system/lib64/bootstrap/libm.so",
        "system/etc/init/hw/init.boot28-ps4.rc",
        "system/bin/vold",
        "system/bin/surfaceflinger",
        "system/bin/cameraserver",
        "system/bin/audioserver",
        "system/lib64/libaudioprocessing.so",
        "system/lib64/libaudioutils.so",
        "system/lib64/libblas.so",
        "system/lib64/libFFTEm.so",
        "system/bin/fsck.exfat",
        "system/bin/mkfs.exfat",
    },
    "product": {
        "product_build_prop",
        "adb_keys",
    },
    "vendor": {
        "vendor_build_prop",
        "odm/etc/build.prop",
    } | SERVICE_OVERRIDES | NATIVE_SERVICES,
    "system_ext": {
        "system_ext_build_prop",
    },
    "GBVENDOR": {
        "vendor_build_prop",
        "odm/etc/build.prop",
    } | GRAPHICS_ARTIFACTS | SERVICE_OVERRIDES | NATIVE_SERVICES,
}

REQUIRED_EVIDENCE = {
    "product-build-configuration.txt",
    "build-environment.txt",
    "build-summary.txt",
    "artifact-sha256.txt",
    "resolved-manifest.xml",
    "source-parity.json",
    "source-input-check.txt",
    "build.log",
}


def require(condition, message):
    if not condition:
        raise EvidenceError(message)


def verify_candidate(partition, image, report_path, evidence):
    image = Path(image).expanduser().absolute()
    report_path = Path(report_path).expanduser().absolute()

    for path in (image, report_path):
        require(
            path.is_file()
            and not path.is_symlink()
            and path.resolve(strict=True) == path,
            f"Invalid candidate input: {path}",
        )

    report = json.loads(report_path.read_text())

    require(
        report.get("format") == FORMATS[partition],
        f"Incorrect candidate report format: {partition}",
    )

    provenance = report.get("eng_provenance", {})

    require(
        provenance.get("partition") == partition,
        f"Incorrect provenance partition: {partition}",
    )

    require(
        provenance.get("build_variant") == "eng",
        f"ENG candidate required: {partition}",
    )

    require(
        provenance.get("lunch_target") == LUNCH_TARGET,
        f"Incorrect lunch target: {partition}",
    )

    require(
        provenance.get("configuration") == REQUIRED_CONFIGURATION,
        f"Incorrect build configuration: {partition}",
    )

    require(
        provenance.get("compiled_artifact_fallback_allowed") is False,
        f"Artifact fallback prohibited: {partition}",
    )

    require(
        provenance.get("out_dir") == str(evidence.out_dir),
        f"Different compilation OUT_DIR: {partition}",
    )

    require(
        provenance.get("evidence_dir") == str(evidence.evidence_dir),
        f"Different compilation evidence record: {partition}",
    )

    evidence_hashes = provenance.get("evidence_sha256", {})

    require(
        REQUIRED_EVIDENCE <= set(evidence_hashes),
        f"Incomplete compilation evidence: {partition}",
    )

    for name, digest in evidence_hashes.items():
        require(
            sha256(regular_file(evidence.evidence_dir, name)) == digest,
            f"Compilation evidence changed: {partition}: {name}",
        )

    inputs = provenance.get("verified_inputs", {})

    from boot28_eng_k04 import PATHS

    k04_inputs = {
        item["source_out_path"]
        for item in inputs.values()
        if item.get("source_out_path") in PATHS
    }

    if partition == "system":
        require(
            k04_inputs == PATHS
            and PATHS <= set(evidence.artifacts)
            and "k04_evidence_sha256" not in provenance,
            "K04 outputs must come from the primary native ENG build inventory",
        )


    require(
        REQUIRED_INPUTS[partition] <= set(inputs),
        f"Incomplete compiled input inventory: {partition}",
    )

    signed = None

    if partition == "system" and signed_mode(evidence):
        signed = verify_signed_inputs(evidence, inputs)

    for label, record in inputs.items():
        relative = record["source_out_path"]

        if record.get("kind") == "symlink":
            inventory = json.loads(
                regular_file(
                    evidence.evidence_dir,
                    "artifact-symlinks.json",
                ).read_text()
            )

            require(
                inventory.get(relative) == record["target"],
                f"Missing symlink provenance: {label}",
            )

            source = evidence.out_dir / relative

            require(
                source.is_symlink()
                and source.parent.resolve() == source.parent
                and source.readlink().as_posix() == record["target"],
                f"Compiled symlink changed: {label}",
            )

            target = evidence.require_artifact(
                record["target_source_out_path"]
            )

            require(
                source.resolve(strict=True) == target
                and sha256(target) == record["target_sha256"],
                f"Compiled symlink target changed: {label}",
            )

        else:
            source = evidence.require_artifact(relative)

            require(
                sha256(source) == record["sha256"],
                f"Compiled input changed: {label}",
            )

    if partition == "system":
        image_record = report["system_partition_image"]
        recorded_image = image_record["path"]
        expected_hash = image_record["sha256"]

        properties = report.get("debug_properties", {})

        expected_properties = {
            "ro.build.type": "eng",
            "ro.system.build.type": "eng",
            "ro.debuggable": "1",
            "ro.secure": "0",
        }

    elif partition == "product":
        recorded_image = report["product_image"]
        expected_hash = report["product_image_sha256"]

        properties = report.get("merged_properties", {})

        expected_properties = {
            "ro.build.type": "eng",
            "ro.product.build.type": "eng",
        }

    elif partition == "system_ext":
        recorded_image = report["system_ext_image"]
        expected_hash = report["system_ext_image_sha256"]

        properties = report[
            "merged_system_ext_properties"
        ]["properties"]

        expected_properties = {
            "ro.system_ext.build.type": "eng",
        }

    else:
        if partition == "GBVENDOR":
            recorded_image = report["gbvendor_erofs_image"]
            expected_hash = report["gbvendor_erofs_sha256"]
        else:
            recorded_image = report["vendor_image"]
            expected_hash = report["vendor_image_sha256"]

        properties = report[
            "merged_vendor_properties"
        ]["properties"]

        expected_properties = {
            "ro.vendor.build.type": "eng",
        }

    for key, value in expected_properties.items():
        require(
            properties.get(key) == value,
            f"Incorrect partition property: {partition}: {key}",
        )

    require(
        properties.get("ro.build.type", "eng") == "eng",
        f"Conflicting global build type: {partition}",
    )

    require(
        Path(recorded_image).resolve(strict=True) == image,
        f"Candidate report references another image: {partition}",
    )

    require(
        sha256(image) == expected_hash,
        f"Candidate image checksum mismatch: {partition}",
    )

    if signed is not None:
        verify_system_readback(image, signed)

    roundtrip = report.get(
        "erofs_metadata_roundtrip",
        report.get("erofs_xattr_roundtrip", ""),
    )

    require(
        isinstance(roundtrip, str)
        and roundtrip.startswith("passed"),
        f"Missing EROFS round-trip acceptance: {partition}",
    )

    if partition in ("product", "vendor", "system_ext"):
        require(
            report.get("avb_footer_verification") == "passed",
            f"Missing AVB footer acceptance: {partition}",
        )

    if partition != "GBVENDOR":
        require(
            image.stat().st_size == report["partition_size_bytes"],
            f"Candidate partition size mismatch: {partition}",
        )

    require(
        report.get("physical_storage_written") is False,
        f"Unexpected physical storage modification: {partition}",
    )

    return {
        "partition": partition,
        "image": str(image),
        "image_sha256": expected_hash,
        "report": str(report_path),
        "report_sha256": sha256(report_path),
        "build_variant": "eng",
        "evidence_dir": str(evidence.evidence_dir),
    }


def verify_assembly_inputs(args):
    evidence = EngEvidence(
        args.aosp_out,
        args.build_evidence,
    )

    candidates = {
        "system": (
            args.system_image,
            args.system_report,
        ),
        "product": (
            args.product_image,
            args.product_report,
        ),
        "vendor": (
            args.vendor_image,
            args.vendor_report,
        ),
        "system_ext": (
            args.system_ext_image,
            args.system_ext_report,
        ),
        "GBVENDOR": (
            args.gbvendor_erofs_image,
            args.gbvendor_report,
        ),
    }

    return {
        partition: verify_candidate(
            partition,
            image,
            report,
            evidence,
        )
        for partition, (image, report) in candidates.items()
    }
