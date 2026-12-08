import importlib.util
from pathlib import Path
import stat
import sys
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts/prepare-boot28-qemu-bundle.py"
sys.path.insert(0, str(SCRIPT.parent))
SPEC = importlib.util.spec_from_file_location("boot28_qemu_bundle", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def newc_entry(name, payload=b"", *, mode=stat.S_IFREG | 0o644, uid=0, gid=0,
               nlink=1, ino=1, mtime=123):
    encoded = name.encode() + b"\0"
    fields = (ino, mode, uid, gid, nlink, mtime, len(payload), 0, 0, 0, 0,
              len(encoded), 0)
    header = b"070701" + b"".join(f"{value:08x}".encode() for value in fields)
    record = header + encoded
    record += b"\0" * (MODULE.align4(len(record)) - len(record))
    record += payload
    record += b"\0" * (MODULE.align4(len(record)) - len(record))
    return record


def cpio_archive(*entries):
    return b"".join(entries) + newc_entry("TRAILER!!!", b"", mode=0)


class NewcReplacementTests(unittest.TestCase):
    def test_replaces_only_root_init_across_concatenated_archives(self):
        original = (cpio_archive(newc_entry("init", b"old-init",
                                             mode=stat.S_IFREG | 0o750))
                    + cpio_archive(newc_entry("second/archive-entry", b"keep-me")))
        updated, old, old_fields = MODULE.replace_newc_file(original, "init", b"new-jaguar-init")
        before, _ = MODULE.parse_newc(original)
        after, _ = MODULE.parse_newc(updated)
        self.assertEqual(old, b"old-init")
        self.assertEqual([item["name"] for item in before], [item["name"] for item in after])
        self.assertEqual(after[0]["payload"], b"new-jaguar-init")
        self.assertEqual(before[0]["fields"][:6], after[0]["fields"][:6])
        self.assertEqual(before[0]["fields"][7:], after[0]["fields"][7:])
        self.assertEqual(before[2]["raw"], after[2]["raw"])
        self.assertEqual(old_fields[1], stat.S_IFREG | 0o750)

    def test_refuses_missing_or_duplicate_root_init(self):
        with self.assertRaisesRegex(ValueError, "found 0"):
            MODULE.replace_newc_file(cpio_archive(newc_entry("other", b"x")), "init", b"new")
        duplicate = cpio_archive(newc_entry("init", b"one") + newc_entry("init", b"two", ino=2))
        with self.assertRaisesRegex(ValueError, "found 2"):
            MODULE.replace_newc_file(duplicate, "init", b"new")

    def test_refuses_hardlinked_init(self):
        archive = cpio_archive(newc_entry("init", b"old", nlink=2))
        with self.assertRaisesRegex(ValueError, "hard-linked"):
            MODULE.replace_newc_file(archive, "init", b"new")

    def test_refuses_nonregular_or_nonroot_init(self):
        archive = cpio_archive(newc_entry("init", b"old", mode=stat.S_IFLNK | 0o777))
        with self.assertRaisesRegex(ValueError, "regular file"):
            MODULE.replace_newc_file(archive, "init", b"new")
        archive = cpio_archive(newc_entry("init", b"old", uid=1000))
        with self.assertRaisesRegex(ValueError, "root-owned"):
            MODULE.replace_newc_file(archive, "init", b"new")

    def test_rejects_nonpadding_between_newc_records(self):
        archive = cpio_archive(newc_entry("init", b"old"))
        trailer = newc_entry("TRAILER!!!", b"", mode=0)
        broken = archive.replace(trailer, b"X" + trailer, 1)
        with self.assertRaisesRegex(ValueError, "non-padding"):
            MODULE.parse_newc(broken)


if __name__ == "__main__":
    unittest.main()
