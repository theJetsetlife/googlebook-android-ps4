
import sys as _sys
from pathlib import Path as _Path
for _dir in (_Path(__file__).resolve().parents[1] / "scripts", _Path(__file__).resolve().parent):
    if str(_dir) not in _sys.path:
        _sys.path.insert(0, str(_dir))
import hashlib
import unittest

from boot28_eng_properties import snapshot_properties


class PartitionPropertyTests(unittest.TestCase):

    def test_product_scoped_build_type(self):
        data = (
            b"ro.build.type=eng\n"
            b"ro.product.build.type=eng\n"
            b"persist.adb.tcp.port=5555\n"
        )

        result = snapshot_properties(
            data,
            "product",
            extra=("persist.adb.tcp.port",),
        )

        self.assertEqual(
            result["properties"]["ro.product.build.type"],
            "eng",
        )

        self.assertEqual(
            result["properties"]["persist.adb.tcp.port"],
            "5555",
        )

    def test_inherited_fingerprint_preserved(self):
        fingerprint = (
            "Lenovo/ruby/ruby:17/example:user/release-keys"
        )

        data = (
            "ro.product.build.type=eng\n"
            "ro.product.build.fingerprint="
            + fingerprint
            + "\n"
        ).encode()

        result = snapshot_properties(data, "product")

        self.assertEqual(
            result["properties"]["ro.product.build.fingerprint"],
            fingerprint,
        )

    def test_missing_property_not_fabricated(self):
        result = snapshot_properties(
            b"ro.vendor.build.type=eng\n",
            "vendor",
        )

        self.assertNotIn(
            "ro.vendor.build.version.security_patch",
            result["properties"],
        )

        self.assertIn(
            "ro.vendor.build.version.security_patch",
            result["missing_properties"],
        )

    def test_duplicate_property_rejected(self):
        with self.assertRaises(ValueError):
            snapshot_properties(
                b"ro.build.type=eng\nro.build.type=user\n",
                "system",
            )

    def test_source_checksum(self):
        data = b"ro.system_ext.build.type=eng\n"

        result = snapshot_properties(data, "system_ext")

        self.assertEqual(
            result["build_prop_sha256"],
            hashlib.sha256(data).hexdigest(),
        )

    def test_comments_ignored(self):
        result = snapshot_properties(
            b"# ro.build.type=user\nro.build.type=eng\n",
            "system",
        )

        self.assertEqual(
            result["properties"]["ro.build.type"],
            "eng",
        )

    def test_invalid_partition_rejected(self):
        with self.assertRaises(ValueError):
            snapshot_properties(b"", "unknown")


if __name__ == "__main__":
    unittest.main()
