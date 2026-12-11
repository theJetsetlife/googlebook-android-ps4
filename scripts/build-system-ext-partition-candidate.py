#!/usr/bin/env python3
"""Rebuild Ruby system_ext with verified PS4 ENG compilation inputs."""

import argparse
import importlib.util
import json
import os
import re
import shutil
import sys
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

SCRIPT_DIR = Path(__file__).resolve().parent

SPEC = importlib.util.spec_from_file_location(
    "boot28_system_ext_helpers",
    SCRIPT_DIR / "build-product-partition-candidate.py",
)

HELPERS = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = HELPERS
SPEC.loader.exec_module(HELPERS)

PREFIX = "target/product/ps4/"

PROPERTY_PATHS = {
    "etc/build.prop",
    "build.prop",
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


def compiled_paths(relative):
    return {
        PREFIX + "system_ext/" + relative,
        PREFIX + "system/system_ext/" + relative,
    }


def parse_properties(data):
    properties = {}

    for line in data.decode("utf-8").splitlines():
        line = line.strip()

        if not line or line.startswith("#") or "=" not in line:
            continue

        key, value = map(str.strip, line.split("=", 1))

        if key not in (
            "ro.system_ext.build.type",
            "ro.build.type",
        ):
            continue

        if key in properties:
            raise EvidenceError(
                f"Duplicate system_ext property: {key}"
            )

        properties[key] = value

    return properties


def validate_eng_properties(data):
    properties = parse_properties(data)

    if properties.get("ro.system_ext.build.type") != "eng":
        raise EvidenceError(
            "Compiled system_ext build type must be ENG"
        )

    if properties.get("ro.build.type", "eng") != "eng":
        raise EvidenceError(
            "Conflicting global system_ext build type"
        )

    return properties


def merge_eng_properties(original, compiled):
    validate_eng_properties(compiled)

    existing = parse_properties(original)

    merged = HELPERS.merge_property(
        original,
        "ro.system_ext.build.type",
        "eng",
    )

    if "ro.build.type" in existing:
        merged = HELPERS.merge_property(
            merged,
            "ro.build.type",
            "eng",
        )

    validate_eng_properties(merged)

    return merged


def verify_inputs(args):
    evidence = EngEvidence(
        args.aosp_out,
        args.build_evidence,
    )

    prop = evidence.require_source(
        args.system_ext_build_prop
    )

    prop_relative = prop.relative_to(
        evidence.out_dir
    ).as_posix()

    allowed = set()

    for relative in PROPERTY_PATHS:
        allowed.update(compiled_paths(relative))

    if prop_relative not in allowed:
        raise EvidenceError(
            "Incorrect compiled system_ext property source"
        )

    properties = validate_eng_properties(
        prop.read_bytes()
    )

    inputs = {
        "system_ext_build_prop": {
            "source_out_path": prop_relative,
            "sha256": evidence.artifacts[prop_relative],
        }
    }

    for item in args.replacement:
        if "=" not in item:
            raise EvidenceError(
                f"Malformed system_ext replacement: {item}"
            )

        destination, source = item.split("=", 1)

        destination = destination.removeprefix(
            "system_ext/"
        )

        safe_relative(destination)

        if destination in PROPERTY_PATHS:
            raise EvidenceError(
                "Use --system-ext-build-prop for properties"
            )

        if destination in inputs:
            raise EvidenceError(
                f"Duplicate system_ext destination: {destination}"
            )

        path = evidence.require_source(source)

        relative = path.relative_to(
            evidence.out_dir
        ).as_posix()

        if relative not in compiled_paths(destination):
            raise EvidenceError(
                f"Incorrect compiled source: {destination}"
            )

        inputs[destination] = {
            "source_out_path": relative,
            "sha256": evidence.artifacts[relative],
        }

    return {
        "partition": "system_ext",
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


def parse_avb_info(text):
    def required(pattern):
        match = re.search(pattern, text, re.MULTILINE)

        if match is None:
            raise EvidenceError(
                f"Missing system_ext AVB field: {pattern}"
            )

        return match.group(1)

    name = required(
        r"^\s*Partition Name:\s+(\S+)\s*$"
    )

    if name != "system_ext":
        raise EvidenceError(
            f"Incorrect AVB partition: {name}"
        )

    algorithm = required(
        r"^\s*Hash Algorithm:\s+(\S+)\s*$"
    )

    if algorithm != "sha256":
        raise EvidenceError(
            "Unsupported system_ext hash algorithm"
        )

    properties = re.findall(
        r"^\s*Prop: ([^ ]+) -> \x27([^\x27]*)\x27\s*$",
        text,
        re.MULTILINE,
    )

    if len(dict(properties)) != len(properties):
        raise EvidenceError("Duplicate AVB properties")

    return {
        "partition_size": int(required(
            r"^Image size:\s+(\d+) bytes$"
        )),
        "hash_algorithm": algorithm,
        "salt": required(
            r"^\s*Salt:\s+([0-9a-f]+)\s*$"
        ),
        "fec_num_roots": int(required(
            r"^\s*FEC num roots:\s+(\d+)\s*$"
        )),
        "properties": properties,
    }


def main():
    parser = argparse.ArgumentParser(
        description=__doc__
    )

    parser.add_argument(
        "--source-system-ext-image",
        type=Path,
        required=True,
    )

    parser.add_argument(
        "--system-ext-build-prop",
        type=Path,
        required=True,
    )

    parser.add_argument(
        "--replacement",
        action="append",
        default=[],
        metavar="SYSTEM_EXT_PATH=COMPILED_SOURCE",
    )

    for option in (
        "--aosp-out",
        "--build-evidence",
        "--output",
        "--avbtool",
        "--fec",
    ):
        parser.add_argument(
            option,
            type=Path,
            required=True,
        )

    parser.add_argument(
        "--fsck-erofs",
        default="fsck.erofs",
    )

    parser.add_argument(
        "--mkfs-erofs",
        default="mkfs.erofs",
    )

    parser.add_argument(
        "--allow-fakeroot",
        action="store_true",
    )

    args = parser.parse_args()

    # Validate all compiled inputs before creating an output.

    provenance = verify_inputs(args)

    if os.geteuid() != 0 and not (
        args.allow_fakeroot
        and os.environ.get("FAKEROOTKEY")
    ):
        raise EvidenceError(
            "Root or explicitly enabled fakeroot is required"
        )

    source = args.source_system_ext_image.resolve(
        strict=True
    )

    if not source.is_file():
        raise EvidenceError("Invalid source system_ext image")

    source_hash = sha256(source)

    avbtool = args.avbtool.resolve(strict=True)
    fec = args.fec.resolve(strict=True)

    avb = parse_avb_info(
        HELPERS.run(
            [
                "python3", avbtool,
                "info_image", "--image", source,
            ],
            capture=True,
        ).stdout
    )

    if source.stat().st_size != avb["partition_size"]:
        raise EvidenceError(
            "Source partition size mismatch"
        )

    info = HELPERS.run(
        ["dump.erofs", "-s", source],
        capture=True,
    ).stdout

    uuid_match = re.search(
        r"^Filesystem UUID:\s+(\S+)\s*$",
        info,
        re.MULTILINE,
    )

    if uuid_match is None:
        raise EvidenceError(
            "Missing source EROFS filesystem UUID"
        )

    output = args.output.expanduser().absolute()

    if output.exists() or output.is_symlink():
        raise EvidenceError(
            f"Refusing to overwrite: {output}"
        )

    output.mkdir(parents=True)

    tree = output / "tree"
    tree.mkdir()

    native_labels = HELPERS.host_supports_security_xattrs(
        output
    )

    library = None
    source_sidecar = output / "source-xattrs.bin"
    verify_sidecar = output / "roundtrip-xattrs.bin"

    if not native_labels:
        library = HELPERS.compile_xattr_redirector(output)

    extraction_env = (
        HELPERS.xattr_capture_environment(
            library, source_sidecar
        )
        if library else None
    )

    HELPERS.run(
        [
            args.fsck_erofs,
            "--extract=" + str(tree),
            "--xattrs",
            "--preserve-owner",
            "--preserve-perms",
            "--force",
            source,
        ],
        env=extraction_env,
    )

    captured = (
        HELPERS.read_xattr_sidecar(source_sidecar, tree)
        if library else {}
    )

    candidates = [
        relative
        for relative in sorted(PROPERTY_PATHS)
        if (tree / relative).exists()
        or (tree / relative).is_symlink()
    ]

    if len(candidates) != 1:
        raise EvidenceError(
            f"Ambiguous system_ext property layout: {candidates}"
        )

    property_relative = candidates[0]

    property_path = HELPERS.safe_tree_path(
        tree,
        Path(property_relative),
    )

    if not property_path.is_file() or property_path.is_symlink():
        raise EvidenceError(
            "Source system_ext build.prop is not a regular file"
        )

    merged = merge_eng_properties(
        property_path.read_bytes(),
        args.system_ext_build_prop.read_bytes(),
    )

    from boot28_eng_native_authority import authoritative
    merged = authoritative(
        property_path.read_bytes(),
        args.system_ext_build_prop.read_bytes(),
        'system_ext',
    )
    HELPERS.replace_file(
        property_path,
        merged,
    )

    from boot28_eng_properties import snapshot_properties
    property_record = {
        "avb_property_inputs": snapshot_properties(
            property_path.read_bytes(), "system_ext"
        ),
        "path": property_relative,
        "sha256": sha256(property_path),
        "properties": validate_eng_properties(
            property_path.read_bytes()
        ),
    }

    replacements = []

    out_dir = Path(provenance["out_dir"])

    for relative, record in provenance["verified_inputs"].items():
        if relative == "system_ext_build_prop":
            continue

        destination = HELPERS.safe_tree_path(
            tree,
            Path(relative),
        )

        if not destination.is_file() or destination.is_symlink():
            raise EvidenceError(
                f"Missing existing replacement destination: {relative}"
            )

        compiled = regular_file(
            out_dir,
            record["source_out_path"],
        )

        data = compiled.read_bytes()

        HELPERS.replace_file(destination, data)

        if sha256(destination) != record["sha256"]:
            raise EvidenceError(
                f"Staged artifact hash mismatch: {relative}"
            )

        replacements.append({
            "path": relative,
            **record,
        })

    if sha256(property_path) != property_record["sha256"]:
        raise EvidenceError(
            "System_ext properties changed before packaging"
        )

    before = HELPERS.tree_inventory(tree, captured)

    tar_path = output / "system-ext-root.pax.tar"
    raw_image = output / "system_ext.erofs"

    HELPERS.write_erofs_tar(
        tree,
        tar_path,
        captured,
    )

    HELPERS.run([
        args.mkfs_erofs,
        "--tar=f",
        "-zlz4hc,12",
        "-C65536",
        "-U" + uuid_match.group(1),
        "-T", str(HELPERS.EPOCH),
        "--mkfs-time",
        "--preserve-mtime",
        "-x2",
        "--mount-point=/system_ext",
        raw_image,
        tar_path,
    ])

    HELPERS.run([
        args.fsck_erofs,
        "-p",
        raw_image,
    ])

    roundtrip = output / "roundtrip"

    verify_env = (
        HELPERS.xattr_capture_environment(
            library, verify_sidecar
        )
        if library else None
    )

    HELPERS.run(
        [
            args.fsck_erofs,
            "--extract=" + str(roundtrip),
            "--xattrs",
            "--preserve-owner",
            "--preserve-perms",
            "--force",
            raw_image,
        ],
        env=verify_env,
    )

    verified_xattrs = (
        HELPERS.read_xattr_sidecar(
            verify_sidecar, roundtrip
        )
        if library else {}
    )

    after = HELPERS.tree_inventory(
        roundtrip,
        verified_xattrs,
    )

    if before != after:
        raise EvidenceError(
            "System_ext EROFS metadata round trip failed"
        )

    validate_eng_properties(
        (roundtrip / property_relative).read_bytes()
    )

    image = output / "system_ext.img"

    shutil.copyfile(raw_image, image)

    environment = os.environ.copy()

    environment["PATH"] = (
        str(fec.parent)
        + os.pathsep
        + environment.get("PATH", "")
    )

    command = [
        "python3", avbtool,
        "add_hashtree_footer",
        "--image", image,
        "--partition_name", "system_ext",
        "--partition_size", str(avb["partition_size"]),
        "--hash_algorithm", avb["hash_algorithm"],
        "--salt", avb["salt"],
        "--algorithm", "NONE",
    ]

    if avb["fec_num_roots"] > 0:
        command += [
            "--fec_num_roots",
            str(avb["fec_num_roots"]),
        ]
    else:
        command += ["--do_not_generate_fec"]

    for key, value in avb["properties"]:
        command += ["--prop", f"{key}:{value}"]

    HELPERS.run(command, env=environment)

    if image.stat().st_size != avb["partition_size"]:
        raise EvidenceError(
            "Rebuilt system_ext partition size mismatch"
        )

    HELPERS.run([
        "python3", avbtool,
        "verify_image",
        "--image", image,
    ], env=environment)

    final_avb = parse_avb_info(
        HELPERS.run(
            [
                "python3", avbtool,
                "info_image", "--image", image,
            ],
            capture=True,
        ).stdout
    )

    if final_avb != avb:
        raise EvidenceError(
            "System_ext AVB parameters changed unexpectedly"
        )

    if verify_inputs(args) != provenance:
        raise EvidenceError(
            "ENG compilation inputs changed during construction"
        )

    if sha256(source) != source_hash:
        raise EvidenceError(
            "Source system_ext image changed during construction"
        )

    report = {
        "format": "BOOT28-Ruby-system-ext-development-candidate",
        "partition": "system_ext",
        "eng_provenance": provenance,
        "source_system_ext_image": str(source),
        "source_system_ext_image_sha256": source_hash,
        "system_ext_image": str(image),
        "system_ext_image_sha256": sha256(image),
        "partition_size_bytes": avb["partition_size"],
        "merged_system_ext_properties": property_record,
        "replacements": replacements,
        "erofs_metadata_roundtrip": "passed",
        "avb_footer_verification": "passed",
        "inherited_ruby_files": True,
        "all_inherited_files_compiled_as_eng": False,
        "physical_storage_written": False,
        "runtime_verified": False,
    }

    (output / "system-ext-candidate.json").write_text(
        json.dumps(report, indent=2) + "\n"
    )

    print("PASS: System_ext ENG candidate constructed")
    print("Image:", image)
    print("SHA-256:", report["system_ext_image_sha256"])


if __name__ == "__main__":
    try:
        main()
    except (EvidenceError, OSError, ValueError) as error:
        raise SystemExit(
            f"ENG system_ext rejected: {error}"
        )
