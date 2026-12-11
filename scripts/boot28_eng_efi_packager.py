
import argparse
import hashlib
import gzip
import json
import os
import re
import subprocess
import tempfile
from pathlib import Path

from boot28_eng_provenance import EngEvidence
from boot28_eng_elf_closure import resolve_closure
from boot28_eng_ramdisk_archive import decode_image
from boot28_eng_efi_archive import (
    REQUIRED_VENDOR,
    valid_vendor_path,
    read_entries,
    merge_efi_archives,
    compress_efi_archive,
    complete_efi_structure,
)


REPO = Path(__file__).resolve().parents[1]
PRODUCT = "target/product/ps4/"
HOST_TOOL = "host/linux-x86/bin/mkbootfs"

PARTITIONS = {
    "system": "system",
    "vendor": "system/vendor",
    "oem": "oem",
    "odm": "system/vendor/odm",
    "product": "system/product",
    "system_ext": "system/system_ext",
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def metadata_mapping():
    return {
        partition + "/etc/fs_config_" + kind:
        PRODUCT + installed + "/etc/fs_config_" + kind
        for partition, installed in PARTITIONS.items()
        for kind in ("dirs", "files")
    }


def load_policy(path):
    policy = json.loads(path.read_text())

    require(
        policy.get("format") == "BOOT28-ENG-EFI-fs-config-v1",
        "Incorrect filesystem metadata policy format",
    )

    require(
        policy.get("lunch_target") == "gb01_ps4-cp2a-eng",
        "ENG metadata policy is mandatory",
    )

    require(
        policy.get("host_tool") == HOST_TOOL,
        "Unexpected packaging tool",
    )

    require(
        policy.get("metadata_inputs") == metadata_mapping(),
        "Incorrect filesystem metadata mapping",
    )

    require(
        policy.get("required_configurations") == 12,
        "Incomplete filesystem metadata policy",
    )

    require(
        policy.get("allow_empty_configuration_files") is True,
        "Empty configuration handling is unspecified",
    )

    require(
        policy.get("allow_host_configuration_fallback") is False,
        "Host metadata fallback is forbidden",
    )

    return policy


def checked_file(root, relative):
    root = Path(root).resolve()
    path = root / relative

    require(
        path.resolve() == path
        and path.is_relative_to(root)
        and path.is_file()
        and not path.is_symlink(),
        f"Missing or redirected input: {relative}",
    )

    return path


def verified_artifact(evidence, relative):
    evidence.require_artifact(relative)

    return checked_file(
        evidence.out_dir,
        relative,
    )


def verify_host_tool(evidence):
    manifest = checked_file(
        evidence.evidence_dir,
        "host-tool-sha256.txt",
    )

    from boot28_eng_build_inventory import read_host_hashes

    recorded = read_host_hashes(manifest)

    require(
        HOST_TOOL in recorded,
        "Invalid host tool checksum record",
    )

    tool = checked_file(
        evidence.out_dir,
        HOST_TOOL,
    )

    require(
        digest(tool.read_bytes()) == recorded[HOST_TOOL],
        "Native mkbootfs checksum mismatch",
    )

    require(
        os.access(tool, os.X_OK),
        "Native mkbootfs is not executable",
    )

    return tool


def copy_verified(evidence, relative, destination):
    source = verified_artifact(evidence, relative)

    payload = source.read_bytes()

    destination.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    with destination.open("xb") as stream:
        stream.write(payload)

    destination.chmod(0o444)

    evidence.require_artifact(relative)

    require(
        source.read_bytes() == payload,
        f"Input changed during staging: {relative}",
    )

    return digest(payload)


def stage_metadata(evidence, root, policy):
    require(
        policy["metadata_inputs"] == metadata_mapping(),
        "Unexpected metadata inputs",
    )

    root.mkdir()

    inventory = {}

    for destination, source in sorted(
        policy["metadata_inputs"].items()
    ):
        inventory[destination] = copy_verified(
            evidence,
            source,
            root / destination,
        )

    require(
        len(inventory) == 12,
        "Incomplete isolated metadata",
    )

    return inventory


def stage_vendor(evidence, root, approved):
    approved = set(approved)

    require(
        REQUIRED_VENDOR <= approved,
        "Required vendor resource missing",
    )

    require(
        all(valid_vendor_path(name) for name in approved),
        "Unapproved vendor resource",
    )

    root.mkdir()

    inventory = {}

    for name in sorted(approved):
        relative = PRODUCT + "vendor_ramdisk/" + name

        inventory[name] = copy_verified(
            evidence,
            relative,
            root / name,
        )

    return inventory


def package_vendor(evidence, policy, approved):
    tool = verify_host_tool(evidence)

    with tempfile.TemporaryDirectory(
        prefix="boot28-native-efi-"
    ) as temporary:
        root = Path(temporary)

        metadata = root / "metadata"
        vendor = root / "vendor"

        metadata_inventory = stage_metadata(
            evidence, metadata, policy
        )

        vendor_inventory = stage_vendor(
            evidence, vendor, approved
        )

        result = subprocess.run(
            [
                str(tool),
                "-d",
                str(metadata / "system"),
                str(vendor),
            ],
            cwd=root,
            env={
                "PATH": "/usr/bin:/bin",
                "LC_ALL": "C",
                "TZ": "UTC",
            },
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=True,
        )

        require(
            not result.stderr.strip(),
            "Native mkbootfs emitted diagnostics: "
            + result.stderr.decode(errors="replace"),
        )

        records = read_entries(result.stdout)

        for name, expected in vendor_inventory.items():
            require(
                name in records,
                f"Native archive missing resource: {name}",
            )

            require(
                digest(records[name][1]) == expected,
                f"Native archive payload mismatch: {name}",
            )

        for name, expected in metadata_inventory.items():
            require(
                digest((metadata / name).read_bytes()) == expected,
                f"Metadata changed during packaging: {name}",
            )

        verify_host_tool(evidence)

        report = {
            "mkbootfs_sha256": digest(tool.read_bytes()),
            "metadata_inputs": metadata_inventory,
            "vendor_inputs": vendor_inventory,
            "vendor_cpio_sha256": digest(result.stdout),
        }

        return result.stdout, report



def resolve_verified_elf(evidence):
    def load(name):
        relative = PRODUCT + "vendor_ramdisk/" + name

        source = verified_artifact(evidence, relative)

        payload = source.read_bytes()

        evidence.require_artifact(relative)

        return payload

    return resolve_closure(load)


def verify_packaged_elf(compressed, expected):
    entries = read_entries(gzip.decompress(compressed))

    prefix = "first_stage_ramdisk/"

    actual_libraries = {
        name[len(prefix):]
        for name in entries
        if name.startswith(prefix + "system/lib64/")
    }

    require(
        actual_libraries == set(expected["libraries"]),
        "Packaged library inventory differs from ELF closure",
    )

    def load(name):
        destination = prefix + name

        require(
            destination in entries,
            f"Missing packaged ELF: {name}",
        )

        return entries[destination][1]

    actual = resolve_closure(load)

    require(
        actual == expected,
        "Packaged ELF closure differs from verified inputs",
    )

    return actual


def package_candidate(evidence, policy):
    closure = resolve_verified_elf(evidence)
    approved = REQUIRED_VENDOR | set(closure["libraries"])

    generic_image = verified_artifact(
        evidence,
        PRODUCT + "ramdisk.img",
    )

    generic, compression = decode_image(generic_image)

    entries = read_entries(generic)

    required_generic = (
        "init",
        "boot28-debug-enable",
        "system/bin/snapuserd_ramdisk",
        "system/bin/toolbox_ramdisk",
        "system/etc/init/snapuserd.rc",
        "system/etc/ramdisk/build.prop",
    )

    for name in required_generic:
        source = verified_artifact(
            evidence,
            PRODUCT + "ramdisk/" + name,
        )

        require(
            name in entries
            and entries[name][1] == source.read_bytes(),
            f"Generic ramdisk payload mismatch: {name}",
        )

    vendor, report = package_vendor(
        evidence, policy, approved
    )

    generic, added_directories = complete_efi_structure(generic)

    merged = merge_efi_archives(
        generic,
        vendor,
        approved,
    )

    compressed = compress_efi_archive(merged)

    verified_closure = verify_packaged_elf(
        compressed, closure
    )

    evidence.require_artifact(PRODUCT + "ramdisk.img")

    report.update({
        "format": "BOOT28-ENG-EFI-packaging-candidate-v1",
        "lunch_target": "gb01_ps4-cp2a-eng",
        "generic_ramdisk_sha256": digest(
            generic_image.read_bytes()
        ),
        "generic_compression": compression,
        "merged_cpio_sha256": digest(merged),
        "initramfs_sha256": digest(compressed),
        "initramfs_size_bytes": len(compressed),
        "archive_roundtrip_verified": True,
        "elf_closure_verified": True,
        "elf_closure_scope": "structural-DT_NEEDED-only",
        "elf_closure": verified_closure,
        "symbol_resolution_verified": False,
        "isa_compatibility_verified": False,
        "generic_metadata_isolation_verified": False,
        "runtime_verified": False,
        "deployment_accepted": False,
        "physical_storage_written": False,
    })

    if added_directories:
        report["generic_structural_directories_added"] = added_directories
        report["generic_reconciled_cpio_sha256"] = digest(generic)

    return compressed, report


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument("--aosp-out", type=Path, required=True)
    parser.add_argument("--build-evidence", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)


    args = parser.parse_args()

    policy_path = (
        REPO / "docs/BOOT28/ps4-eng-efi-fs-config.json"
    )

    policy = load_policy(policy_path)

    evidence = EngEvidence(
        args.aosp_out,
        args.build_evidence,
    )

    compressed, report = package_candidate(
        evidence,
        policy,
    )

    report["metadata_policy_sha256"] = digest(
        policy_path.read_bytes()
    )

    args.output.mkdir(parents=False, exist_ok=False)

    image = args.output / "initramfs.unverified.cpio.gz"

    with image.open("xb") as stream:
        stream.write(compressed)

    with (args.output / "efi-candidate.json").open("x") as stream:
        json.dump(report, stream, indent=2, sort_keys=True)
        stream.write("\n")

    print("CREATED:", image)
    print("PASS: Native EFI archive packaging")
    print("PASS: Structural ELF dependency closure")
    print("PENDING: Symbol and runtime compatibility")
    print("NOT ACCEPTED FOR DEPLOYMENT")


if __name__ == "__main__":
    main()
