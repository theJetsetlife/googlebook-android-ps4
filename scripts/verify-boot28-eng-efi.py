
import argparse
import json
from pathlib import Path

from boot28_eng_provenance import EngEvidence

from boot28_eng_elf_closure import library_name

from boot28_eng_efi_packager import (
    PRODUCT,
    checked_file,
    digest,
    load_policy,
    package_candidate,
    verified_artifact,
)


REPO = Path(__file__).resolve().parents[1]


def require(condition, message):
    if not condition:
        raise ValueError(message)


def canonical_json(value):
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )


def load_library_pool(path):
    policy = json.loads(path.read_text())

    expected = {
        "format": "BOOT28-ENG-EFI-library-pool-v1",
        "lunch_target": "gb01_ps4-cp2a-eng",
        "architecture": "x86_64",
        "architecture_variant": "jaguar",
        "selection_source": "native-ninja-graph",
        "package_complete_pool": False,
        "packaging_selection": "recursive-DT_NEEDED-closure",
        "historical_binary_fallback_allowed": False,
    }

    for key, value in expected.items():
        require(
            canonical_json(policy.get(key))
            == canonical_json(value),
            f"Invalid library pool policy: {key}",
        )

    mapping = policy.get("library_inputs")

    require(
        isinstance(mapping, dict),
        "Missing library pool mapping",
    )

    require(
        0 < len(mapping) <= 512,
        "Invalid library pool size",
    )

    require(
        policy.get("library_count") == len(mapping),
        "Library pool count mismatch",
    )

    for name, relative in mapping.items():
        require(
            name.startswith("system/lib64/")
            and library_name(name.removeprefix("system/lib64/")),
            f"Invalid library pool entry: {name}",
        )

        require(
            relative == PRODUCT + "vendor_ramdisk/" + name,
            f"Invalid library source mapping: {name}",
        )

    require(
        {
            "system/lib64/libc.so",
            "system/lib64/libdl.so",
            "system/lib64/libm.so",
        } <= set(mapping),
        "Incomplete Bionic library pool",
    )

    return mapping


def verify_reproduction(
    compressed,
    report,
    reproduced,
    expected_report,
    pool,
):
    require(
        compressed == reproduced,
        "EFI archive reproduction mismatch",
    )

    require(
        canonical_json(report)
        == canonical_json(expected_report),
        "EFI packaging report mismatch",
    )

    require(
        digest(compressed) == report.get("initramfs_sha256"),
        "EFI archive checksum mismatch",
    )

    require(
        len(compressed) == report.get("initramfs_size_bytes"),
        "EFI archive size mismatch",
    )

    require(
        report.get("format")
        == "BOOT28-ENG-EFI-packaging-candidate-v1",
        "Unexpected EFI candidate format",
    )

    require(
        report.get("lunch_target") == "gb01_ps4-cp2a-eng",
        "Non-ENG candidate rejected",
    )

    require(
        report.get("archive_roundtrip_verified") is True,
        "Missing archive roundtrip verification",
    )

    require(
        report.get("elf_closure_verified") is True,
        "Missing structural ELF verification",
    )

    require(
        report.get("elf_closure_scope")
        == "structural-DT_NEEDED-only",
        "Unexpected ELF verification scope",
    )

    libraries = report["elf_closure"]["libraries"]

    require(
        len(libraries) == len(set(libraries)),
        "Duplicate packaged library",
    )

    require(
        set(libraries) <= set(pool),
        "Packaged library outside registered native pool",
    )

    for key in (
        "symbol_resolution_verified",
        "isa_compatibility_verified",
        "generic_metadata_isolation_verified",
        "runtime_verified",
        "deployment_accepted",
        "physical_storage_written",
    ):
        require(
            report.get(key) is False,
            f"Unsupported acceptance claim: {key}",
        )

    return {
        "format": "BOOT28-ENG-EFI-reproduction-report-v1",
        "lunch_target": "gb01_ps4-cp2a-eng",
        "initramfs_sha256": digest(compressed),
        "initramfs_size_bytes": len(compressed),
        "library_pool_count": len(pool),
        "packaged_library_count": len(libraries),
        "byte_identical_reproduction": True,
        "packaging_report_verified": True,
        "structural_elf_closure_verified": True,
        "symbol_resolution_verified": False,
        "isa_compatibility_verified": False,
        "generic_metadata_isolation_verified": False,
        "runtime_verified": False,
        "deployment_accepted": False,
        "physical_storage_written": False,
    }


def verify_candidate(
    candidate,
    evidence,
    metadata_policy,
    library_policy,
):
    candidate = candidate.absolute()

    require(
        candidate.resolve() == candidate
        and candidate.is_dir(),
        "Missing or redirected EFI candidate directory",
    )

    image = checked_file(
        candidate,
        "initramfs.unverified.cpio.gz",
    )

    report_path = checked_file(
        candidate,
        "efi-candidate.json",
    )

    report = json.loads(report_path.read_text())

    policy = load_policy(metadata_policy)
    pool = load_library_pool(library_policy)

    for relative in pool.values():
        verified_artifact(evidence, relative)

    compressed = image.read_bytes()

    reproduced, expected = package_candidate(
        evidence,
        policy,
    )

    expected["metadata_policy_sha256"] = digest(
        metadata_policy.read_bytes()
    )

    result = verify_reproduction(
        compressed,
        report,
        reproduced,
        expected,
        pool,
    )

    result["library_policy_sha256"] = digest(
        library_policy.read_bytes()
    )

    result["metadata_policy_sha256"] = digest(
        metadata_policy.read_bytes()
    )

    result["candidate_report_sha256"] = digest(
        report_path.read_bytes()
    )

    result["artifact_inventory_sha256"] = digest(
        checked_file(
            evidence.evidence_dir,
            "artifact-sha256.txt",
        ).read_bytes()
    )

    result["host_tool_inventory_sha256"] = digest(
        checked_file(
            evidence.evidence_dir,
            "host-tool-sha256.txt",
        ).read_bytes()
    )

    return result


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--candidate", type=Path, required=True
    )

    parser.add_argument(
        "--aosp-out", type=Path, required=True
    )

    parser.add_argument(
        "--build-evidence", type=Path, required=True
    )

    args = parser.parse_args()

    evidence = EngEvidence(
        args.aosp_out,
        args.build_evidence,
    )

    result = verify_candidate(
        args.candidate,
        evidence,
        REPO / "docs/BOOT28/ps4-eng-efi-fs-config.json",
        REPO / "docs/BOOT28/ps4-eng-efi-library-pool.json",
    )

    print(json.dumps(
        result,
        indent=2,
        sort_keys=True,
    ))


if __name__ == "__main__":
    main()
