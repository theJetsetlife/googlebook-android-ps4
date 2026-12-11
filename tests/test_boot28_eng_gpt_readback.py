
import sys as _sys
from pathlib import Path as _Path
for _dir in (_Path(__file__).resolve().parents[1] / "scripts", _Path(__file__).resolve().parent):
    if str(_dir) not in _sys.path:
        _sys.path.insert(0, str(_dir))
import hashlib
import tempfile
import unittest
from pathlib import Path

from boot28_eng_gpt_readback import (
    normalize_gpt,
    extent,
    extract_extent,
    bind_source_image,
    verify_padded_payload,
)


def table():
    return {
        "label": "gpt",
        "unit": "sectors",
        "sectorsize": 512,
        "id": "synthetic",
        "firstlba": 34,
        "lastlba": 95,
        "partitions": [
            {
                "name": "boot_a",
                "start": 34,
                "size": 4,
            },
            {
                "name": "vbmeta_a",
                "start": 40,
                "size": 4,
            },
        ],
    }


class GptReadbackTests(unittest.TestCase):

    def test_valid_geometry(self):
        gpt = normalize_gpt(table(), 512 * 128)

        self.assertEqual(
            extent(gpt, "BOOT_A"),
            (34 * 512, 4 * 512),
        )

    def test_overlapping_partitions_rejected(self):
        data = table()
        data["partitions"][1]["start"] = 36

        with self.assertRaises(ValueError):
            normalize_gpt(data, 512 * 128)

    def test_out_of_bounds_partition_rejected(self):
        data = table()
        data["partitions"][1]["start"] = 94

        with self.assertRaises(ValueError):
            normalize_gpt(data, 512 * 128)

    def test_exact_extraction(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            raw = root / "raw.img"
            output = root / "partition.img"

            raw.write_bytes(b"abcdef")

            extract_extent(raw, output, 1, 3)

            self.assertEqual(output.read_bytes(), b"bcd")

    def test_retained_source_mismatch_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            raw = root / "raw.img"
            reference = root / "boot.img"

            raw.write_bytes(bytes(512 * 128))
            reference.write_bytes(b"x" * 2048)

            gpt = normalize_gpt(table(), raw.stat().st_size)

            with self.assertRaises(ValueError):
                bind_source_image(
                    raw, gpt, "boot_a", reference
                )

    def test_zero_padding_accepted(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "vbmeta.img"

            payload = b"vbmeta"

            path.write_bytes(payload + bytes(4096))

            verify_padded_payload(
                path,
                len(payload),
                hashlib.sha256(payload).hexdigest(),
            )

    def test_nonzero_padding_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "vbmeta.img"

            payload = b"vbmeta"

            path.write_bytes(payload + b"\x00\x01")

            with self.assertRaises(ValueError):
                verify_padded_payload(
                    path,
                    len(payload),
                    hashlib.sha256(payload).hexdigest(),
                )


if __name__ == "__main__":
    unittest.main()
