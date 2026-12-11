"""Mandatory ENG provenance for BOOT28 partition construction."""

import json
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

from boot28_eng_apex_integration import (
    LABELS, ADB_DESTINATION, ADB_SOURCE,
    signed_mode, signed_record,
)

from boot28_eng_apex_signing import verify_signed_apexes

PREFIX = "target/product/ps4/"


def verify_partition_inputs(args, partition):
    if getattr(args, "resume", False):
        raise EvidenceError(
            "Resume disabled until provenance-bound resume is implemented"
        )

    evidence = EngEvidence(
        args.aosp_out,
        args.build_evidence,
    )

    inputs = {}
    destinations = set()

    signed = None

    if partition == "system" and signed_mode(evidence):
        signed = verify_signed_apexes(evidence)

        replacements = [
            item.split("=", 1)[0]
            for item in args.replace_file
        ]

        if replacements.count(ADB_DESTINATION) != 1:
            raise EvidenceError(
                "Exactly one signed ADB replacement required"
            )

        for item in args.add_file:
            if item.split("=", 1)[0].startswith("system/apex/"):
                raise EvidenceError(
                    "Additional APEX installation prohibited"
                )

    def record_file(label, source, allowed=None):
        if source is None:
            raise EvidenceError(f"Missing mandatory ENG input: {label}")

        if signed is not None:
            if label in LABELS:
                inputs[label] = signed_record(
                    evidence, signed, label, source
                )
                return Path(source)

            if label.startswith("system/apex/"):
                raise EvidenceError(
                    "Unexpected APEX destination: " + label
                )

        path = evidence.require_source(source)
        relative = path.relative_to(evidence.out_dir).as_posix()

        if allowed is not None:
            expected = {PREFIX + item for item in allowed}

            if relative not in expected:
                raise EvidenceError(
                    f"Incorrect compiled source for {label}: {relative}"
                )

        inputs[label] = {
            "source_out_path": relative,
            "sha256": evidence.artifacts[relative],
        }

        return path

    def reserve_destination(value):
        path = safe_relative(value)

        if path.parts[0] != "system":
            raise EvidenceError(
                f"Invalid system destination: {value}"
            )

        if value in destinations:
            raise EvidenceError(
                f"Duplicate system destination: {value}"
            )

        destinations.add(value)

    if partition == "product":
        record_file(
            "product_build_prop",
            args.product_build_prop,
            (
                "product/etc/build.prop",
                "system/product/etc/build.prop",
            ),
        )

        record_file(
            "adb_keys",
            args.adb_keys,
            (
                "product/etc/security/adb_keys",
                "system/product/etc/security/adb_keys",
            ),
        )

    elif partition == "system":
        record_file(
            "system_build_prop",
            args.system_build_prop,
            ("system/build.prop",),
        )

        destinations.add("system/build.prop")

        required = (
            (
                "runtime_apex",
                args.runtime_apex,
                "system/apex/com.android.runtime.apex",
            ),
            (
                "bootstrap_linker",
                args.bootstrap_linker,
                "system/bin/bootstrap/linker64",
            ),
            (
                "init_binary",
                args.init_binary,
                "system/bin/init",
            ),
        )

        for label, source, destination in required:
            record_file(label, source, (destination,))
            reserve_destination(destination)

        if args.bootstrap_lib_dir is None:
            raise EvidenceError(
                "Compiled ENG bootstrap libraries are mandatory"
            )

        for name in (
            "libc.so",
            "libdl.so",
            "libdl_android.so",
            "libm.so",
        ):
            destination = f"system/lib64/bootstrap/{name}"

            record_file(
                destination,
                args.bootstrap_lib_dir / name,
                (destination,),
            )

            reserve_destination(destination)

        for item in args.replace_file:
            if "=" not in item:
                raise EvidenceError(f"Malformed replacement: {item}")

            destination, source = item.split("=", 1)
            reserve_destination(destination)
            record_file(destination, source)

        from boot28_eng_k04 import NAMES as K04_NAMES
        required_k04 = {
            "system/bin/" + name for name in K04_NAMES
        }

        if not required_k04 <= destinations:
            raise EvidenceError(
                "Native K04 storage binaries must replace the inherited system files"
            )

        for item in args.add_file:
            if "=" not in item:
                raise EvidenceError(f"Malformed addition: {item}")

            destination, metadata = item.split("=", 1)
            fields = metadata.split(",", 4)

            if len(fields) != 5:
                raise EvidenceError(f"Malformed addition: {item}")

            reserve_destination(destination)
            record_file(destination, fields[0])

        if args.add_symlink:
            inventory_path = regular_file(
                evidence.evidence_dir,
                "artifact-symlinks.json",
            )

            inventory = json.loads(inventory_path.read_text())

            for item in args.add_symlink:
                if "=" not in item:
                    raise EvidenceError(f"Malformed symlink: {item}")

                destination, metadata = item.split("=", 1)
                fields = metadata.split(",", 3)

                if len(fields) != 4:
                    raise EvidenceError(f"Malformed symlink: {item}")

                target = fields[0]
                reserve_destination(destination)
                safe_relative(target)

                relative = PREFIX + destination
                source = evidence.out_dir / relative

                if inventory.get(relative) != target:
                    raise EvidenceError(
                        f"Unrecorded ENG symlink: {destination}"
                    )

                if (
                    not source.is_symlink()
                    or source.parent.resolve() != source.parent
                    or source.readlink().as_posix() != target
                ):
                    raise EvidenceError(
                        f"Invalid compiled ENG symlink: {source}"
                    )

                target_file = evidence.require_source(
                    source.resolve(strict=True)
                )

                target_relative = target_file.relative_to(
                    evidence.out_dir
                ).as_posix()

                inputs[destination] = {
                    "source_out_path": relative,
                    "kind": "symlink",
                    "target": target,
                    "target_source_out_path": target_relative,
                    "target_sha256": evidence.artifacts[target_relative],
                }

    else:
        raise EvidenceError(f"Unsupported partition: {partition}")

    evidence_names = [
        "product-build-configuration.txt",
        "build-environment.txt",
        "build-summary.txt",
        "artifact-sha256.txt",
        "resolved-manifest.xml",
        "source-parity.json",
        "source-input-check.txt",
        "build.log",
    ]

    if signed is not None:
        evidence_names.append("signing-toolchain-sha256.txt")
        evidence_names.append("signed-apex/signed-apex.json")

    if getattr(args, "add_symlink", []):
        evidence_names.append("artifact-symlinks.json")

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
            for name in evidence_names
        },

        "verified_inputs": inputs,
        "compiled_artifact_fallback_allowed": False,
    }
