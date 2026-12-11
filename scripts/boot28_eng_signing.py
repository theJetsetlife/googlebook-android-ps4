
import hashlib
import json
import struct
import tempfile
from pathlib import Path

from boot28_eng_provenance import (
    EngEvidence,
    REQUIRED_CONFIGURATION,
    LUNCH_TARGET,
    regular_file,
    sha256,
)

from boot28_eng_assembly import (
    REQUIRED_EVIDENCE,
    verify_candidate,
)

from boot28_eng_ramdisk_archive import decode_image


REPO = Path(__file__).resolve().parents[1]

PRODUCT = "target/product/ps4/"

LOGICAL_PARTITIONS = (
    "system",
    "vendor",
    "product",
    "system_ext",
)

RETENTION_POLICY = (
    REPO / "docs/BOOT28/ps4-eng-ramdisk-retention.json"
)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def checked_path(value):
    path = Path(value).expanduser().absolute()

    require(
        path.is_file()
        and not path.is_symlink()
        and path.resolve(strict=True) == path,
        f"Invalid signing input: {path}",
    )

    return path


def extract_boot_ramdisk(data):
    require(
        len(data) >= 4096,
        "Truncated init_boot image",
    )

    require(
        data[:8] == b"ANDROID!",
        "Incorrect Android boot image magic",
    )

    kernel_size, ramdisk_size, os_version, header_size = (
        struct.unpack_from("<IIII", data, 8)
    )

    version = struct.unpack_from("<I", data, 40)[0]

    require(
        version == 4 and header_size == 1584,
        "Expected Android boot header version 4",
    )

    require(
        kernel_size == 0,
        "init_boot must not contain a kernel",
    )

    require(
        0 < ramdisk_size <= len(data) - 4096,
        "Invalid init_boot ramdisk size",
    )

    return data[4096:4096 + ramdisk_size]


def verify_reconciled_ramdisk(original, native, deployed, merge_report):
    from boot28_eng_init_boot import select_native_ramdisk

    expected, expected_report = select_native_ramdisk(original, native, {})
    require(deployed == expected,
            "Packaged init_boot differs from independently reconstructed ENG ramdisk")
    require(merge_report == expected_report,
            "Packaged init_boot reconciliation report mismatch")


def verify_init_boot(image, report_path, evidence):
    image = checked_path(image)
    report_path = checked_path(report_path)

    report = json.loads(report_path.read_text())

    require(
        report.get("format")
        == "BOOT28-ENG-init_boot-candidate-v1",
        "Unexpected init_boot report format",
    )

    require(
        report.get("build_variant") == "eng",
        "ENG init_boot required",
    )

    provenance = report["eng_provenance"]

    require(
        provenance.get("build_variant") == "eng"
        and provenance.get("configuration")
        == evidence.configuration
        and all(
            evidence.configuration.get(key) == value
            for key, value in REQUIRED_CONFIGURATION.items()
        ),
        "Incorrect init_boot build configuration",
    )

    require(
        provenance.get("out_dir") == str(evidence.out_dir)
        and provenance.get("evidence_dir")
        == str(evidence.evidence_dir),
        "init_boot belongs to another build",
    )

    require(
        provenance.get(
            "compiled_artifact_fallback_allowed"
        ) is False,
        "init_boot artifact fallback prohibited",
    )

    require(
        provenance.get("retained_entries") == {},
        "Historical ramdisk file retention prohibited",
    )

    require(
        checked_path(report["init_boot_image"]) == image,
        "init_boot report references another image",
    )

    image_hash = sha256(image)

    require(
        report.get("repacked_init_boot_sha256") == image_hash,
        "init_boot checksum mismatch",
    )

    require(
        report.get("partition_size") == image.stat().st_size,
        "init_boot partition size mismatch",
    )

    for key in (
        "ramdisk_readback_verification",
        "internal_avb_verify",
    ):
        require(
            report.get(key) == "passed",
            f"Missing init_boot verification: {key}",
        )

    for key in (
        "runtime_verified",
        "private_key_used",
        "physical_storage_written",
    ):
        require(
            report.get(key) is False,
            f"Unexpected init_boot claim: {key}",
        )

    require(
        "probe_initramfs" not in report,
        "Historical probe initramfs prohibited",
    )

    native = evidence.require_artifact(
        PRODUCT + "ramdisk.img"
    )

    init = evidence.require_artifact(
        PRODUCT + "ramdisk/init"
    )

    marker = evidence.require_artifact(
        PRODUCT + "ramdisk/boot28-debug-enable"
    )

    require(
        checked_path(provenance["compiled_ramdisk"]) == native
        and provenance["compiled_ramdisk_sha256"]
        == sha256(native),
        "Incorrect native ramdisk provenance",
    )

    require(
        checked_path(report["init_binary"]) == init
        and report["init_binary_sha256"] == sha256(init)
        and provenance["compiled_init_sha256"] == sha256(init),
        "Incorrect native init provenance",
    )

    require(
        provenance["activation_marker_sha256"] == sha256(marker),
        "Incorrect diagnostic marker provenance",
    )

    inventory = regular_file(
        evidence.evidence_dir,
        "ramdisk-inventory.json",
    )

    artifact_inventory = regular_file(
        evidence.evidence_dir,
        "artifact-sha256.txt",
    )

    require(
        provenance["ramdisk_inventory_sha256"]
        == sha256(inventory),
        "Ramdisk inventory changed",
    )

    require(
        provenance["artifact_inventory_sha256"]
        == sha256(artifact_inventory),
        "Compiled artifact inventory changed",
    )

    policy_path = checked_path(RETENTION_POLICY)
    policy = json.loads(policy_path.read_text())

    require(
        provenance["retention_policy_sha256"]
        == sha256(policy_path),
        "Ruby retention policy changed",
    )

    require(
        policy.get("format")
        == "BOOT28-Ruby-ramdisk-retention-v1"
        and policy.get("strategy")
        == "complete-native-eng-ramdisk"
        and policy.get("retained_entries") == {},
        "Incorrect Ruby retention policy",
    )

    source = checked_path(report["source_init_boot"])
    source_hash = sha256(source)

    require(
        source_hash == report["source_init_boot_sha256"]
        == provenance["source_init_boot_sha256"]
        == policy["source_init_boot_sha256"],
        "Original init_boot provenance mismatch",
    )

    require(
        image.stat().st_size == source.stat().st_size,
        "Original init_boot geometry changed",
    )

    native_cpio, _ = decode_image(native)

    with tempfile.TemporaryDirectory(
        prefix="boot28-init-boot-readback-"
    ) as temporary:
        packed = Path(temporary) / "ramdisk.img"

        packed.write_bytes(
            extract_boot_ramdisk(image.read_bytes())
        )

        deployed_cpio, _ = decode_image(packed)
        original_packed = Path(temporary) / "original-ramdisk.img"
        original_packed.write_bytes(extract_boot_ramdisk(source.read_bytes()))
        original_cpio, _ = decode_image(original_packed)

    verify_reconciled_ramdisk(
        original_cpio, native_cpio, deployed_cpio, report["ramdisk_merge"]
    )

    from boot28_eng_avb_properties import native_boot_snapshot, boot_patch_month
    snapshot = native_boot_snapshot(evidence)
    require(report["avb_property_inputs"] == snapshot,
            "Native init_boot property snapshot mismatch")
    year, month = map(int, boot_patch_month(snapshot).split("-"))
    encoded = struct.unpack_from("<I", image.read_bytes(), 16)[0]
    require((encoded & 0x7ff) == ((year - 2000) << 4) | month,
            "Init_boot header security patch differs from native declaration")

    require(
        report["deployed_ramdisk_sha256"]
        == digest(deployed_cpio),
        "Deployed ramdisk checksum mismatch",
    )

    require(
        sha256(image) == image_hash,
        "init_boot changed during verification",
    )

    evidence.require_artifact(PRODUCT + "ramdisk.img")

    return {
        "partition": "init_boot",
        "image": str(image),
        "image_sha256": image_hash,
        "report": str(report_path),
        "report_sha256": sha256(report_path),
        "build_variant": "eng",
        "evidence_dir": str(evidence.evidence_dir),
        "native_ramdisk_readback_verified": True,
    }


def verify_signing_inputs(args):
    evidence = EngEvidence(
        args.aosp_out,
        args.build_evidence,
    )

    accepted = {}

    for partition in LOGICAL_PARTITIONS:
        accepted[partition] = verify_candidate(
            partition,
            getattr(args, partition + "_image"),
            getattr(args, partition + "_report"),
            evidence,
        )

    accepted["init_boot"] = verify_init_boot(
        args.init_boot_image,
        args.init_boot_report,
        evidence,
    )

    require(
        len({
            item["image"]
            for item in accepted.values()
        }) == 5,
        "Duplicate signing image path",
    )

    require(
        len({
            item["report"]
            for item in accepted.values()
        }) == 5,
        "Duplicate signing report path",
    )

    return {
        "format": "BOOT28-ENG-signing-provenance-v1",
        "build_variant": "eng",
        "lunch_target": LUNCH_TARGET,
        "configuration": evidence.configuration,
        "out_dir": str(evidence.out_dir),
        "evidence_dir": str(evidence.evidence_dir),
        "evidence_sha256": {
            name: sha256(
                regular_file(evidence.evidence_dir, name)
            )
            for name in sorted(REQUIRED_EVIDENCE)
        },
        "partitions": accepted,
        "compiled_artifact_fallback_allowed": False,
        "runtime_verified": False,
    }
