import importlib.util
import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

REPO = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "cleanroom_bundle", REPO / "scripts" / "boot28-cleanroom-input-bundle.py")
bundle = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(bundle)


class RoundTripTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.src = self.root / "src"
        self.out = self.root / "out"
        self.src.mkdir()
        self.out.mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def make_lock(self, entries):
        lock = {"format": bundle.FORMAT, "entries": entries}
        path = self.root / "lock.json"
        path.write_text(json.dumps(lock))
        return path

    def test_chunked_sparse_file_and_tree_round_trip(self):
        image = self.src / "images" / "disk.raw"
        image.parent.mkdir()
        with image.open("wb") as stream:
            stream.write(os.urandom(300_000))
            stream.seek(3_000_000)
            stream.write(b"tail")
        tool = self.src / "tools" / "fec"
        tool.parent.mkdir()
        tool.write_bytes(b"#!/bin/sh\n")
        tool.chmod(0o755)
        tree = self.src / "pc-bios"
        (tree / "keymaps").mkdir(parents=True)
        (tree / "keymaps" / "en-us").write_text("include common\n")
        (tree / "bios.bin").write_bytes(os.urandom(1000))

        entries = []
        for relative, source in (("images/disk.raw", image), ("tools/fec", tool)):
            record = {"name": relative, "relative_path": relative, "kind": "file",
                      "mode": oct(source.stat().st_mode & 0o777)}
            record.update(bundle.package_file(source, relative, self.out, 1_000_000))
            entries.append(record)
        tar_path = self.root / "tree.tar"
        bundle.deterministic_tar(tree, tar_path)
        record = {"name": "pc-bios", "relative_path": "pc-bios", "kind": "directory-tar"}
        record.update(bundle.package_file(tar_path, "pc-bios.tar", self.out, 1_000_000))
        entries.append(record)
        self.assertEqual(len(entries[0]["chunks"]), 4)

        restored = self.root / "restored"
        bundle.restore(SimpleNamespace(asset_dir=self.out, lock=self.make_lock(entries),
                                       build_root=restored))
        self.assertEqual(bundle.sha256_file(restored / "images/disk.raw"), bundle.sha256_file(image))
        self.assertEqual((restored / "tools/fec").stat().st_mode & 0o777, 0o755)
        self.assertEqual((restored / "pc-bios/keymaps/en-us").read_text(), "include common\n")
        self.assertEqual((restored / "pc-bios/bios.bin").read_bytes(), (tree / "bios.bin").read_bytes())

    def test_deterministic_tar_is_stable(self):
        (self.src / "a").write_text("x")
        first, second = self.root / "1.tar", self.root / "2.tar"
        bundle.deterministic_tar(self.src, first)
        os.utime(self.src / "a", (1, 1))
        bundle.deterministic_tar(self.src, second)
        self.assertEqual(first.read_bytes(), second.read_bytes())

    def test_tampered_asset_is_rejected(self):
        source = self.src / "lib.so"
        source.write_bytes(os.urandom(5000))
        record = {"name": "lib", "relative_path": "lib.so", "kind": "file", "mode": "0o644"}
        record.update(bundle.package_file(source, "lib.so", self.out, 1_000_000))
        asset = self.out / record["chunks"][0]["asset"]
        data = bytearray(asset.read_bytes())
        data[-1] ^= 0xFF
        asset.write_bytes(bytes(data))
        with self.assertRaises(SystemExit):
            bundle.restore(SimpleNamespace(asset_dir=self.out, lock=self.make_lock([record]),
                                           build_root=self.root / "restored"))

    def test_restore_refuses_to_overwrite(self):
        source = self.src / "lib.so"
        source.write_bytes(b"abc")
        record = {"name": "lib", "relative_path": "lib.so", "kind": "file", "mode": "0o644"}
        record.update(bundle.package_file(source, "lib.so", self.out, 1_000_000))
        restored = self.root / "restored"
        restored.mkdir()
        (restored / "lib.so").write_bytes(b"other")
        with self.assertRaises(SystemExit):
            bundle.restore(SimpleNamespace(asset_dir=self.out, lock=self.make_lock([record]),
                                           build_root=restored))

    def test_directory_merges_with_identical_files_only(self):
        tree = self.src / "kernel"
        tree.mkdir()
        (tree / "bzImage").write_bytes(b"kernel")
        (tree / "build.log").write_text("ok\n")
        tar_path = self.root / "kernel.tar"
        bundle.deterministic_tar(tree, tar_path)
        record = {"name": "kernel-dir", "relative_path": "kernel", "kind": "directory-tar"}
        record.update(bundle.package_file(tar_path, "kernel.tar", self.out, 1_000_000))
        lock = self.make_lock([record])
        restored = self.root / "restored"
        (restored / "kernel").mkdir(parents=True)
        (restored / "kernel" / "bzImage").write_bytes(b"kernel")
        bundle.restore(SimpleNamespace(asset_dir=self.out, lock=lock, build_root=restored))
        self.assertEqual((restored / "kernel" / "build.log").read_text(), "ok\n")
        conflict = self.root / "conflict"
        (conflict / "kernel").mkdir(parents=True)
        (conflict / "kernel" / "bzImage").write_bytes(b"different")
        with self.assertRaises(SystemExit):
            bundle.restore(SimpleNamespace(asset_dir=self.out, lock=lock, build_root=conflict))

    def test_drop_removes_matching_entries_and_lists_their_assets(self):
        entries = [
            {"name": "qemu", "chunks": [{"asset": "a.part000.zst"}]},
            {"name": "extra:preserved/x", "chunks": [{"asset": "b.part000.zst"}, {"asset": "b.part001.zst"}]},
        ]
        lock = self.make_lock(entries)
        out = self.root / "kept.json"
        import contextlib, io
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed), contextlib.redirect_stderr(io.StringIO()):
            bundle.drop(SimpleNamespace(lock=lock, name_prefix=["extra:preserved/"], output_lock=out))
        self.assertEqual([e["name"] for e in json.loads(out.read_text())["entries"]], ["qemu"])
        self.assertEqual(printed.getvalue().split(), ["b.part000.zst", "b.part001.zst"])
        with self.assertRaises(SystemExit):
            bundle.drop(SimpleNamespace(lock=lock, name_prefix=["nothing"], output_lock=out))

    def test_unsafe_paths_are_rejected(self):
        for value in ("/etc/passwd", "../x", ""):
            with self.assertRaises(SystemExit):
                bundle.safe_relative(value)


if __name__ == "__main__":
    unittest.main()
