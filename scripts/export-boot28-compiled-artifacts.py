#!/usr/bin/env python3
"""Export only artifacts backed by successful PS4 ENG build evidence."""

import argparse
import json
import shutil
import tempfile
from pathlib import Path

from boot28_eng_provenance import (
    EngEvidence,
    EvidenceError,
    REQUIRED_CONFIGURATION,
    LUNCH_TARGET,
    regular_file,
    sha256,
)

from boot28_eng_bundle import (
    ARTIFACTS,
    SYMLINKS,
    BUNDLE_FORMAT,
    EVIDENCE_PATH,
    verify_bundle,
)

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]


def export_bundle(evidence, output):
    output = Path(output).resolve()

    if output.exists():
        raise EvidenceError(f"Refusing to overwrite bundle: {output}")

    sources = {
        relative: evidence.require_artifact(source_relative)
        for relative, source_relative in ARTIFACTS.items()
    }

    recorded_links = json.loads(
        regular_file(
            evidence.evidence_dir,
            "artifact-symlinks.json",
        ).read_text()
    )

    for relative, (source_relative, target) in SYMLINKS.items():
        source = evidence.out_dir / source_relative

        if recorded_links.get(source_relative) != target:
            raise EvidenceError(f"Missing ENG symlink evidence: {relative}")

        if not source.is_symlink():
            raise EvidenceError(f"Required symlink missing: {source}")

        if source.parent.resolve() != source.parent:
            raise EvidenceError(f"Redirected symlink parent: {source}")

        if source.readlink().as_posix() != target:
            raise EvidenceError(f"Unexpected symlink target: {source}")

        if source.resolve(strict=True) not in sources.values():
            raise EvidenceError(f"Unverified symlink target: {source}")

    output.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(
        prefix=".boot28-eng-export-",
        dir=output.parent,
    ) as temporary:

        staging = Path(temporary) / "bundle"
        staging.mkdir()

        records = []

        for relative, source in sources.items():
            destination = staging / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, destination)

            records.append({
                "path": relative,
                "source_out_path": ARTIFACTS[relative],
                "sha256": sha256(destination),
                "size_bytes": destination.stat().st_size,
            })

        symlinks = []

        for relative, (_, target) in SYMLINKS.items():
            destination = staging / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.symlink_to(target)

            symlinks.append({
                "path": relative,
                "target": target,
            })

        evidence_path = staging / EVIDENCE_PATH
        evidence_path.parent.mkdir(parents=True)

        report = {
            "configuration": {
                key: evidence.configuration[key]
                for key in REQUIRED_CONFIGURATION
            },
            "build_status": 0,
            "artifact_inventory": {
                source_relative: evidence.artifacts[source_relative]
                for source_relative in ARTIFACTS.values()
            },
            "symlink_inventory": {
                source_relative: recorded_links[source_relative]
                for source_relative, _ in SYMLINKS.values()
            },
            "source_evidence_sha256": {
                name: sha256(evidence.evidence_dir / name)
                for name in (
                    "product-build-configuration.txt",
                    "build-environment.txt",
                    "build-summary.txt",
                    "artifact-sha256.txt",
                    "artifact-symlinks.json",
                    "resolved-manifest.xml",
                    "source-parity.json",
                    "source-input-check.txt",
                    "build.log",
                )
            },
        }

        evidence_path.write_text(
            json.dumps(report, indent=2) + "\n"
        )

        manifest = {
            "format": BUNDLE_FORMAT,
            "android_release": "17",
            "api_level": 37,
            "target_product": LUNCH_TARGET,
            "build_variant": "eng",
            "compiled_artifacts": records,
            "compiled_symlinks": symlinks,
            "build_evidence_sha256": sha256(evidence_path),
            "private_keys_included": False,
            "adb_authorization_key_included": False,
            "generated_disk_images_included": False,
        }

        (staging / "artifact-manifest.json").write_text(
            json.dumps(manifest, indent=2) + "\n"
        )

        binaries, links = verify_bundle(staging)

        if output.exists():
            raise EvidenceError("Output appeared during export")

        staging.rename(output)

    print(f"PASS: Exported {binaries} ENG artifacts and {links} symlinks")
    print(f"Bundle: {output}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--aosp-out", type=Path, required=True)
    parser.add_argument("--build-evidence", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    output = args.output.expanduser().resolve()

    if not output.is_relative_to(REPOSITORY_ROOT):
        raise SystemExit("Artifact output must remain inside the repository")

    try:
        evidence = EngEvidence(
            args.aosp_out,
            args.build_evidence,
        )
        export_bundle(evidence, output)

    except (EvidenceError, OSError, ValueError) as error:
        raise SystemExit(f"ENG export rejected: {error}")


if __name__ == "__main__":
    main()
