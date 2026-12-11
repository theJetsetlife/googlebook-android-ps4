
import sys as _sys
from pathlib import Path as _Path
for _dir in (_Path(__file__).resolve().parents[1] / "scripts", _Path(__file__).resolve().parent):
    if str(_dir) not in _sys.path:
        _sys.path.insert(0, str(_dir))
import copy
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import boot28_eng_final_assembly as final


class FinalAssemblyTests(unittest.TestCase):

    def setUp(self):
        self.expected = {
            "build_variant": "eng",
            "flags": 0,
            "descriptor_contents_verified": True,
            "physical_storage_written": False,
            "eng_provenance": {
                "build_variant": "eng",
            },
        }

    def validate(self, report):
        final.validate_report_binding(
            report,
            self.expected,
        )

    def test_valid_report(self):
        self.validate(copy.deepcopy(self.expected))

    def test_missing_report_field(self):
        report = copy.deepcopy(self.expected)
        del report["flags"]

        with self.assertRaises(ValueError):
            self.validate(report)

    def test_userdebug_report_rejected(self):
        report = copy.deepcopy(self.expected)
        report["build_variant"] = "userdebug"

        with self.assertRaises(ValueError):
            self.validate(report)

    def test_boolean_integer_confusion_rejected(self):
        report = copy.deepcopy(self.expected)
        report["flags"] = False

        with self.assertRaises(ValueError):
            self.validate(report)

    def test_changed_signing_provenance_rejected(self):
        report = copy.deepcopy(self.expected)
        report["eng_provenance"]["build_variant"] = "user"

        with self.assertRaises(ValueError):
            self.validate(report)

    def test_incomplete_retained_images_rejected(self):
        with self.assertRaises(ValueError):
            final.retained_image_hashes(
                [],
                {"boot"},
            )

    def test_duplicate_retained_images_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            image = Path(temporary) / "boot.img"
            image.write_bytes(b"retained")

            with self.assertRaises(ValueError):
                final.retained_image_hashes(
                    [
                        "boot=" + str(image),
                        "boot=" + str(image),
                    ],
                    {"boot"},
                )

    def test_all_seven_candidates_required(self):
        accepted = {
            name: {
                "partition": name,
                "evidence_dir": "/eng/evidence",
            }
            for name in (
                *final.LOGICAL_PARTITIONS,
                "GBVENDOR",
            )
        }

        signing = {
            "evidence_dir": "/eng/evidence",
            "partitions": {
                name: accepted[name]
                for name in final.LOGICAL_PARTITIONS
            },
        }

        signing["partitions"]["init_boot"] = {
            "partition": "init_boot",
        }

        with (
            patch.object(
                final,
                "verify_assembly_inputs",
                return_value=accepted,
            ),
            patch.object(
                final,
                "verify_signing_inputs",
                return_value=signing,
            ),
            patch.object(
                final,
                "verify_vbmeta_candidate",
                return_value={"partition": "vbmeta"},
            ),
        ):
            result = final.verify_complete_assembly_inputs(
                SimpleNamespace()
            )

        self.assertEqual(len(result), 7)

        self.assertIn("init_boot", result)
        self.assertIn("vbmeta", result)

    def test_signing_and_assembly_mismatch_rejected(self):
        accepted = {
            name: {
                "partition": name,
                "evidence_dir": "/eng/evidence",
            }
            for name in (
                *final.LOGICAL_PARTITIONS,
                "GBVENDOR",
            )
        }

        signing = {
            "evidence_dir": "/eng/evidence",
            "partitions": copy.deepcopy(accepted),
        }

        signing["partitions"]["system"][
            "evidence_dir"
        ] = "/other/evidence"

        with (
            patch.object(
                final,
                "verify_assembly_inputs",
                return_value=accepted,
            ),
            patch.object(
                final,
                "verify_signing_inputs",
                return_value=signing,
            ),
        ):
            with self.assertRaises(ValueError):
                final.verify_complete_assembly_inputs(
                    SimpleNamespace()
                )


if __name__ == "__main__":
    unittest.main()
