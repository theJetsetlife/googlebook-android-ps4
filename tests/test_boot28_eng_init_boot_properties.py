
import sys as _sys
from pathlib import Path as _Path
for _dir in (_Path(__file__).resolve().parents[1] / "scripts", _Path(__file__).resolve().parent):
    if str(_dir) not in _sys.path:
        _sys.path.insert(0, str(_dir))
import unittest

import test_boot28_eng_avb_properties as fixtures

from boot28_eng_avb_properties import (
    FIELDS,
    property_key,
    reconcile_properties,
    reconcile_init_boot_properties,
)


class InitBootPropertyTests(unittest.TestCase):

    def setUp(self):
        fixture = fixtures.AvbPropertyTests()
        fixture.setUp()

        self.original = fixture.original
        self.snapshots = fixture.snapshots

        self.footer = {
            property_key("init_boot", field):
            self.original[property_key("init_boot", field)]
            for field in FIELDS
        }

        self.snapshot = self.snapshots["init_boot"]

    def resolve(self):
        return reconcile_init_boot_properties(
            self.footer,
            self.snapshot,
        )

    def test_footer_and_vbmeta_agree(self):
        values, origins = self.resolve()

        top, top_origins = reconcile_properties(
            self.original,
            self.snapshots,
        )

        self.assertEqual(len(values), 3)

        for key, value in values.items():
            self.assertEqual(value, top[key])
            self.assertEqual(
                origins[key],
                top_origins[key],
            )

    def test_original_fingerprint_replaced(self):
        values, _ = self.resolve()

        key = property_key(
            "init_boot",
            "fingerprint",
        )

        self.assertNotEqual(
            values[key],
            self.footer[key],
        )

        self.assertIn(b":eng/", values[key])

    def test_missing_original_property(self):
        del self.footer[
            property_key("init_boot", "security_patch")
        ]

        with self.assertRaises(ValueError):
            self.resolve()

    def test_extra_original_property(self):
        self.footer["unexpected.property"] = b"value"

        with self.assertRaises(ValueError):
            self.resolve()

    def test_missing_native_fingerprint(self):
        del self.snapshot["properties"][
            "ro.bootimage.build.fingerprint"
        ]

        with self.assertRaises(ValueError):
            self.resolve()

    def test_non_eng_native_build(self):
        self.snapshot["properties"][
            "ro.bootimage.build.type"
        ] = "userdebug"

        with self.assertRaises(ValueError):
            self.resolve()


if __name__ == "__main__":
    unittest.main()
