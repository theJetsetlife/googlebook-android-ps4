
import sys as _sys
from pathlib import Path as _Path
for _dir in (_Path(__file__).resolve().parents[1] / "scripts", _Path(__file__).resolve().parent):
    if str(_dir) not in _sys.path:
        _sys.path.insert(0, str(_dir))
import unittest
from types import SimpleNamespace

import test_boot28_eng_vbmeta as fixtures
builder = fixtures.builder

validate = builder["validate_rollback_policy"]


def header(flags=0, index=1339, location=0):
    return SimpleNamespace(
        flags=flags,
        rollback_index=index,
        rollback_index_location=location,
    )


class AvbRollbackTests(unittest.TestCase):

    def test_equal_index_accepted(self):
        validate(header(), 1339)

    def test_increased_index_accepted(self):
        validate(header(), 1340)

    def test_rollback_regression_rejected(self):
        with self.assertRaises(ValueError):
            validate(header(), 1338)

    def test_negative_index_rejected(self):
        with self.assertRaises(ValueError):
            validate(header(), -1)

    def test_index_overflow_rejected(self):
        with self.assertRaises(ValueError):
            validate(header(), 1 << 64)

    def test_boolean_index_rejected(self):
        with self.assertRaises(ValueError):
            validate(header(), True)

    def test_verification_flags_rejected(self):
        with self.assertRaises(ValueError):
            validate(header(flags=2), 1340)

    def test_rollback_location_rejected(self):
        with self.assertRaises(ValueError):
            validate(header(location=1), 1340)

    def test_uint64_upper_boundary(self):
        validate(header(), (1 << 64) - 1)

    def test_retained_descriptor_type_rejected(self):
        fixture = fixtures.VbmetaDescriptorTests()
        fixture.setUp()

        fixture.inventory["boot"]["kind"] = "hashtree"

        with self.assertRaises(ValueError):
            builder["validate_original_inventory"](
                fixture.inventory
            )


if __name__ == "__main__":
    unittest.main()
