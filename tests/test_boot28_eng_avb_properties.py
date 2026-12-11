
import sys as _sys
from pathlib import Path as _Path
for _dir in (_Path(__file__).resolve().parents[1] / "scripts", _Path(__file__).resolve().parent):
    if str(_dir) not in _sys.path:
        _sys.path.insert(0, str(_dir))
import unittest
from types import SimpleNamespace

from boot28_eng_properties import snapshot_properties

from boot28_eng_avb_properties import (
    CHANGED,
    FIELDS,
    property_key,
    property_inventory,
    reconcile_properties,
)


class PropertyDescriptor:

    def __init__(self, key, value):
        self.key = key
        self.value = value


class HashDescriptor:
    pass


class HashtreeDescriptor:
    pass


MODULE = SimpleNamespace(
    AvbPropertyDescriptor=PropertyDescriptor,
    AvbHashDescriptor=HashDescriptor,
    AvbHashtreeDescriptor=HashtreeDescriptor,
)


class AvbPropertyTests(unittest.TestCase):

    def setUp(self):
        self.original = {}

        self.snapshots = {}

        for partition in CHANGED:
            scope = (
                "bootimage" if partition == "init_boot"
                else partition
            )

            values = {
                "fingerprint": (
                    "Lenovo/ruby/ruby:17/example:user/release-keys"
                ),
                "os_version": "17",
                "security_patch": "2026-09-01",
            }

            for field in FIELDS:
                self.original[
                    property_key(partition, field)
                ] = values[field].encode()

            fingerprint = values["fingerprint"]

            if partition == "init_boot":
                fingerprint = (
                    "Android/gb01_ps4/ps4:17/example:eng/test-keys"
                )

            data = (
                f"ro.{scope}.build.type=eng\n"
                f"ro.{scope}.build.fingerprint={fingerprint}\n"
                f"ro.{scope}.build.version.release=17\n"
                f"ro.{scope}.build.version.security_patch=2026-09-01\n"
            ).encode()

            self.snapshots[partition] = snapshot_properties(
                data, scope
            )

        self.original[
            property_key("boot", "fingerprint")
        ] = b"original-retained-fingerprint"

    def resolve(self):
        return reconcile_properties(
            self.original,
            self.snapshots,
        )

    def test_complete_property_inventory(self):
        values, origins = self.resolve()

        self.assertEqual(set(values), set(self.original))
        self.assertEqual(set(origins), set(self.original))

    def test_retained_fingerprint_preserved(self):
        values, _ = self.resolve()

        key = property_key("boot", "fingerprint")

        self.assertEqual(values[key], self.original[key])

    def test_inherited_logical_fingerprint_preserved(self):
        values, _ = self.resolve()

        key = property_key("system", "fingerprint")

        self.assertEqual(values[key], self.original[key])

    def test_native_boot_fingerprint_replaced(self):
        values, _ = self.resolve()

        key = property_key("init_boot", "fingerprint")

        self.assertNotEqual(values[key], self.original[key])
        self.assertIn(b":eng/", values[key])

    def test_duplicate_avb_property_rejected(self):
        descriptors = [
            PropertyDescriptor("duplicate", b"a"),
            PropertyDescriptor("duplicate", b"b"),
        ]

        with self.assertRaises(ValueError):
            property_inventory(MODULE, descriptors)

    def test_unexpected_descriptor_rejected(self):
        with self.assertRaises(ValueError):
            property_inventory(MODULE, [object()])

    def test_missing_property_rejected(self):
        del self.snapshots["system"]["properties"][
            "ro.system.build.fingerprint"
        ]

        with self.assertRaises(ValueError):
            self.resolve()

    def test_missing_snapshot_rejected(self):
        del self.snapshots["system_ext"]

        with self.assertRaises(ValueError):
            self.resolve()

    def test_non_eng_boot_fingerprint_rejected(self):
        self.snapshots["init_boot"]["properties"][
            "ro.bootimage.build.fingerprint"
        ] = "Lenovo/ruby/ruby:17/example:user/release-keys"

        with self.assertRaises(ValueError):
            self.resolve()

    def test_inherited_security_patch_increase_rejected(self):
        self.snapshots["vendor"]["properties"][
            "ro.vendor.build.version.security_patch"
        ] = "2026-12-01"

        with self.assertRaises(ValueError):
            self.resolve()

    def test_os_version_change_rejected(self):
        self.snapshots["product"]["properties"][
            "ro.product.build.version.release"
        ] = "18"

        with self.assertRaises(ValueError):
            self.resolve()

    def test_vendor_security_patch_alias(self):
        props = self.snapshots["vendor"]["properties"]

        del props["ro.vendor.build.version.security_patch"]

        props["ro.vendor.build.security_patch"] = "2026-09-01"

        values, _ = self.resolve()

        self.assertEqual(
            values[property_key("vendor", "security_patch")],
            b"2026-09-01",
        )

    def test_unknown_original_property_rejected(self):
        self.original["unexpected.property"] = b"value"

        with self.assertRaises(ValueError):
            self.resolve()

    def test_vendor_patch_alias_captured(self):
        result = snapshot_properties(
            b"ro.vendor.build.security_patch=2026-09-01\n",
            "vendor",
        )

        self.assertEqual(
            result["properties"]["ro.vendor.build.security_patch"],
            "2026-09-01",
        )


if __name__ == "__main__":
    unittest.main()
