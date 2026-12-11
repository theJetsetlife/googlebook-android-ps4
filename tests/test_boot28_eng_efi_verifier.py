
import sys as _sys
from pathlib import Path as _Path
for _dir in (_Path(__file__).resolve().parents[1] / "scripts", _Path(__file__).resolve().parent):
    if str(_dir) not in _sys.path:
        _sys.path.insert(0, str(_dir))
import copy
import importlib.util
import unittest
from pathlib import Path

import boot28_eng_efi_packager

module_path = (
    Path(boot28_eng_efi_packager.__file__).parent
    / "verify-boot28-eng-efi.py"
)

spec = importlib.util.spec_from_file_location(
    "efi_verifier",
    module_path,
)

verifier = importlib.util.module_from_spec(spec)
spec.loader.exec_module(verifier)


class EfiVerifierTests(unittest.TestCase):

    def setUp(self):
        self.image = b"synthetic archive"

        self.pool = {
            "system/lib64/libc.so": "synthetic source",
        }

        self.report = {
            "format": "BOOT28-ENG-EFI-packaging-candidate-v1",
            "lunch_target": "gb01_ps4-cp2a-eng",
            "initramfs_sha256": verifier.digest(self.image),
            "initramfs_size_bytes": len(self.image),
            "archive_roundtrip_verified": True,
            "elf_closure_verified": True,
            "elf_closure_scope": "structural-DT_NEEDED-only",
            "elf_closure": {
                "libraries": ["system/lib64/libc.so"],
            },
            "symbol_resolution_verified": False,
            "isa_compatibility_verified": False,
            "generic_metadata_isolation_verified": False,
            "runtime_verified": False,
            "deployment_accepted": False,
            "physical_storage_written": False,
        }

        self.expected = copy.deepcopy(self.report)

    def verify(self, reproduced=None):
        return verifier.verify_reproduction(
            self.image,
            self.report,
            self.image if reproduced is None else reproduced,
            self.expected,
            self.pool,
        )

    def test_identical_reproduction(self):
        result = self.verify()

        self.assertTrue(result["byte_identical_reproduction"])
        self.assertFalse(result["deployment_accepted"])

    def test_archive_difference(self):
        with self.assertRaises(ValueError):
            self.verify(b"different")

    def test_report_difference(self):
        self.report["runtime_verified"] = True

        with self.assertRaises(ValueError):
            self.verify()

    def test_library_outside_pool(self):
        self.pool.clear()

        with self.assertRaises(ValueError):
            self.verify()

    def test_false_deployment_claim(self):
        self.report["deployment_accepted"] = True
        self.expected["deployment_accepted"] = True

        with self.assertRaises(ValueError):
            self.verify()

    def test_false_symbol_claim(self):
        self.report["symbol_resolution_verified"] = True
        self.expected["symbol_resolution_verified"] = True

        with self.assertRaises(ValueError):
            self.verify()

    def test_missing_structural_verification(self):
        self.report["elf_closure_verified"] = False
        self.expected["elf_closure_verified"] = False

        with self.assertRaises(ValueError):
            self.verify()

    def test_incorrect_checksum(self):
        self.report["initramfs_sha256"] = "0" * 64
        self.expected["initramfs_sha256"] = "0" * 64

        with self.assertRaises(ValueError):
            self.verify()

    def test_non_eng_candidate(self):
        self.report["lunch_target"] = "gb01_ps4-cp2a-userdebug"
        self.expected["lunch_target"] = self.report["lunch_target"]

        with self.assertRaises(ValueError):
            self.verify()


if __name__ == "__main__":
    unittest.main()
