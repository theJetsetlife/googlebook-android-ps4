
import sys as _sys
from pathlib import Path as _Path
for _dir in (_Path(__file__).resolve().parents[1] / "scripts", _Path(__file__).resolve().parent):
    if str(_dir) not in _sys.path:
        _sys.path.insert(0, str(_dir))
import tempfile
import unittest

from pathlib import Path
from types import SimpleNamespace

from boot28_eng_apex_integration import (
    ADB_SOURCE, ADB_DESTINATION, EvidenceError,
    signed_mode, legacy_policy, rewrite_system_command,
)


class TestEngApexIntegration(unittest.TestCase):
    def test_legacy_mode_detection(self):
        with tempfile.TemporaryDirectory() as directory:
            evidence = SimpleNamespace(
                evidence_dir=Path(directory)
            )

            self.assertFalse(signed_mode(evidence))

    def test_strict_mode_detection(self):
        with tempfile.TemporaryDirectory() as directory:
            evidence = SimpleNamespace(
                evidence_dir=Path(directory)
            )

            (
                evidence.evidence_dir
                / "signing-toolchain-sha256.txt"
            ).touch()

            self.assertTrue(signed_mode(evidence))

    def test_signed_command_rewrite(self):
        command = [
            "builder",
            "--runtime-apex", "/out/runtime.apex",
            "--replace-file", ADB_SOURCE + "=/out/adbd.capex",
        ]

        result = rewrite_system_command(
            command, "/evidence"
        )

        self.assertEqual(
            result[2],
            "/evidence/signed-apex/com.android.runtime.apex",
        )

        self.assertEqual(
            result[4],
            ADB_DESTINATION
            + "=/evidence/signed-apex/com.android.adbd.apex",
        )

        self.assertEqual(command[2], "/out/runtime.apex")

    def test_reject_adbd_addition(self):
        with self.assertRaises(EvidenceError):
            rewrite_system_command([
                "builder",
                "--runtime-apex", "/out/runtime.apex",
                "--add-file", ADB_SOURCE + "=/out/adbd.capex",
            ], "/evidence")

    def test_component_policy_conversion(self):
        policy = {
            "format": "BOOT28-ENG-component-policy-v2",
            "system_files": {
                ADB_DESTINATION: {"operation": "replace"},
            },
        }

        result = legacy_policy(policy)

        self.assertIn(ADB_SOURCE, result["system_files"])
        self.assertNotIn(ADB_DESTINATION, result["system_files"])
        self.assertIn(ADB_DESTINATION, policy["system_files"])

    def test_duplicate_policy_rejected(self):
        policy = {
            "format": "BOOT28-ENG-component-policy-v2",
            "system_files": {
                ADB_DESTINATION: {"operation": "replace"},
                ADB_SOURCE: {"operation": "add"},
            },
        }

        with self.assertRaises(EvidenceError):
            legacy_policy(policy)


if __name__ == "__main__":
    unittest.main()
