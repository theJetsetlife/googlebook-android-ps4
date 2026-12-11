
import sys as _sys
from pathlib import Path as _Path
for _dir in (_Path(__file__).resolve().parents[1] / "scripts", _Path(__file__).resolve().parent):
    if str(_dir) not in _sys.path:
        _sys.path.insert(0, str(_dir))
import struct
import unittest

from boot28_eng_signing import extract_boot_ramdisk


def boot_image(
    payload=b"native ramdisk",
    kernel_size=0,
    version=4,
    header_size=1584,
):
    data = bytearray(4096)

    data[:8] = b"ANDROID!"

    struct.pack_into(
        "<IIII",
        data,
        8,
        kernel_size,
        len(payload),
        0,
        header_size,
    )

    struct.pack_into("<I", data, 40, version)

    data.extend(payload)

    return bytes(data)


class SigningReadbackTests(unittest.TestCase):

    def test_valid_native_ramdisk_extraction(self):
        data = boot_image(b"native")

        self.assertEqual(
            extract_boot_ramdisk(data),
            b"native",
        )

    def test_partition_padding_excluded(self):
        data = boot_image(b"native") + bytes(4096)

        self.assertEqual(
            extract_boot_ramdisk(data),
            b"native",
        )

    def test_wrong_magic(self):
        data = b"INVALID!" + boot_image()[8:]

        with self.assertRaises(ValueError):
            extract_boot_ramdisk(data)

    def test_truncated_header(self):
        with self.assertRaises(ValueError):
            extract_boot_ramdisk(b"ANDROID!")

    def test_kernel_rejected(self):
        with self.assertRaises(ValueError):
            extract_boot_ramdisk(
                boot_image(kernel_size=4096)
            )

    def test_wrong_header_version(self):
        with self.assertRaises(ValueError):
            extract_boot_ramdisk(
                boot_image(version=3)
            )

    def test_wrong_header_size(self):
        with self.assertRaises(ValueError):
            extract_boot_ramdisk(
                boot_image(header_size=1580)
            )

    def test_truncated_ramdisk(self):
        with self.assertRaises(ValueError):
            extract_boot_ramdisk(
                boot_image(b"native")[:-1]
            )

    def test_empty_ramdisk(self):
        with self.assertRaises(ValueError):
            extract_boot_ramdisk(
                boot_image(b"")
            )


if __name__ == "__main__":
    unittest.main()
