
import sys as _sys
from pathlib import Path as _Path
for _dir in (_Path(__file__).resolve().parents[1] / "scripts", _Path(__file__).resolve().parent):
    if str(_dir) not in _sys.path:
        _sys.path.insert(0, str(_dir))
import hashlib
import unittest

from boot28_eng_lp_geometry import (
    EXPECTED,
    EMPTY,
    checked_digest,
    validate_layout,
)


class LogicalGeometryTests(unittest.TestCase):

    def setUp(self):
        self.layout = {
            **EXPECTED,
            **{name: (0, 0) for name in EMPTY},
        }

    def test_valid_geometry(self):
        validate_layout(self.layout)

    def test_missing_partition(self):
        del self.layout["system_b"]

        with self.assertRaises(ValueError):
            validate_layout(self.layout)

    def test_reserved_metadata_overlap(self):
        self.layout["system_a"] = (0, 1133674496)

        with self.assertRaises(ValueError):
            validate_layout(self.layout)

    def test_allocated_b_partition_overlap(self):
        self.layout["system_b"] = EXPECTED["system_a"]

        with self.assertRaises(ValueError):
            validate_layout(self.layout)

    def test_unexpected_b_allocation(self):
        self.layout["vendor_b"] = (20000000, 4096)

        with self.assertRaises(ValueError):
            validate_layout(self.layout)

    def test_out_of_bounds_extent(self):
        self.layout["vendor_dlkm_a"] = (30000000, 18096128)

        with self.assertRaises(ValueError):
            validate_layout(self.layout)

    def test_changed_capacity(self):
        self.layout["system_ext_a"] = (15435776, 4096)

        with self.assertRaises(ValueError):
            validate_layout(self.layout)

    def test_checksum(self):
        payload = bytes(52)
        checksum = hashlib.sha256(payload).digest()

        checked_digest(bytes(8) + checksum + bytes(12), 8)

    def test_corrupt_checksum(self):
        with self.assertRaises(ValueError):
            checked_digest(bytes(52), 8)
