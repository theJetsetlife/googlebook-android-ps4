"""Synthetic ENG ramdisk packaging acceptance."""

import stat
import unittest
import sys
from pathlib import Path

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1] / "scripts")
)

from boot28_eng_init_boot import (
    merge_ramdisks,
    MARKER,
    MARKER_CONTENT,
)

from boot28_eng_ramdisk_archive import parse_cpio


def entry(name, mode, payload=b""):
    name = name.encode() + b"\0"

    fields = (
        1, mode, 0, 0, 1, 0,
        len(payload), 0, 0, 0, 0,
        len(name), 0,
    )

    data = (
        b"070701"
        + "".join(f"{n:08x}" for n in fields).encode()
        + name
    )

    data += b"\0" * (-len(data) % 4)
    data += payload
    data += b"\0" * (-len(data) % 4)

    return data


FILE = stat.S_IFREG | 0o644
INIT = stat.S_IFREG | 0o750
DIR = stat.S_IFDIR | 0o755
TRAILER = entry("TRAILER!!!", 0)


class EngInitBootTests(unittest.TestCase):

    def setUp(self):
        self.original = (
            entry("init", INIT, b"original Ruby init")
            + entry("debug_ramdisk", DIR)
            + entry("fstab.ruby", FILE, b"Ruby mount configuration")
            + TRAILER
        )

        self.compiled = (
            entry("init", INIT, b"compiled ENG init")
            + entry("debug_ramdisk", DIR)
            + entry(MARKER, FILE, MARKER_CONTENT)
            + TRAILER
        )

        self.retention = {
            "fstab.ruby": parse_cpio(
                self.original
            )["fstab.ruby"]
        }

    def test_valid_merge(self):
        merged, report = merge_ramdisks(
            self.original,
            self.compiled,
            self.retention,
        )

        entries = parse_cpio(merged)

        self.assertEqual(
            entries["init"],
            parse_cpio(self.compiled)["init"],
        )

        self.assertIn(MARKER, entries)
        self.assertIn("fstab.ruby", entries)

        self.assertTrue(
            report["archive_contents_verified"]
        )

    def test_unapproved_ruby_retention(self):
        with self.assertRaises(ValueError):
            merge_ramdisks(
                self.original,
                self.compiled,
                {},
            )

    def test_modified_retained_entry(self):
        changed = self.original.replace(
            b"Ruby mount configuration",
            b"Fake mount configuration",
        )

        with self.assertRaises(ValueError):
            merge_ramdisks(
                changed,
                self.compiled,
                self.retention,
            )

    def test_missing_activation_marker(self):
        compiled = (
            entry("init", INIT, b"ENG init")
            + entry("debug_ramdisk", DIR)
            + TRAILER
        )

        with self.assertRaises(ValueError):
            merge_ramdisks(
                self.original,
                compiled,
                self.retention,
            )

    def test_shared_configuration_conflict(self):
        compiled = (
            self.compiled[:-len(TRAILER)]
            + entry("fstab.ruby", FILE, b"wrong configuration")
            + TRAILER
        )

        with self.assertRaises(ValueError):
            merge_ramdisks(
                self.original,
                compiled,
                {},
            )

    def test_historical_debug_override_rejected(self):
        original = (
            self.original[:-len(TRAILER)]
            + entry("force_debuggable", FILE)
            + TRAILER
        )

        with self.assertRaises(ValueError):
            merge_ramdisks(
                original,
                self.compiled,
                self.retention,
            )


if __name__ == "__main__":
    unittest.main()
