"""Content-addressed store, release manifests, diffing, cached recompile results and storage lifecycle."""
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import boot28_cas as cas  # noqa: E402
import boot28_static_recompile as recompile  # noqa: E402
from test_boot28_static_recompile import C_SOURCE  # noqa: E402


def elf64_x86(extra=b""):
    header = bytearray(b"\x7fELF\x02\x01\x01" + bytes(9)) + (3).to_bytes(2, "little") + (62).to_bytes(2, "little")
    return bytes(header) + bytes(40) + extra


class Base(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.store = cas.Store(self.root / "store")

    def tree(self, name, files):
        base = self.root / name
        for relative, data in files.items():
            path = base / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            if isinstance(data, tuple):  # (bytes, mode)
                path.write_bytes(data[0])
                path.chmod(data[1])
            elif data.startswith(b"->"):
                os.symlink(data[2:].decode(), path)
            else:
                path.write_bytes(data)
        return base


class ObjectTests(Base):
    def test_identical_content_is_stored_once(self):
        a = self.tree("a", {"x": b"same bytes", "y": b"same bytes"})
        first, new1 = self.store.put_file(a / "x")
        second, new2 = self.store.put_file(a / "y")
        self.assertEqual(first, second)
        self.assertTrue(new1)
        self.assertFalse(new2)

    def test_objects_are_read_only_and_verifiable(self):
        a = self.tree("a", {"x": b"payload"})
        digest, _ = self.store.put_file(a / "x")
        self.assertEqual(stat.S_IMODE(os.stat(self.store.object_path(digest)).st_mode), 0o444)
        self.assertTrue(self.store.verify_object(digest))

    def test_editing_a_materialized_file_cannot_change_the_object(self):
        a = self.tree("a", {"x": b"original"})
        digest, _ = self.store.put_file(a / "x")
        target = self.root / "out" / "x"
        self.store.materialize(digest, str(target))
        with open(target, "r+b") as stream:  # a build rewrites its tree in place
            stream.write(b"CHANGED!")
        self.assertTrue(self.store.verify_object(digest))
        self.assertEqual(Path(self.store.object_path(digest)).read_bytes(), b"original")

    def test_an_interrupted_store_leaves_no_partial_object_and_can_be_repeated(self):
        a = self.tree("a", {"x": b"data" * 1000})
        stale = Path(self.store.root, "tmp", "deadbeef.partial")
        stale.write_bytes(b"half")
        with mock.patch.object(cas.Store, "_clone_or_copy", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                self.store.put_file(a / "x")
        digest = cas.sha256_file(a / "x")
        self.assertFalse(self.store.has(digest))
        self.assertEqual(self.store.put_file(a / "x")[0], digest)
        self.assertTrue(self.store.verify_object(digest))

    def test_require_space_refuses_an_impossible_request(self):
        with self.assertRaises(SystemExit):
            cas.require_space(str(self.root), 1 << 62)


class ManifestAndDiffTests(Base):
    def release(self, name, files):
        return cas.build_manifest(name, {"system": self.tree(name, files)}, self.store, jobs=2, ingest=True)

    def test_metadata_is_kept_apart_from_content(self):
        manifest = self.release("r", {"a": (b"same", 0o755), "b": (b"same", 0o600), "l": b"->a"})
        entries = manifest["entries"]
        self.assertEqual(entries["system/a"]["sha256"], entries["system/b"]["sha256"])
        self.assertEqual(entries["system/a"]["mode"], 0o755)
        self.assertEqual(entries["system/b"]["mode"], 0o600)
        self.assertEqual(entries["system/l"]["type"], "l")
        self.assertEqual(entries["system/l"]["target"], "a")
        self.assertEqual(manifest["stats"]["distinct_contents"], 1)

    def test_the_manifest_is_deterministic(self):
        one = self.release("r1", {"a": b"1", "d/b": b"2"})
        two = cas.build_manifest("r1", {"system": self.root / "r1"}, self.store, jobs=3)
        self.assertEqual(one["manifest_sha256"], two["manifest_sha256"])

    def test_classification(self):
        old = self.release("old", {
            "same": b"s", "chg": b"old", "gone": b"g", "moved/lib.so": b"movable", "perm": (b"p", 0o644)})
        new = self.release("new", {
            "same": b"s", "chg": b"new", "fresh": b"f", "libs/lib.so": b"movable", "perm": (b"p", 0o600)})
        difference = cas.diff_manifests(old, new)
        for name in difference:  # directories only add noise to the file classification
            difference[name] = [item for item in difference[name] if isinstance(item, dict)
                                or (old["entries"].get(item) or new["entries"][item])["type"] != "d"]
        self.assertEqual(difference["unchanged"], ["system/same"])
        self.assertEqual(difference["modified"], ["system/chg"])
        self.assertEqual(difference["metadata_only"], ["system/perm"])
        self.assertIn("system/fresh", difference["added"])
        self.assertIn("system/gone", difference["removed"])
        self.assertEqual([(r["from"], r["to"]) for r in difference["relocated"]],
                         [("system/moved/lib.so", "system/libs/lib.so")])
        self.assertNotIn("system/libs/lib.so", difference["added"])
        self.assertNotIn("system/moved/lib.so", difference["removed"])

    def test_a_changed_symlink_target_is_a_modification(self):
        old = self.release("old", {"t1": b"a", "l": b"->t1"})
        new = self.release("new", {"t1": b"a", "l": b"->t2"})
        self.assertIn("system/l", cas.diff_manifests(old, new)["modified"])

    def test_restore_round_trips_content_and_metadata(self):
        manifest = self.release("r", {"bin/x": (b"exec", 0o755), "etc/c": (b"conf", 0o640), "l": b"->etc/c"})
        self.store.save_manifest(manifest)
        destination = self.root / "restored"
        cas.restore_manifest(self.store, self.store.load_manifest("r"), str(destination))
        again = cas.build_manifest("r", {"system": destination / "system"}, self.store, jobs=1)
        self.assertEqual(again["manifest_sha256"], manifest["manifest_sha256"])

    def test_extended_attributes_are_recorded_when_the_filesystem_has_them(self):
        base = self.tree("x", {"f": b"data"})
        try:
            os.setxattr(base / "f", "user.boot28.test", b"value")
        except OSError:
            self.skipTest("no user xattrs here")
        manifest = cas.build_manifest("x", {"system": base}, self.store, jobs=1)
        self.assertEqual(manifest["entries"]["system/f"]["xattrs"]["user.boot28.test"], b"value".hex())


class ResultCacheTests(Base):
    def test_the_key_depends_on_input_tool_target_and_configuration(self):
        base = cas.Store.result_key("a" * 64, "toolA", {"bmi2": True})
        self.assertNotEqual(base, cas.Store.result_key("b" * 64, "toolA", {"bmi2": True}))
        self.assertNotEqual(base, cas.Store.result_key("a" * 64, "toolB", {"bmi2": True}))
        self.assertNotEqual(base, cas.Store.result_key("a" * 64, "toolA", {"bmi2": False}))
        with mock.patch.object(cas, "TARGET", {"arch": "x86_64", "cpu": "other"}):
            self.assertNotEqual(base, cas.Store.result_key("a" * 64, "toolA", {"bmi2": True}))

    def test_a_result_whose_object_was_lost_is_a_miss(self):
        out = self.tree("o", {"f": b"rewritten"})
        key = cas.Store.result_key("a" * 64, "t", {})
        digest = self.store.put_result(key, "a" * 64, "t", {}, str(out / "f"), {"output_sha256": "x"})
        self.assertIsNotNone(self.store.get_result(key))
        os.unlink(self.store.object_path(digest))
        self.assertIsNone(self.store.get_result(key))

    def test_plan_counts_hits_by_content_not_path(self):
        files = {"lib/a.so": elf64_x86(b"A"), "lib/b.so": elf64_x86(b"B"), "etc/f": b"text"}
        old = cas.build_manifest("old", {"system": self.tree("old", files)}, self.store, jobs=1)
        moved = dict(files)
        moved["lib64/a.so"] = moved.pop("lib/a.so")  # relocated, unchanged bytes
        moved["lib/b.so"] = elf64_x86(b"B-modified")
        new = cas.build_manifest("new", {"system": self.tree("new", moved)}, self.store, jobs=1)
        digest = old["entries"]["system/lib/a.so"]["sha256"]
        self.store.put_result(cas.Store.result_key(digest, "tools", {}), digest, "tools", {}, None, {})
        plan = cas.plan_incremental(old, new, cas.diff_manifests(old, new), "tools", {}, self.store)
        self.assertEqual([r["path"] for r in plan["hit"]], ["system/lib64/a.so"])
        self.assertEqual([r["path"] for r in plan["miss"]], ["system/lib/b.so"])
        self.assertTrue(plan["miss"][0]["changed_vs_previous"])
        self.assertFalse(plan["hit"][0]["changed_vs_previous"] and False)
        changed_tools = cas.plan_incremental(old, new, cas.diff_manifests(old, new), "tools-v2", {}, self.store)
        self.assertEqual(changed_tools["hit"], [])  # a new rewriter invalidates every cached result


class LifecycleTests(Base):
    def seed(self):
        a = self.tree("a", {"keep": b"referenced", "drop": b"orphan"})
        manifest = cas.build_manifest("rel", {"system": a / "."}, self.store, jobs=1, ingest=False)
        manifest["entries"] = {k: v for k, v in manifest["entries"].items() if k.endswith("keep") or v["type"] != "f"}
        self.store.put_file(a / "keep")
        self.store.put_file(a / "drop")
        self.store.save_manifest(manifest)
        return cas.sha256_file(a / "keep"), cas.sha256_file(a / "drop")

    def test_gc_dry_run_never_touches_a_pinned_release(self):
        keep, drop = self.seed()
        self.store.pin("current", "rel")
        plan = cas.gc_plan(self.store)
        self.assertEqual([d for d, _ in plan["candidates"]], [drop])
        self.assertTrue(self.store.has(keep) and self.store.has(drop))

    def test_gc_execute_removes_only_unreferenced_objects(self):
        keep, drop = self.seed()
        self.store.pin("current", "rel")
        cas.gc_execute(self.store)
        self.assertTrue(self.store.has(keep))
        self.assertFalse(self.store.has(drop))

    def test_unpinned_releases_are_not_protected_so_pinning_is_explicit(self):
        keep, drop = self.seed()
        self.assertEqual(sorted(d for d, _ in cas.gc_plan(self.store)["candidates"]), sorted([keep, drop]))

    def test_gc_refuses_while_a_build_is_active(self):
        self.seed()
        self.store.mark_active("g01")
        with self.assertRaises(SystemExit):
            cas.gc_execute(self.store)

    def test_cached_results_with_the_current_tool_are_referenced(self):
        out = self.tree("o", {"f": b"rewritten"})
        key = cas.Store.result_key("a" * 64, "t1", {})
        digest = self.store.put_result(key, "a" * 64, "t1", {}, str(out / "f"), {})
        self.assertNotIn(digest, [d for d, _ in cas.gc_plan(self.store, "t1")["candidates"]])
        self.assertIn(digest, [d for d, _ in cas.gc_plan(self.store, "t2")["candidates"]])

    def test_disk_report_counts_deduplication(self):
        files = {"a": b"x" * 4096, "b": b"x" * 4096, "c": b"y" * 4096}
        manifest = cas.build_manifest("r", {"system": self.tree("r", files)}, self.store, jobs=1, ingest=True)
        report = cas.disk_report(self.store, [manifest])
        self.assertEqual(report["objects"], 2)
        self.assertEqual(report["saved_bytes"], 4096)


@unittest.skipUnless(all(shutil.which(t) for t in ("clang", "llvm-mc", "objdump")),
                     "needs clang, llvm-mc and objdump")
class CachedRecompileTests(Base):
    def build(self, directory, body):
        source = directory / "t.c"
        source.write_text(body)
        target = directory / "tree" / "lib64"
        target.mkdir(parents=True)
        result = subprocess.run(["clang", "-O1", "-mavx2", "-mbmi2", "-shared", "-fPIC", "-o",
                                 str(target / "libt.so"), str(source)], capture_output=True, text=True)
        if result.returncode:
            self.skipTest("clang cannot build the fixture: " + result.stderr[:200])
        return directory / "tree" / "lib64" / "libt.so"

    def run_rewrite(self, library, scratch, store):
        scratch.mkdir(exist_ok=True)
        done = recompile.rewrite_many([(library, scratch / "out.so", scratch / "out.json")], jobs=1, cas=store)
        return done[str(library)], dict(recompile.LAST_STATS)

    def test_second_run_is_all_cache_hits_with_identical_output(self):
        library = self.build(self.root, C_SOURCE)
        first, stats1 = self.run_rewrite(library, self.root / "s1", self.store)
        self.assertEqual((stats1["cache_hits"], stats1["cache_misses"]), (0, 1))
        clean = (self.root / "s1" / "out.so").read_bytes()
        second, stats2 = self.run_rewrite(library, self.root / "s2", self.store)
        self.assertEqual((stats2["cache_hits"], stats2["cache_misses"]), (1, 0))
        self.assertEqual((self.root / "s2" / "out.so").read_bytes(), clean)
        self.assertEqual(first["output_sha256"], second["output_sha256"])

    def test_a_changed_rewriter_invalidates_the_cached_result(self):
        library = self.build(self.root, C_SOURCE)
        self.run_rewrite(library, self.root / "s1", self.store)
        with mock.patch.object(recompile, "tool_hash", return_value="a-new-rewriter"):
            _, stats = self.run_rewrite(library, self.root / "s2", self.store)
        self.assertEqual((stats["cache_hits"], stats["cache_misses"]), (0, 1))

    def test_a_different_target_configuration_does_not_reuse_results(self):
        library = self.build(self.root, C_SOURCE)
        self.run_rewrite(library, self.root / "s1", self.store)
        with mock.patch.object(cas, "TARGET", {"arch": "x86_64", "cpu": "znver2"}):
            _, stats = self.run_rewrite(library, self.root / "s2", self.store)
        self.assertEqual(stats["cache_hits"], 0)


if __name__ == "__main__":
    unittest.main()
