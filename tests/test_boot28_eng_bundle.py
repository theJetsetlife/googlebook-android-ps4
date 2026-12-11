"""Synthetic ENG exporter and bundle verification tests."""

import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from boot28_eng_provenance import (
    EngEvidence,
    EvidenceError,
    REQUIRED_CONFIGURATION,
    sha256,
)

from boot28_eng_bundle import (
    ARTIFACTS,
    SYMLINKS,
    EVIDENCE_PATH,
    verify_bundle,
)

spec = importlib.util.spec_from_file_location(
    "eng_exporter",
    ROOT / "scripts/export-boot28-compiled-artifacts.py",
)

EXPORTER = importlib.util.module_from_spec(spec)
spec.loader.exec_module(EXPORTER)


class EngBundleTests(unittest.TestCase):

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)

        self.root = Path(temporary.name).resolve()
        self.out = self.root / "aosp-out-eng"
        self.record = self.out / "boot28-build-evidence/test"
        self.output = self.root / "exported-eng-bundle"

        self.record.mkdir(parents=True)

        hashes = []

        for relative, source_relative in ARTIFACTS.items():
            path = self.out / source_relative
            path.parent.mkdir(parents=True, exist_ok=True)

            path.write_bytes(
                f"SYNTHETIC TEST ARTIFACT: {relative}\n".encode()
            )

            hashes.append(
                f"{sha256(path)}  {source_relative}\n"
            )

        links = {}

        for _, (source_relative, target) in SYMLINKS.items():
            path = self.out / source_relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.symlink_to(target)
            links[source_relative] = target

        self.write(
            "artifact-sha256.txt",
            "".join(hashes),
        )

        self.write(
            "artifact-symlinks.json",
            json.dumps(links),
        )

        self.write(
            "product-build-configuration.txt",
            "".join(
                f"{key}={value}\n"
                for key, value in REQUIRED_CONFIGURATION.items()
            ),
        )

        manifest = self.record / "resolved-manifest.xml"
        manifest.write_text("<manifest/>")

        self.write(
            "build-environment.txt",
            f"out_dir={self.out}\n"
            f"resolved_manifest_sha256={sha256(manifest)}\n",
        )

        inventory = self.record / "artifact-sha256.txt"

        self.write(
            "build-summary.txt",
            f"build_status=0\nartifact_sha256={inventory}\n",
        )

        self.write("source-parity.json", "{}\n")
        self.write("source-input-check.txt", "OK\n")
        self.write("build.log", "Synthetic fixture only\n")

    def write(self, name, contents):
        (self.record / name).write_text(contents)

    def evidence(self):
        return EngEvidence(self.out, self.record)

    def export(self):
        EXPORTER.export_bundle(
            self.evidence(),
            self.output,
        )

    def artifact(self):
        return next(iter(ARTIFACTS))

    def test_valid_complete_bundle(self):
        self.export()

        self.assertEqual(
            verify_bundle(self.output),
            (len(ARTIFACTS), len(SYMLINKS)),
        )

    def test_r01_runtime_libraries_are_in_strict_bundle(self):
        self.assertTrue({
            "system/lib64/libcrypto.so",
            "system/lib64/libssl.so",
            "system/lib64/libz.so",
            "system/lib64/libhwui.so",
        } <= set(ARTIFACTS))

    def test_source_built_platform_binaries_are_in_strict_bundle(self):
        self.assertTrue({
            "system/bin/surfaceflinger",
            "system/bin/cameraserver",
            "system/bin/audioserver",
            "system/lib64/libaudioprocessing.so",
            "system/lib64/libaudioutils.so",
            "system/lib64/libblas.so",
            "system/lib64/libFFTEm.so",
        } <= set(ARTIFACTS))

    def test_k04_storage_outputs_are_in_strict_bundle(self):
        self.assertTrue({
            "system/bin/vold",
            "system/bin/fsck.exfat",
            "system/bin/mkfs.exfat",
        } <= set(ARTIFACTS))

    def test_modified_compiled_input_rejected(self):
        relative = ARTIFACTS[self.artifact()]
        (self.out / relative).write_bytes(b"modified")

        with self.assertRaises(EvidenceError):
            self.export()

        self.assertFalse(self.output.exists())

    def test_missing_compiled_input_rejected(self):
        relative = ARTIFACTS[self.artifact()]
        (self.out / relative).unlink()

        with self.assertRaises(EvidenceError):
            self.export()

        self.assertFalse(self.output.exists())

    def test_missing_symlink_evidence_rejected(self):
        (self.record / "artifact-symlinks.json").unlink()

        with self.assertRaises(EvidenceError):
            self.export()

        self.assertFalse(self.output.exists())

    def test_modified_exported_artifact_rejected(self):
        self.export()

        path = self.output / self.artifact()
        path.write_bytes(b"modified")

        with self.assertRaises(EvidenceError):
            verify_bundle(self.output)

    def test_unexpected_bundle_file_rejected(self):
        self.export()

        (self.output / "unexpected.bin").write_bytes(
            b"unexpected"
        )

        with self.assertRaises(EvidenceError):
            verify_bundle(self.output)

    def test_incomplete_bundle_inventory_rejected(self):
        self.export()

        path = self.output / "artifact-manifest.json"
        manifest = json.loads(path.read_text())

        manifest["compiled_artifacts"].pop()

        path.write_text(json.dumps(manifest))

        with self.assertRaises(EvidenceError):
            verify_bundle(self.output)

    def test_non_eng_report_rejected(self):
        self.export()

        report_path = self.output / EVIDENCE_PATH
        report = json.loads(report_path.read_text())

        report["configuration"]["TARGET_BUILD_VARIANT"] = "user"

        report_path.write_text(json.dumps(report))

        manifest_path = self.output / "artifact-manifest.json"
        manifest = json.loads(manifest_path.read_text())

        manifest["build_evidence_sha256"] = sha256(report_path)
        manifest_path.write_text(json.dumps(manifest))

        with self.assertRaises(EvidenceError):
            verify_bundle(self.output)

    def test_modified_symlink_rejected(self):
        self.export()

        relative = next(iter(SYMLINKS))
        path = self.output / relative

        path.unlink()
        path.symlink_to("invalid-target")

        with self.assertRaises(EvidenceError):
            verify_bundle(self.output)

    def test_existing_output_not_overwritten(self):
        self.output.mkdir()
        marker = self.output / "preserve.txt"
        marker.write_text("preserve")

        with self.assertRaises(EvidenceError):
            self.export()

        self.assertEqual(marker.read_text(), "preserve")


if __name__ == "__main__":
    unittest.main()
