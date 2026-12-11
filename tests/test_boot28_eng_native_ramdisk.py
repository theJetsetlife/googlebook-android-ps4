"""Complete native ENG ramdisk acceptance."""

import sys as _sys
from pathlib import Path as _Path
for _dir in (_Path(__file__).resolve().parents[1] / "scripts", _Path(__file__).resolve().parent):
    if str(_dir) not in _sys.path:
        _sys.path.insert(0, str(_dir))
import unittest

from test_boot28_eng_init_boot import (
    entry, FILE, INIT, DIR, TRAILER,
    MARKER, MARKER_CONTENT,
)

from boot28_eng_init_boot import (
    select_native_ramdisk,
    verify_native_boot_properties,
)

from boot28_eng_ramdisk_archive import parse_cpio


class NativeRamdiskTests(unittest.TestCase):

    def archive(self, variant, marker=True, omit=None):
        records = {
            "debug_ramdisk": (DIR, b""),
            "system": (DIR, b""),
            "system/bin": (DIR, b""),
            "system/etc": (DIR, b""),
            "system/etc/init": (DIR, b""),
            "system/etc/ramdisk": (DIR, b""),
            "init": (INIT, variant.encode()),
            "system/bin/snapuserd_ramdisk": (
                INIT, variant.encode()
            ),
            "system/bin/toolbox_ramdisk": (
                INIT, variant.encode()
            ),
            "system/etc/init/snapuserd.rc": (
                FILE, variant.encode()
            ),
            "system/etc/ramdisk/build.prop": (
                FILE,
                f"ro.bootimage.build.type={variant}\n".encode()
            ),
        }

        if marker:
            records[MARKER] = (FILE, MARKER_CONTENT)

        return b"".join(
            entry(name, mode, data)
            for name, (mode, data) in records.items()
            if name != omit
        ) + TRAILER

    def setUp(self):
        self.original = self.archive(
            "user", marker=False
        )

        self.compiled = self.archive("eng")

    def test_complete_native_archive(self):
        image, report = select_native_ramdisk(
            self.original, self.compiled, {}
        )

        self.assertEqual(image, self.compiled)
        self.assertEqual(
            report["inherited_ruby_entries"], {}
        )

    def test_ruby_binary_retention_rejected(self):
        with self.assertRaises(ValueError):
            select_native_ramdisk(
                self.original,
                self.compiled,
                {"init": parse_cpio(self.original)["init"]},
            )

    def test_missing_snapuserd_rejected(self):
        with self.assertRaises(ValueError):
            select_native_ramdisk(
                self.original,
                self.archive(
                    "eng", omit="system/bin/snapuserd_ramdisk"
                ),
                {},
            )

    def test_missing_toolbox_rejected(self):
        with self.assertRaises(ValueError):
            select_native_ramdisk(
                self.original,
                self.archive(
                    "eng", omit="system/bin/toolbox_ramdisk"
                ),
                {},
            )

    def test_missing_marker_rejected(self):
        with self.assertRaises(ValueError):
            select_native_ramdisk(
                self.original,
                self.archive("eng", marker=False),
                {},
            )

    def test_eng_properties_accepted(self):
        result = verify_native_boot_properties(
            b"ro.bootimage.build.type=eng\n"
        )

        self.assertEqual(
            result["ro.bootimage.build.type"], "eng"
        )

    def test_non_eng_properties_rejected(self):
        for variant in ("user", "userdebug"):
            with self.subTest(variant=variant):
                with self.assertRaises(ValueError):
                    verify_native_boot_properties(
                        f"ro.bootimage.build.type={variant}\n".encode()
                    )

    def test_duplicate_properties_rejected(self):
        with self.assertRaises(ValueError):
            verify_native_boot_properties(
                b"ro.bootimage.build.type=eng\n"
                b"ro.bootimage.build.type=eng\n"
            )


if __name__ == "__main__":
    unittest.main()
