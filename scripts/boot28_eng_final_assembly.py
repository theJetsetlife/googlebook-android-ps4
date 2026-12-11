
import hashlib
import json
import runpy
from pathlib import Path

from boot28_eng_provenance import sha256

from boot28_eng_assembly import verify_assembly_inputs

from boot28_eng_signing import (
    checked_path,
    verify_signing_inputs,
    LOGICAL_PARTITIONS,
)

from boot28_eng_avb_properties import (
    property_inventory,
    collect_signing_snapshots,
    reconcile_properties,
)


REPO = Path(__file__).resolve().parents[1]

VBMETA_CAPACITY = 4 * 1024 * 1024


def require(condition, message):
    if not condition:
        raise ValueError(message)


def validate_report_binding(report, expected):
    require(
        isinstance(report, dict),
        "Invalid VBMeta report",
    )

    for key, value in expected.items():
        require(
            key in report
            and type(report[key]) is type(value)
            and report[key] == value,
            f"VBMeta report mismatch: {key}",
        )


def retained_image_hashes(items, required):
    images = {}

    for item in items:
        name, separator, value = item.partition("=")

        require(
            bool(separator)
            and name in required
            and name not in images,
            f"Unexpected or duplicate retained image: {name}",
        )

        images[name] = checked_path(value)

    require(
        set(images) == required,
        "Incomplete retained partition image set",
    )

    return {
        name: sha256(path)
        for name, path in sorted(images.items())
    }


def embedded_public_key_hash(image, header):
    offset = header.public_key_offset
    size = header.public_key_size

    require(
        offset >= 0
        and size == 1032
        and offset + size
        <= header.auxiliary_data_block_size,
        "Unexpected RSA4096 AVB public key geometry",
    )

    start = (
        header.SIZE
        + header.authentication_data_block_size
        + offset
    )

    with image.open("rb") as stream:
        stream.seek(start)
        key = stream.read(size)

    require(
        len(key) == size,
        "Truncated embedded AVB public key",
    )

    return hashlib.sha256(key).hexdigest()


def verify_vbmeta_candidate(args, signing):
    image = checked_path(args.vbmeta_image)
    report_path = checked_path(args.vbmeta_report)
    original = checked_path(args.original_vbmeta)

    report = json.loads(report_path.read_text())

    require(
        0 < image.stat().st_size <= VBMETA_CAPACITY,
        "Invalid signed VBMeta image size",
    )

    builder = runpy.run_path(
        str(REPO / "scripts/build-boot28-dev-vbmeta.py")
    )

    avb = builder["load_avbtool"](
        Path(args.avbtool).resolve(strict=True)
    )

    read = builder["read_descriptor_inventory"]

    original_header, original_descriptors, original_inventory = (
        read(avb, original)
    )

    builder["validate_original_inventory"](
        original_inventory
    )

    header, descriptors, inventory = read(avb, image)

    builder["validate_rollback_policy"](
        original_header,
        header.rollback_index,
    )

    builder["validate_rollback_policy"](
        header,
        header.rollback_index,
    )

    # AVB algorithm type 2 is SHA256_RSA4096.

    require(
        header.algorithm_type == 2,
        "Signed VBMeta must use SHA256_RSA4096",
    )

    changed = {
        partition: checked_path(
            getattr(args, partition + "_image")
        )
        for partition in builder["CHANGED_TYPES"]
    }

    expected_inventory = builder["expected_final_inventory"](
        avb,
        original_inventory,
        changed,
    )

    require(
        inventory == expected_inventory,
        "Signed partition descriptor inventory mismatch",
    )

    original_properties = property_inventory(
        avb, original_descriptors
    )

    snapshots = collect_signing_snapshots(args, signing)

    expected_properties, origins = reconcile_properties(
        original_properties,
        snapshots,
    )

    actual_properties = property_inventory(
        avb, descriptors
    )

    require(
        actual_properties == expected_properties,
        "Signed property descriptor inventory mismatch",
    )

    required_minor = (
        original_header.required_libavb_version_minor
    )

    require(
        original_header.required_libavb_version_major == 1,
        "Unsupported original libavb version",
    )

    for partition, path in changed.items():
        footer, footer_descriptors, _ = read(avb, path)

        require(
            footer.required_libavb_version_major == 1,
            f"Unsupported footer libavb version: {partition}",
        )

        required_minor = max(
            required_minor,
            footer.required_libavb_version_minor,
        )

        footer_properties = property_inventory(
            avb, footer_descriptors
        )

        if partition == "init_boot":
            expected_internal = {
                key: value
                for key, value in expected_properties.items()
                if key.startswith(
                    "com.android.build.init_boot."
                )
            }

            require(
                footer_properties == expected_internal,
                "Internal init_boot AVB properties mismatch",
            )

    require(
        header.required_libavb_version_major == 1
        and header.required_libavb_version_minor
        >= required_minor,
        "Signed libavb version requirement regressed",
    )

    image_hash = sha256(image)
    original_hash = sha256(original)

    retained = retained_image_hashes(
        args.unchanged_image,
        builder["RETAINED_PARTITIONS"],
    )

    changed_hashes = {
        name: item["image_sha256"]
        for name, item in signing["partitions"].items()
    }

    expected = {
        "format": "BOOT28-development-vbmeta-a",
        "build_variant": "eng",
        "eng_provenance": signing,
        "signature_algorithm": "SHA256_RSA4096",
        "rollback_index": header.rollback_index,
        "original_rollback_index": (
            original_header.rollback_index
        ),
        "rollback_index_location": 0,
        "rollback_policy_verified": True,
        "flags": 0,
        "vbmeta_image_sha256": image_hash,
        "vbmeta_image_size_bytes": image.stat().st_size,
        "partition_size_bytes": VBMETA_CAPACITY,
        "original_vbmeta_sha256": original_hash,
        "changed_partition_image_sha256": changed_hashes,
        "retained_partition_image_sha256": retained,
        "verified_descriptors": sorted(inventory),
        "descriptor_contents_verified": True,
        "property_descriptor_contents_verified": True,
        "property_descriptor_policy": (
            "single-authoritative-carrier"
        ),
        "property_descriptors": {
            key: value.decode("utf-8")
            for key, value in sorted(actual_properties.items())
        },
        "property_descriptor_origins": origins,
        "required_libavb_version_minor": required_minor,
        "public_key_sha256": embedded_public_key_hash(
            image, header
        ),
        "physical_storage_written": False,
        "private_key_stored_outside_repository": True,
        "avbtool_verify_image": (
            "passed; signature and all referenced "
            "data descriptors verified"
        ),
    }

    validate_report_binding(report, expected)

    require(
        checked_path(report["vbmeta_image"]) == image,
        "VBMeta report references another image",
    )

    return {
        "partition": "vbmeta",
        "image": str(image),
        "image_sha256": image_hash,
        "report": str(report_path),
        "report_sha256": sha256(report_path),
        "original_vbmeta_sha256": original_hash,
        "retained_partition_image_sha256": retained,
        "public_key_sha256": expected["public_key_sha256"],
        "build_variant": "eng",
        "evidence_dir": signing["evidence_dir"],
        "descriptor_inventory_verified": True,
        "property_inventory_verified": True,
        "signing_report_verified": True,
        "independent_signature_verification_completed": False,
        "raw_source_binding_verified": False,
    }


def verify_complete_assembly_inputs(args):
    accepted = verify_assembly_inputs(args)

    require(
        set(accepted) == set(LOGICAL_PARTITIONS) | {"GBVENDOR"},
        "Incomplete filesystem candidate acceptance",
    )

    signing = verify_signing_inputs(args)

    for partition in LOGICAL_PARTITIONS:
        require(
            accepted[partition]
            == signing["partitions"][partition],
            f"Assembly and signing evidence differ: {partition}",
        )

    require(
        accepted["GBVENDOR"]["evidence_dir"]
        == signing["evidence_dir"],
        "GBVENDOR belongs to another ENG build",
    )

    accepted["init_boot"] = signing["partitions"]["init_boot"]

    accepted["vbmeta"] = verify_vbmeta_candidate(
        args,
        signing,
    )

    require(
        len(accepted) == 7,
        "Expected seven accepted partition candidates",
    )

    return accepted
