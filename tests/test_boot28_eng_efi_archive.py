import sys as _sys
from pathlib import Path as _Path
for _dir in (_Path(__file__).resolve().parents[1] / "scripts", _Path(__file__).resolve().parent):
    if str(_dir) not in _sys.path:
        _sys.path.insert(0, str(_dir))
import gzip
import stat
import unittest

from boot28_eng_efi_archive import (
    MARKER,
    PREFIX,
    REQUIRED_VENDOR,
    encode_archive,
    read_entries,
    merge_efi_archives,
    compress_efi_archive,
)


def directory():
    return (
        (stat.S_IFDIR | 0o755, 0, 0, 1, 0, 0, 0, 0, 0),
        b"",
    )


def regular(data=b"native", mode=0o755):
    return (
        (stat.S_IFREG | mode, 0, 0, 1, 0, 0, 0, 0, 0),
        data,
    )


class EfiArchiveTests(unittest.TestCase):

    def setUp(self):
        self.generic = {
            "init": regular(),
            "system": directory(),
            "system/bin": directory(),
            "system/bin/snapuserd_ramdisk": regular(),
            "debug_ramdisk": directory(),
            PREFIX: directory(),
            "boot28-debug-enable": regular(MARKER, 0o644),
        }

        self.vendor = {
            "system": directory(),
            "system/bin": directory(),
            "fstab.android-desktop": regular(b"fstab", 0o644),
            "system/bin/linker64": regular(),
            "system/bin/resize2fs": regular(),
            "system/bin/tune2fs": regular(),
        }

        self.approved = set(REQUIRED_VENDOR)

    def merge(self):
        return merge_efi_archives(
            encode_archive(self.generic),
            encode_archive(self.vendor),
            self.approved,
        )

    def test_native_merge(self):
        result = read_entries(self.merge())

        for name, record in self.generic.items():
            self.assertEqual(result[name], record)

        for name, record in self.vendor.items():
            self.assertEqual(
                result[PREFIX + "/" + name],
                record,
            )

    def test_deterministic_gzip(self):
        result = self.merge()
        a = compress_efi_archive(result)
        b = compress_efi_archive(self.merge())

        self.assertEqual(a, b)
        self.assertEqual(gzip.decompress(a), result)

    def test_missing_required_resource(self):
        del self.vendor["system/bin/resize2fs"]

        with self.assertRaises(ValueError):
            self.merge()

    def test_unexpected_vendor_resource(self):
        self.vendor["system/bin/toybox"] = regular()

        with self.assertRaises(ValueError):
            self.merge()

    def test_cuttlefish_fstab_rejected(self):
        self.vendor["fstab.cf.ext4.hctr2"] = regular()

        with self.assertRaises(ValueError):
            self.merge()

    def test_duplicate_fstab_rejected(self):
        self.generic["fstab.android-desktop"] = regular()

        with self.assertRaises(ValueError):
            self.merge()

    def test_invalid_executable(self):
        self.vendor["system/bin/tune2fs"] = regular(
            mode=0o644
        )

        with self.assertRaises(ValueError):
            self.merge()

    def test_wrong_marker(self):
        self.generic["boot28-debug-enable"] = regular(
            b"incorrect"
        )

        with self.assertRaises(ValueError):
            self.merge()

    def test_approved_shared_library(self):
        self.vendor["system/lib64"] = directory()

        name = "system/lib64/libc.so"

        self.vendor[name] = regular(mode=0o644)
        self.approved.add(name)

        result = read_entries(self.merge())

        self.assertIn(PREFIX + "/" + name, result)

    def test_conflicting_destination(self):
        self.generic[PREFIX + "/system"] = directory()
        self.generic[PREFIX + "/system/bin"] = directory()
        self.generic[PREFIX + "/system/bin/resize2fs"] = regular(
            b"conflict"
        )

        with self.assertRaises(ValueError):
            self.merge()


if __name__ == "__main__":
    unittest.main()
