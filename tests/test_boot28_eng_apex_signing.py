
import sys as _sys
from pathlib import Path as _Path
for _dir in (_Path(__file__).resolve().parents[1] / "scripts", _Path(__file__).resolve().parent):
    if str(_dir) not in _sys.path:
        _sys.path.insert(0, str(_dir))
import hashlib
import struct
import unittest

from boot28_eng_apex_signing import (
    EvidenceError,
    safe_member,
    manifest_identity,
    payload_content,
    check_content,
)


class TestEngApexSigning(unittest.TestCase):
    def test_normal_archive_path(self):
        self.assertEqual(
            str(safe_member("bin/sign_apex")),
            "bin/sign_apex",
        )

    def test_archive_traversal(self):
        for name in (
            "../sign_apex", "/bin/sign_apex",
            "bin/../../private", "bin//sign_apex",
        ):
            with self.subTest(name=name):
                with self.assertRaises(EvidenceError):
                    safe_member(name)

    def test_manifest_identity(self):
        name = b"com.android.adbd"
        manifest = bytes([10, len(name)]) + name + bytes([16, 1])

        self.assertEqual(
            manifest_identity(manifest),
            ("com.android.adbd", 1),
        )

    def test_truncated_manifest(self):
        with self.assertRaises(EvidenceError):
            manifest_identity(bytes([10, 25, 65]))

    def test_duplicate_identity(self):
        data = bytes([10, 1, 65, 10, 1, 66, 16, 1])

        with self.assertRaises(EvidenceError):
            manifest_identity(data)

    def test_missing_footer(self):
        with self.assertRaises(EvidenceError):
            payload_content(b"invalid")

    def test_payload_content(self):
        body = b"native filesystem"
        metadata = b"avb metadata"

        footer = struct.pack(
            ">4sIIQQQ28s",
            b"AVBf", 1, 0,
            len(body), len(body), len(metadata),
            bytes(28),
        )

        self.assertEqual(
            payload_content(body + metadata + footer),
            body,
        )

    def test_content_binding(self):
        original = {
            "name": "com.android.adbd",
            "manifest": b"original manifest",
            "content_sha256": "a" * 64,
        }

        check_content(
            original, dict(original), "com.android.adbd"
        )

        for key, value in (
            ("name", "different.package"),
            ("manifest", b"changed"),
            ("content_sha256", "b" * 64),
        ):
            changed = dict(original)
            changed[key] = value

            with self.assertRaises(EvidenceError):
                check_content(
                    original, changed, "com.android.adbd"
                )


if __name__ == "__main__":
    unittest.main()
