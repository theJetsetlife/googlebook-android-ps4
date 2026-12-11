
import sys as _sys
from pathlib import Path as _Path
for _dir in (_Path(__file__).resolve().parents[1] / "scripts", _Path(__file__).resolve().parent):
    if str(_dir) not in _sys.path:
        _sys.path.insert(0, str(_dir))
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from boot28_eng_assembly_safety import (
    GIB,
    LOGICAL_READBACK,
    storage_budget,
    check_storage,
    validate_mutation_ranges,
)


class AssemblySafetyTests(unittest.TestCase):

    def setUp(self):
        self.binding = {
            "logical": {
                "layout": {
                    "partitions": {
                        name: (2048, 4096)
                        for name in LOGICAL_READBACK
                    },
                },
            },
            "source_partitions": {
                name: {"size": 8192}
                for name in (
                    "boot_a",
                    "vendor_boot_a",
                    "pvmfw_a",
                    "init_boot_a",
                    "vbmeta_a",
                )
            },
        }

    def budget(self):
        return storage_budget(
            20 * GIB,
            12 * GIB,
            1024**2,
            self.binding,
        )

    def test_full_storage_accounting(self):
        budget = self.budget()

        self.assertEqual(
            budget["required_bytes"],
            45 * GIB + 1024**2 + 6 * 4096 + 5 * 8192,
        )

        self.assertFalse(
            budget["reflink_savings_assumed"]
        )

    def test_insufficient_storage_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary) / "candidate"

            with patch(
                "boot28_eng_assembly_safety.shutil.disk_usage",
                return_value=SimpleNamespace(free=12 * GIB),
            ):
                with self.assertRaises(ValueError):
                    check_storage(output, self.budget())

    def test_sufficient_storage_accepted(self):
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary) / "candidate"

            with patch(
                "boot28_eng_assembly_safety.shutil.disk_usage",
                return_value=SimpleNamespace(free=100 * GIB),
            ):
                result = check_storage(
                    output, self.budget()
                )

        self.assertEqual(
            result["available_bytes_at_preflight"],
            100 * GIB,
        )

    def test_valid_mutation_ranges(self):
        result = validate_mutation_ranges(
            [(20, 30), (0, 10)], 100
        )

        self.assertEqual(
            result, [(0, 10), (20, 30)]
        )

    def test_overlap_rejected(self):
        with self.assertRaises(ValueError):
            validate_mutation_ranges(
                [(0, 20), (10, 30)], 100
            )

    def test_out_of_bounds_rejected(self):
        with self.assertRaises(ValueError):
            validate_mutation_ranges(
                [(90, 110)], 100
            )

    def test_empty_range_rejected(self):
        with self.assertRaises(ValueError):
            validate_mutation_ranges(
                [(10, 10)], 100
            )

    def test_negative_range_rejected(self):
        with self.assertRaises(ValueError):
            validate_mutation_ranges(
                [(-1, 10)], 100
            )

    def test_empty_inventory_rejected(self):
        with self.assertRaises(ValueError):
            validate_mutation_ranges([], 100)
