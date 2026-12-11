import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import boot28_logging_partition as lp

START = 64
SECTORS = 131_072


@unittest.skipUnless(shutil.which("mkfs.vfat") and shutil.which("mdir"), "dosfstools and mtools required")
class LoggingPartitionTest(unittest.TestCase):
    def make_image(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        raw = Path(directory.name) / "disk.raw"
        with raw.open("wb") as stream:
            stream.truncate((START + SECTORS + 64) * lp.SECTOR)
        return raw

    def test_format_then_verify(self):
        raw = self.make_image()
        lp.format_gblog(raw, START, SECTORS)
        record = lp.verify_gblog(raw, START, SECTORS)
        self.assertEqual(record["label"], "GBLOG")
        self.assertEqual(record["fs_type"], "FAT32")

    def test_filesystem_trimmed_by_mkfs_alignment_is_accepted(self):
        # dosfstools 4.2 formats the production size to 524286 sectors; it still fits the partition.
        raw = self.make_image()
        start, sectors = START, lp.GBLOG_SECTORS
        with raw.open("r+b") as stream:
            stream.truncate((start + sectors + 64) * lp.SECTOR)
        lp.format_gblog(raw, start, sectors)
        info = lp.read_boot_sector(raw, start)
        self.assertLessEqual(info["total_sectors"], sectors)
        self.assertEqual(lp.verify_gblog(raw, start, sectors)["label"], "GBLOG")

    def test_filesystem_smaller_than_the_partition_is_rejected(self):
        raw = self.make_image()
        lp.format_gblog(raw, START, SECTORS)
        with self.assertRaises(SystemExit):
            lp.verify_gblog(raw, START, SECTORS + 64)

    def test_unformatted_range_is_rejected(self):
        raw = self.make_image()
        with self.assertRaises(SystemExit):
            lp.verify_gblog(raw, START, SECTORS)

    def test_bytes_outside_the_partition_are_untouched(self):
        raw = self.make_image()
        data = bytearray(raw.read_bytes())
        data[:START * lp.SECTOR] = b"\xa5" * (START * lp.SECTOR)
        tail = (START + SECTORS) * lp.SECTOR
        data[tail:] = b"\x5a" * (len(data) - tail)
        raw.write_bytes(bytes(data))
        lp.format_gblog(raw, START, SECTORS)
        after = raw.read_bytes()
        self.assertEqual(after[:START * lp.SECTOR], bytes(data[:START * lp.SECTOR]))
        self.assertEqual(after[tail:], bytes(data[tail:]))

    def test_partition_constants_match_the_gpt(self):
        self.assertEqual(lp.GBLOG_START_SECTOR, 38_121_472)
        self.assertEqual(lp.GBLOG_SIZE, 256 * 1024 * 1024)


if __name__ == "__main__":
    unittest.main()
