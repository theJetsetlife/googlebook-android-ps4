"""Synthetic evidence tests; these do not represent an Android build."""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1] / "scripts")
)

from boot28_eng_provenance import (
    EngEvidence,
    EvidenceError,
    REQUIRED_CONFIGURATION,
    sha256,
)
from boot28_eng_k04 import PATHS as K04_PATHS


class EngProvenanceTests(unittest.TestCase):

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)

        self.out = Path(self.temporary.name).resolve()
        self.record = self.out / "boot28-build-evidence/test"
        self.record.mkdir(parents=True)

        self.relative = "target/product/ps4/system/bin/init"
        self.artifact = self.out / self.relative
        self.artifact.parent.mkdir(parents=True)
        self.artifact.write_bytes(b"synthetic-test-artifact")

        self.write_configuration(REQUIRED_CONFIGURATION)

        manifest = self.record / "resolved-manifest.xml"
        manifest.write_text("<manifest/>")

        self.write(
            "build-environment.txt",
            f"out_dir={self.out}\n"
            f"resolved_manifest_sha256={sha256(manifest)}\n",
        )

        self.write(
            "build-summary.txt",
            "build_status=0\n"
            f"artifact_sha256={self.record / chr(97)}"
            "rtifact-sha256.txt\n",
        )

        records = [f"{sha256(self.artifact)}  {self.relative}\n"]
        for relative in sorted(K04_PATHS):
            path = self.out / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(("synthetic-test-artifact:" + relative).encode())
            records.append(f"{sha256(path)}  {relative}\n")
        self.write("artifact-sha256.txt", "".join(records))

        self.write("source-parity.json", "{}\n")
        self.write("source-input-check.txt", "OK\n")
        self.write("build.log", "Synthetic test fixture\n")

    def write(self, name, contents):
        (self.record / name).write_text(contents)

    def write_configuration(self, configuration):
        self.write(
            "product-build-configuration.txt",
            "".join(
                f"{key}={value}\n"
                for key, value in configuration.items()
            ),
        )

    def evidence(self):
        return EngEvidence(self.out, self.record)

    def test_valid_eng_artifact(self):
        self.assertEqual(
            self.evidence().require_artifact(self.relative),
            self.artifact,
        )

    def test_non_eng_variants_rejected(self):
        for variant in ("user", "userdebug"):
            with self.subTest(variant=variant):
                configuration = dict(REQUIRED_CONFIGURATION)
                configuration["TARGET_BUILD_VARIANT"] = variant
                self.write_configuration(configuration)

                with self.assertRaises(EvidenceError):
                    self.evidence()

    def test_wrong_architecture_rejected(self):
        configuration = dict(REQUIRED_CONFIGURATION)
        configuration["TARGET_ARCH_VARIANT"] = "x86_64"
        self.write_configuration(configuration)

        with self.assertRaises(EvidenceError):
            self.evidence()

    def test_wrong_target_release_rejected(self):
        configuration = dict(REQUIRED_CONFIGURATION)
        configuration["TARGET_RELEASE"] = "ap1a"
        self.write_configuration(configuration)

        with self.assertRaises(EvidenceError):
            self.evidence()

    def test_missing_target_release_rejected(self):
        configuration = dict(REQUIRED_CONFIGURATION)
        del configuration["TARGET_RELEASE"]
        self.write_configuration(configuration)

        with self.assertRaises(EvidenceError):
            self.evidence()

    def test_modified_artifact_rejected(self):
        self.artifact.write_bytes(b"modified")

        with self.assertRaises(EvidenceError):
            self.evidence().require_artifact(self.relative)

    def test_unrecorded_artifact_rejected(self):
        with self.assertRaises(EvidenceError):
            self.evidence().require_artifact(
                "target/product/ps4/system/bin/adbd"
            )

    def test_missing_primary_k04_artifact_rejected(self):
        inventory = self.record / "artifact-sha256.txt"
        inventory.write_text("".join(
            line for line in inventory.read_text().splitlines(keepends=True)
            if line.split(None, 1)[1].strip() not in K04_PATHS
        ))

        with self.assertRaises(EvidenceError):
            self.evidence()

    def test_failed_build_rejected(self):
        self.write("build-summary.txt", "build_status=1\n")

        with self.assertRaises(EvidenceError):
            self.evidence()

    def test_missing_build_log_rejected(self):
        (self.record / "build.log").unlink()

        with self.assertRaises(EvidenceError):
            self.evidence()

    def test_modified_source_manifest_rejected(self):
        self.write("resolved-manifest.xml", "<modified/>")

        with self.assertRaises(EvidenceError):
            self.evidence()

    def test_symlink_artifact_rejected(self):
        alternate = self.artifact.with_name("alternate")
        self.artifact.rename(alternate)
        self.artifact.symlink_to(alternate)

        with self.assertRaises(EvidenceError):
            self.evidence().require_artifact(self.relative)

    def test_external_source_rejected(self):
        with self.assertRaises(EvidenceError):
            self.evidence().require_source("/tmp/old-binary")

    def test_duplicate_hash_record_rejected(self):
        inventory = self.record / "artifact-sha256.txt"
        self.write(
            inventory.name,
            inventory.read_text() * 2,
        )

        with self.assertRaises(EvidenceError):
            self.evidence()


if __name__ == "__main__":
    unittest.main()
