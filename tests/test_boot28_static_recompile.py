"""The static recompiler driver must find every x86-64 ELF, never treat a failed scan as clean, and gate leftovers.

Discovery, caching and the gate are tested without any toolchain. One test builds a small shared object with
BMI2 and AVX2 code and runs the whole path (scan, parallel rewrite, ledger, gate); it skips itself where clang,
llvm-mc or objdump are missing.
"""
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

import boot28_static_recompile as recompile  # noqa: E402


def elf_header(machine=62, elf_class=2, endian=1):
    head = bytearray(64)
    head[:4] = b"\x7fELF"
    head[4], head[5], head[6] = elf_class, endian, 1
    struct.pack_into("<H", head, 18, machine)
    return bytes(head)


def module_with_symbol(name, defined=True, kind=11):
    """A minimal ELF64 shared object whose symbol table (kind 11 = .dynsym, 2 = .symtab) holds `name`."""
    strtab = b"\x00" + name + b"\x00"
    symbols = b"\x00" * 24 + struct.pack("<IBBHQQ", 1, 0x12, 0, 7 if defined else 0, 0x1000, 16)
    head = bytearray(elf_header())
    struct.pack_into("<H", head, 16, 3)  # ET_DYN
    data_at = 64
    strtab_at = data_at
    symbols_at = strtab_at + len(strtab)
    shoff = symbols_at + len(symbols)
    struct.pack_into("<Q", head, 0x28, shoff)
    struct.pack_into("<HHH", head, 0x3A, 64, 3, 0)
    sections = b"\x00" * 64
    sections += struct.pack("<IIQQQQIIQQ", 0, 3, 0, 0, strtab_at, len(strtab), 0, 0, 1, 0)
    sections += struct.pack("<IIQQQQIIQQ", 0, kind, 0, 0, symbols_at, len(symbols), 1, 1, 8, 24)
    return bytes(head) + strtab + symbols + sections


def entry(path, left=0, bmi2=0, found=10):
    return {"path": path, "status": "rewritten", "input_sha256": "a", "output_sha256": "b",
            "sites_found": found, "rewritten_by_stub": found - left, "rewritten_in_place": 0,
            "left_for_emulator": left, "left_by_reason": {}, "remaining_bmi2": bmi2,
            "remaining_avx2": left}


class DiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="recompile-test."))
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)

    def write(self, name, data):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def test_only_x86_64_elf64_regular_files_are_listed(self):
        self.write("lib64/a.so", elf_header())
        self.write("bin/tool", elf_header())
        self.write("lib/arm.so", elf_header(machine=183))
        self.write("lib/old.so", elf_header(elf_class=1))
        self.write("lib/big.so", elf_header(endian=2))
        self.write("etc/readme.txt", b"hello")
        self.write("etc/tiny", b"\x7fELF")
        os.symlink("a.so", self.root / "lib64" / "link.so")
        self.assertEqual(recompile.elf_files(self.root), ["bin/tool", "lib64/a.so"])

    def test_freestanding_images_are_left_out(self):
        def image(e_type, segments):
            head = bytearray(elf_header())
            head += b"\x00" * (64 - len(head))
            struct.pack_into("<H", head, 16, e_type)
            struct.pack_into("<Q", head, 0x20, 64)
            struct.pack_into("<HH", head, 0x36, 56, len(segments))
            for kind in segments:
                head += struct.pack("<II", kind, 5) + b"\x00" * 48
            return bytes(head)
        self.write("etc/vm/guest.elf", image(2, [1, 0x6474E551]))  # static EXEC, LOAD + GNU_STACK: firmware
        self.write("bin/static_tool", image(2, [1, 3, 2]))     # EXEC with an interpreter: a process
        self.write("lib64/b.so", image(3, [1, 2]))             # shared object
        self.write("bin/snapuserd", image(2, [6, 1, 4, 7, 0x6474E551]))  # static bionic executable: a process
        self.assertEqual(recompile.elf_files(self.root), ["bin/snapuserd", "bin/static_tool", "lib64/b.so"])
        self.assertEqual(recompile.freestanding_images(self.root), ["etc/vm/guest.elf"])

    def test_modules_that_check_their_own_integrity_are_left_out(self):
        self.write("lib64/libcrypto.so", module_with_symbol(b"BORINGSSL_integrity_test"))
        self.write("lib64/libstatic.so", module_with_symbol(b"BORINGSSL_integrity_test", kind=2))
        self.write("bin/self_test", module_with_symbol(b"BORINGSSL_integrity_test", defined=False))
        self.write("lib64/libother.so", module_with_symbol(b"BORINGSSL_integrity_test_x"))
        self.assertEqual(recompile.elf_files(self.root), ["bin/self_test", "lib64/libother.so"])
        self.assertEqual(recompile.integrity_checked_modules(self.root),
                         ["lib64/libcrypto.so", "lib64/libstatic.so"])

    def test_rewriter_refuses_an_integrity_checked_module(self):
        module = self.write("lib64/libcrypto.so", module_with_symbol(b"BORINGSSL_integrity_test"))
        with self.assertRaises(SystemExit) as raised:
            recompile.rewrite_many([(module, self.root / "out.so", self.root / "out.json")], jobs=1)
        self.assertIn("libcrypto.so", str(raised.exception))
        self.assertFalse((self.root / "out.so").exists())

    def test_hard_links_are_listed_once(self):
        first = self.write("lib64/a.so", elf_header())
        os.link(first, self.root / "lib64" / "b.so")
        self.assertEqual(len(recompile.elf_files(self.root)), 1)

    def test_scratch_names_are_unique_per_path(self):
        self.assertNotEqual(recompile.scratch_name("system/lib64/libz.so"),
                            recompile.scratch_name("system/lib64/vndk/libz.so"))
        self.assertNotIn("/", recompile.scratch_name("system/lib64/libz.so"))

    def test_find_targets_reports_only_files_with_sites(self):
        self.write("lib64/clean.so", elf_header() + b"1")
        self.write("lib64/dirty.so", elf_header() + b"2")

        def count(path, cache_dir, tools):
            return (7 if path.endswith("dirty.so") else 0), "sha-" + os.path.basename(path)

        with mock.patch.object(recompile, "_count_sites", count):
            found = recompile.find_targets(self.root, jobs=1)
        self.assertEqual(found, {"lib64/dirty.so": {"sites": 7, "sha256": "sha-dirty.so"}})

    def test_a_failed_scan_is_an_error_not_a_clean_file(self):
        self.write("lib64/broken.so", elf_header())

        def count(path, cache_dir, tools):
            raise RuntimeError("objdump died")

        with mock.patch.object(recompile, "_count_sites", count):
            with self.assertRaises(SystemExit) as raised:
                recompile.find_targets(self.root, jobs=1)
        self.assertIn("lib64/broken.so", str(raised.exception))
        self.assertIn("objdump died", str(raised.exception))

    def test_scan_results_are_cached_by_file_and_tool_hash(self):
        path = self.write("lib64/a.so", elf_header() + b"x")
        cache = self.root / "cache"
        calls = []

        def fake_sites(source, want_bmi2, want_avx2):
            calls.append(source)
            return [1, 2, 3]

        with mock.patch("boot28_ndk_isa_rewrite.find_sites", fake_sites):
            first = recompile._count_sites(str(path), str(cache), recompile.tool_hash())
            second = recompile._count_sites(str(path), str(cache), recompile.tool_hash())
            path.write_bytes(elf_header() + b"changed")
            third = recompile._count_sites(str(path), str(cache), recompile.tool_hash())
        self.assertEqual(first[0], 3)
        self.assertEqual(second, first)
        self.assertEqual(len(calls), 2, "the unchanged file must come from the cache")
        self.assertNotEqual(third[1], first[1])


class GateTests(unittest.TestCase):
    def ledger(self, *entries):
        return recompile.make_ledger("system", list(entries))

    def test_summary_totals(self):
        summary = self.ledger(entry("a", left=2), entry("b", left=0)).get("summary")
        self.assertEqual((summary["sites_found"], summary["left_for_emulator"],
                          summary["files_with_residual"]), (20, 2, 1))

    def test_leftover_bmi2_always_fails(self):
        problems = recompile.check_ledger(self.ledger(entry("a", bmi2=1)))
        self.assertEqual(len(problems), 1)
        self.assertIn("BMI2", problems[0])

    def test_without_a_baseline_residual_avx2_is_reported_not_failed(self):
        self.assertEqual(recompile.check_ledger(self.ledger(entry("a", left=9))), [])

    def test_baseline_is_a_ceiling_per_file(self):
        ledger = self.ledger(entry("a", left=4), entry("b", left=1))
        baseline = recompile.residual_baseline(ledger)
        self.assertEqual(baseline["residual"], {"a": 4, "b": 1})
        self.assertEqual(recompile.check_ledger(ledger, baseline), [])
        better = self.ledger(entry("a", left=2), entry("b", left=0))
        self.assertEqual(recompile.check_ledger(better, baseline), [])
        worse = self.ledger(entry("a", left=5), entry("b", left=1))
        self.assertEqual(len(recompile.check_ledger(worse, baseline)), 1)

    def test_a_new_file_with_residual_fails_against_a_baseline(self):
        baseline = {"residual": {"a": 4}}
        problems = recompile.check_ledger(self.ledger(entry("a", left=4), entry("new", left=1)), baseline)
        self.assertEqual(len(problems), 1)
        self.assertIn("new", problems[0])
        self.assertIn("baseline allows 0", problems[0])

    def test_merged_ledger_prefixes_the_partition(self):
        merged = recompile.merge_ledgers([
            recompile.make_ledger("system", [entry("lib64/a.so")]),
            recompile.make_ledger("vendor", [entry("lib64/a.so")])])
        self.assertEqual([e["path"] for e in merged["files"]], ["system:lib64/a.so", "vendor:lib64/a.so"])

    def test_integrity_checked_modules_are_recorded_and_never_rewritten(self):
        clean = recompile.make_ledger("vendor", [entry("lib64/libssl.so")], ["lib64/libcrypto.so"])
        self.assertEqual(clean["unmodified_integrity_modules"], ["lib64/libcrypto.so"])
        self.assertEqual(recompile.check_ledger(clean), [])
        broken = recompile.make_ledger("vendor", [entry("lib64/libcrypto.so")], ["lib64/libcrypto.so"])
        problems = recompile.check_ledger(broken)
        self.assertEqual(len(problems), 1)
        self.assertIn("checks its own integrity", problems[0])
        merged = recompile.merge_ledgers([recompile.make_ledger("system", [], ["lib64/libcrypto.so"]), broken])
        self.assertEqual(merged["unmodified_integrity_modules"],
                         ["system:lib64/libcrypto.so", "vendor:lib64/libcrypto.so"])
        self.assertEqual(len(recompile.check_ledger(merged)), 1)

    def test_cli_check_exit_status(self):
        with tempfile.TemporaryDirectory() as directory:
            good, bad = Path(directory, "good.json"), Path(directory, "bad.json")
            good.write_text(json.dumps(self.ledger(entry("a", left=1))))
            bad.write_text(json.dumps(self.ledger(entry("a", bmi2=2))))
            run = lambda path: subprocess.run([sys.executable, str(SCRIPTS / "boot28_static_recompile.py"),
                                               "check", str(path)], capture_output=True, text=True)
            self.assertEqual(run(good).returncode, 0)
            failed = run(bad)
            self.assertEqual(failed.returncode, 1)
            self.assertIn("FAIL", failed.stdout)


C_SOURCE = r"""
#include <immintrin.h>
#include <stdint.h>
__attribute__((noinline)) void add8(const uint32_t *a, const uint32_t *b, uint32_t *o) {
    _mm256_storeu_si256((__m256i *)o, _mm256_add_epi32(_mm256_loadu_si256((const __m256i *)a),
                                                       _mm256_loadu_si256((const __m256i *)b)));
}
__attribute__((noinline)) uint32_t low(uint32_t v, uint32_t n) { return _bzhi_u32(v, n); }
"""


@unittest.skipUnless(all(shutil.which(t) for t in ("clang", "llvm-mc", "objdump")),
                     "needs clang, llvm-mc and objdump")
class EndToEndTests(unittest.TestCase):
    def test_scan_rewrite_ledger_and_gate(self):
        with tempfile.TemporaryDirectory() as directory:
            tree = Path(directory, "tree")
            (tree / "lib64").mkdir(parents=True)
            source = Path(directory, "t.c")
            source.write_text(C_SOURCE)
            build = subprocess.run(["clang", "-O1", "-mavx2", "-mbmi2", "-shared", "-fPIC", "-o",
                                    str(tree / "lib64" / "libt.so"), str(source)],
                                   capture_output=True, text=True)
            if build.returncode:
                self.skipTest("clang cannot build the fixture: " + build.stderr[:200])
            found = recompile.find_targets(tree, jobs=2)
            self.assertEqual(list(found), ["lib64/libt.so"])
            scratch = Path(directory, "scratch")
            scratch.mkdir()
            name = "lib64/libt.so"
            done = recompile.rewrite_many(
                [(tree / name, scratch / recompile.scratch_name(name),
                  scratch / (recompile.scratch_name(name) + ".json"))], jobs=2)
            record = done[str(tree / name)]
            ledger = recompile.make_ledger("system", [recompile.ledger_entry(name, record, "rewritten")])
            self.assertEqual(recompile.check_ledger(ledger), [])
            self.assertEqual(ledger["summary"]["remaining_bmi2"], 0)
            self.assertGreater(ledger["summary"]["sites_found"], 0)
            # A four-byte encoding (vpaddd with a memory operand) cannot hold a five-byte jump, so it stays
            # for the emulator; the ledger must count it as residual and nothing else may be left.
            self.assertEqual(ledger["summary"]["left_for_emulator"],
                             ledger["summary"]["sites_found"] - ledger["summary"]["rewritten_by_stub"]
                             - ledger["summary"]["rewritten_in_place"])
            shutil.copy(scratch / recompile.scratch_name(name), tree / name)
            again = recompile.find_targets(tree, jobs=1, cache_dir=str(Path(directory, "c")))
            self.assertLessEqual(again.get(name, {}).get("sites", 0), ledger["summary"]["left_for_emulator"])
            self.assertLess(again.get(name, {}).get("sites", 0), found[name]["sites"])


if __name__ == "__main__":
    unittest.main()
