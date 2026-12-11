
import sys as _sys
from pathlib import Path as _Path
for _dir in (_Path(__file__).resolve().parents[1] / "scripts", _Path(__file__).resolve().parent):
    if str(_dir) not in _sys.path:
        _sys.path.insert(0, str(_dir))
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from boot28_eng_bundle import SYMLINKS

from boot28_eng_build_inventory import (
    HOST_TOOLS,
    collect_host_tools,
    collect_symlinks,
    read_host_hashes,
    verify_all_host_tools,
    write_inventory,
)


class BuildInventoryTests(unittest.TestCase):

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)

        root = Path(temporary.name)
        self.out = root / "out"
        self.record = root / "evidence"

        self.out.mkdir()
        self.record.mkdir()

        for relative in HOST_TOOLS:
            path = self.out / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(relative.encode())
            path.chmod(0o755)

        for source, target in SYMLINKS.values():
            path = self.out / source
            path.parent.mkdir(parents=True, exist_ok=True)
            (path.parent / target).write_bytes(b"native")
            path.symlink_to(target)

        self.evidence = SimpleNamespace(
            out_dir=self.out,
            evidence_dir=self.record,
        )

    def test_complete_inventory(self):
        write_inventory(self.out, self.record)

        self.assertEqual(
            len(verify_all_host_tools(self.evidence)), 7
        )

        self.assertEqual(
            len(collect_symlinks(self.out)), 2
        )

    def test_missing_host_tool(self):
        (self.out / sorted(HOST_TOOLS)[0]).unlink()

        with self.assertRaises((ValueError, OSError)):
            collect_host_tools(self.out)

    def test_nonexecutable_host_tool(self):
        (self.out / sorted(HOST_TOOLS)[0]).chmod(0o644)

        with self.assertRaises(ValueError):
            collect_host_tools(self.out)

    def test_modified_host_tool(self):
        write_inventory(self.out, self.record)

        (self.out / sorted(HOST_TOOLS)[0]).write_bytes(
            b"modified"
        )

        with self.assertRaises(ValueError):
            verify_all_host_tools(self.evidence)

    def test_incomplete_host_record(self):
        write_inventory(self.out, self.record)

        manifest = self.record / "host-tool-sha256.txt"

        lines = manifest.read_text().splitlines()

        manifest.write_text("\n".join(lines[:-1]) + "\n")

        with self.assertRaises(ValueError):
            verify_all_host_tools(self.evidence)

    def test_duplicate_host_record(self):
        write_inventory(self.out, self.record)

        manifest = self.record / "host-tool-sha256.txt"

        data = manifest.read_text()

        manifest.write_text(data + data)

        with self.assertRaises(ValueError):
            read_host_hashes(manifest)

    def test_wrong_symlink_target(self):
        source, _ = next(iter(SYMLINKS.values()))

        path = self.out / source

        path.unlink()
        path.symlink_to("wrong-target")

        with self.assertRaises(ValueError):
            collect_symlinks(self.out)

    def test_existing_inventory_preserved(self):
        write_inventory(self.out, self.record)

        with self.assertRaises(ValueError):
            write_inventory(self.out, self.record)
