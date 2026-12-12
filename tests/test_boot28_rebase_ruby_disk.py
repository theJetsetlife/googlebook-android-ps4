"""Rebasing the GB01 base disk onto a newer Ruby image, on small synthetic GPT disks."""
import importlib.util
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
spec = importlib.util.spec_from_file_location("rebase", SCRIPTS / "boot28-rebase-ruby-disk.py")
rebase = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rebase)

MIB = 1 << 20


def make_disk(path, parts, fill):
    """A 16 MiB disk with the given (name, first_lba, last_lba) partitions, each filled with fill[name]."""
    with open(path, "wb") as stream:
        stream.truncate(16 * MIB)
    args = ["sgdisk", "-o", "-a", "1"]
    for number, (name, first, last) in enumerate(parts, 1):
        args += ["-n", "%d:%d:%d" % (number, first, last), "-c", "%d:%s" % (number, name)]
    subprocess.run(args + [str(path)], check=True, capture_output=True)
    with open(path, "r+b") as stream:
        for name, first, last in parts:
            stream.seek(first * 512)
            stream.write(fill[name] * ((last - first + 1) * 512))


RUBY = [("super", 2048, 8191), ("boot_a", 8192, 10239), ("EFI-SYSTEM", 10240, 12287)]
GB01 = RUBY + [("GBVENDOR", 12288, 16383)]


@unittest.skipUnless(shutil.which("sgdisk"), "needs sgdisk")
class RebaseTest(unittest.TestCase):
    def setUp(self):
        self.work = Path(tempfile.mkdtemp(prefix="rebase-test."))
        self.addCleanup(shutil.rmtree, self.work, ignore_errors=True)
        self.old, self.new, self.gb01 = (self.work / n for n in ("old.bin", "new.bin", "gb01.raw"))
        make_disk(self.old, RUBY, {"super": b"S", "boot_a": b"B", "EFI-SYSTEM": b"E"})
        make_disk(self.new, RUBY, {"super": b"s", "boot_a": b"b", "EFI-SYSTEM": b"e"})
        # GB01 kept super and boot_a, changed EFI-SYSTEM and added GBVENDOR
        make_disk(self.gb01, GB01, {"super": b"S", "boot_a": b"B", "EFI-SYSTEM": b"X", "GBVENDOR": b"V"})

    def run_tool(self, *extra):
        out, report = self.work / "out.raw", self.work / "report.json"
        rebase.main(["--gb01", str(self.gb01), "--old-ruby", str(self.old), "--new-ruby", str(self.new),
                     "--out", str(out), "--report", str(report)] + list(extra))
        return out, json.loads(report.read_text())

    def read(self, path, first, count=1):
        with open(path, "rb") as stream:
            stream.seek(first * 512)
            return stream.read(count)

    def test_unchanged_ruby_partitions_take_the_new_bytes(self):
        out, report = self.run_tool()
        self.assertEqual(sorted(report["replaced"]), ["boot_a", "super"])
        self.assertEqual(self.read(out, 2048), b"s")
        self.assertEqual(self.read(out, 8192), b"b")

    def test_gb01_changes_and_gb01_partitions_are_kept(self):
        out, report = self.run_tool()
        self.assertEqual(report["kept_gb01_changes"], ["EFI-SYSTEM"])
        self.assertEqual(report["gb01_only"], ["GBVENDOR"])
        self.assertEqual(self.read(out, 10240), b"X")
        self.assertEqual(self.read(out, 12288), b"V")
        self.assertEqual(rebase.gpt(str(out)), rebase.gpt(str(self.gb01)))

    def test_inputs_are_not_modified_and_dry_run_writes_no_disk(self):
        before = [p.read_bytes() for p in (self.old, self.new, self.gb01)]
        out, report = self.run_tool("--dry-run")
        self.assertFalse(out.exists())
        self.assertTrue(report["dry_run"])
        self.assertEqual(before, [p.read_bytes() for p in (self.old, self.new, self.gb01)])

    def test_different_ruby_layouts_are_refused(self):
        os.unlink(self.new)
        make_disk(self.new, [("super", 2048, 8191), ("boot_a", 8192, 10751), ("EFI-SYSTEM", 10752, 12287)],
                  {"super": b"s", "boot_a": b"b", "EFI-SYSTEM": b"e"})
        with self.assertRaises(SystemExit):
            self.run_tool()

    def test_an_existing_output_is_never_overwritten(self):
        (self.work / "out.raw").write_bytes(b"keep")
        with self.assertRaises(SystemExit):
            self.run_tool()
        self.assertEqual((self.work / "out.raw").read_bytes(), b"keep")


if __name__ == "__main__":
    unittest.main()
