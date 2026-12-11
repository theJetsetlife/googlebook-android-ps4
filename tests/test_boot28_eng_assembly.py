"""Strict ENG assembly acceptance tests."""

import sys as _sys
from pathlib import Path as _Path
for _dir in (_Path(__file__).resolve().parents[1] / "scripts", _Path(__file__).resolve().parent):
    if str(_dir) not in _sys.path:
        _sys.path.insert(0, str(_dir))
import json
import unittest
import test_boot28_eng_bundle as fixtures

from boot28_eng_provenance import (
    EngEvidence,
    EvidenceError,
    REQUIRED_CONFIGURATION,
    LUNCH_TARGET,
    sha256,
)

from boot28_eng_assembly import (
    REQUIRED_EVIDENCE,
    verify_candidate,
)


class EngAssemblyTests(unittest.TestCase):

    def setUp(self):
        fixture = fixtures.EngBundleTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()

        self.root = fixture.root
        self.out = fixture.out
        self.record = fixture.record
        self.relative = "target/product/ps4/system_ext/etc/build.prop"
        self.prop = self.out / self.relative

        self.prop.parent.mkdir(parents=True, exist_ok=True)
        self.prop.write_bytes(b"ro.system_ext.build.type=eng\n")

        with (self.record / "artifact-sha256.txt").open("a") as stream:
            stream.write(f"{sha256(self.prop)}  {self.relative}\n")

        self.evidence = EngEvidence(self.out, self.record)

        self.image = self.root / "system_ext.img"
        self.image.write_bytes(b"synthetic partition image")

        self.report_path = self.root / "system-ext-candidate.json"

        self.report = {
            "format": "BOOT28-Ruby-system-ext-development-candidate",
            "system_ext_image": str(self.image),
            "system_ext_image_sha256": sha256(self.image),
            "partition_size_bytes": self.image.stat().st_size,
            "physical_storage_written": False,
            "erofs_metadata_roundtrip": "passed",
            "avb_footer_verification": "passed",
            "merged_system_ext_properties": {
                "properties": {
                    "ro.system_ext.build.type": "eng",
                },
            },
            "eng_provenance": {
                "partition": "system_ext",
                "build_variant": "eng",
                "lunch_target": LUNCH_TARGET,
                "configuration": REQUIRED_CONFIGURATION.copy(),
                "out_dir": str(self.out),
                "evidence_dir": str(self.record),
                "compiled_artifact_fallback_allowed": False,
                "evidence_sha256": {
                    name: sha256(self.record / name)
                    for name in REQUIRED_EVIDENCE
                },
                "verified_inputs": {
                    "system_ext_build_prop": {
                        "source_out_path": self.relative,
                        "sha256": sha256(self.prop),
                    },
                },
            },
        }

        self.write_report()

    def write_report(self):
        self.report_path.write_text(json.dumps(self.report))

    def verify(self):
        return verify_candidate(
            "system_ext",
            self.image,
            self.report_path,
            self.evidence,
        )

    def reject(self):
        self.write_report()

        with self.assertRaises(EvidenceError):
            self.verify()

    def test_valid_candidate(self):
        result = self.verify()
        self.assertEqual(result["build_variant"], "eng")

    def test_modified_image_rejected(self):
        self.image.write_bytes(b"modified")
        self.reject()

    def test_missing_provenance_rejected(self):
        del self.report["eng_provenance"]
        self.reject()

    def test_non_eng_candidate_rejected(self):
        self.report["eng_provenance"]["build_variant"] = "userdebug"
        self.reject()

    def test_missing_compiled_input_rejected(self):
        self.report["eng_provenance"]["verified_inputs"] = {}
        self.reject()

    def test_modified_evidence_rejected(self):
        (self.record / "build.log").write_text("modified")
        self.reject()

    def test_different_build_record_rejected(self):
        self.report["eng_provenance"]["evidence_dir"] = "/tmp/other-build"
        self.reject()

    def test_fallback_rejected(self):
        self.report["eng_provenance"]["compiled_artifact_fallback_allowed"] = True
        self.reject()

    def test_non_eng_partition_properties_rejected(self):
        self.report["merged_system_ext_properties"]["properties"]["ro.system_ext.build.type"] = "user"
        self.reject()

    def test_missing_avb_acceptance_rejected(self):
        del self.report["avb_footer_verification"]
        self.reject()

    def test_missing_roundtrip_acceptance_rejected(self):
        del self.report["erofs_metadata_roundtrip"]
        self.reject()

    def test_modified_compiled_artifact_rejected(self):
        self.prop.write_bytes(b"modified")
        self.reject()


if __name__ == "__main__":
    unittest.main()
