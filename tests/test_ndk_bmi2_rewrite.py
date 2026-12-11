"""The Jaguar BMI2 rewriter must remove every BMI2 instruction and change no behaviour.

A small shared object is compiled with -mbmi2, rewritten, and then the original and the rewritten
copy are loaded side by side and compared on random inputs. Needs clang, llvm-mc and a BMI2 host CPU,
so each test skips itself where those are missing.
"""
import ctypes
import os
from pathlib import Path
import random
import shutil
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

C_SOURCE = r"""
#include <immintrin.h>
#include <stdint.h>
__attribute__((noinline)) uint64_t shl64(uint64_t x, uint64_t n) { return x << (n & 63); }
__attribute__((noinline)) uint64_t shr64(uint64_t x, uint64_t n) { return x >> (n & 63); }
__attribute__((noinline)) int64_t sar64(int64_t x, uint64_t n) { return x >> (n & 63); }
__attribute__((noinline)) uint32_t shl32(uint32_t x, uint32_t n) { return x << (n & 31); }
__attribute__((noinline)) int32_t sar32(int32_t x, uint32_t n) { return x >> (n & 31); }
__attribute__((noinline)) uint64_t bzhi64(uint64_t x, uint64_t n) { return _bzhi_u64(x, n); }
__attribute__((noinline)) uint32_t bzhi32(uint32_t x, uint32_t n) { return _bzhi_u32(x, n); }
__attribute__((noinline)) uint64_t rorx64(uint64_t x) { return (x >> 13) | (x << 51); }
__attribute__((noinline)) uint32_t rorx32(uint32_t x) { return (x >> 7) | (x << 25); }
__attribute__((noinline)) uint64_t mulx_hi(uint64_t a, uint64_t b) { unsigned long long hi; _mulx_u64(a, b, &hi); return hi; }
__attribute__((noinline)) uint64_t mulx_lo(uint64_t a, uint64_t b) { unsigned long long hi; return _mulx_u64(a, b, &hi); }
__attribute__((noinline)) uint64_t mixed(const uint64_t *v, int n, uint64_t k) {
    uint64_t acc = 0, c = 0;
    for (int i = 0; i < n; i++) { acc += (v[i] << (k & 63)) ^ (v[i] >> ((k + i) & 63)); c += (acc < v[i]); }
    return acc + c;
}
"""


def _tools_available():
    return all(shutil.which(name) for name in ("clang", "llvm-mc", "objdump")) and (
        shutil.which("objcopy") or shutil.which("llvm-objcopy")) and (
        shutil.which("nm") or shutil.which("llvm-nm"))


def _host_has_bmi2():
    try:
        return " bmi2" in Path("/proc/cpuinfo").read_text()
    except OSError:
        return False


@unittest.skipUnless(sys.platform.startswith("linux") and _tools_available() and _host_has_bmi2(),
                     "needs Linux, clang, llvm-mc, binutils and a BMI2 CPU")
class RewriteTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import boot28_ndk_bmi2_rewrite as rewrite
        cls.rewrite = rewrite
        cls.work = tempfile.mkdtemp(prefix="bmi2test-")
        source = Path(cls.work, "t.c")
        source.write_text(C_SOURCE)
        cls.original = Path(cls.work, "orig.so")
        subprocess.run(["clang", "-O2", "-mbmi2", "-shared", "-fPIC", "-o", str(cls.original),
                        str(source)], check=True)
        cls.rewritten = Path(cls.work, "new.so")
        cls.report = rewrite.rewrite(str(cls.original), str(cls.rewritten),
                                     str(Path(cls.work, "report.json")))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.work, ignore_errors=True)

    def test_fixture_really_contains_bmi2(self):
        self.assertGreaterEqual(self.rewrite.count_bmi2(self.original), 8)

    def test_no_bmi2_left_and_nothing_skipped(self):
        self.assertEqual(self.rewrite.count_bmi2(self.rewritten), 0)
        self.assertEqual(self.report["sites_skipped"], [])
        self.assertEqual(self.report["sites_found"], self.report["sites_rewritten"])
        self.assertEqual(self.report["bmi2_instructions_remaining"], 0)

    def test_rewrite_is_deterministic(self):
        again = Path(self.work, "again.so")
        self.rewrite.rewrite(str(self.original), str(again), None)
        self.assertEqual(again.read_bytes(), self.rewritten.read_bytes())

    def test_behaviour_is_identical(self):
        old, new = ctypes.CDLL(str(self.original)), ctypes.CDLL(str(self.rewritten))
        u64, u32, i64, i32 = ctypes.c_uint64, ctypes.c_uint32, ctypes.c_int64, ctypes.c_int32
        signatures = {
            "shl64": (u64, [u64, u64]), "shr64": (u64, [u64, u64]), "sar64": (i64, [i64, u64]),
            "shl32": (u32, [u32, u32]), "sar32": (i32, [i32, u32]),
            "bzhi64": (u64, [u64, u64]), "bzhi32": (u32, [u32, u32]),
            "rorx64": (u64, [u64]), "rorx32": (u32, [u32]),
            "mulx_hi": (u64, [u64, u64]), "mulx_lo": (u64, [u64, u64]),
        }
        rng = random.Random(7)
        edge = [0, 1, 2, 31, 32, 33, 63, 64, 65, 255, 256, 2**31, 2**32 - 1, 2**63, 2**64 - 1]
        for name, (restype, argtypes) in signatures.items():
            for library in (old, new):
                function = getattr(library, name)
                function.restype, function.argtypes = restype, argtypes
            for _ in range(400):
                args = []
                for argtype in argtypes:
                    value = rng.choice(edge) if rng.random() < 0.4 else rng.getrandbits(64)
                    args.append(value if argtype in (u64, u32) else
                                value & 0x7FFFFFFF if argtype is i32 else value & 0x7FFFFFFFFFFFFFFF)
                self.assertEqual(getattr(old, name)(*args), getattr(new, name)(*args),
                                 (name, args))
        values = (u64 * 9)(*[rng.getrandbits(64) for _ in range(9)])
        for k in (0, 1, 13, 63, 64, 200):
            for library in (old, new):
                library.mixed.restype = u64
                library.mixed.argtypes = [ctypes.c_void_p, ctypes.c_int, u64]
            self.assertEqual(old.mixed(values, 9, k), new.mixed(values, 9, k))


@unittest.skipUnless(sys.platform.startswith("linux") and _tools_available() and _host_has_bmi2(),
                     "needs Linux, clang, llvm-mc, binutils and a BMI2 CPU")
class StubSelfTest(unittest.TestCase):
    def test_every_stub_matches_the_real_instruction(self):
        result = subprocess.run([sys.executable, "-B", str(SCRIPTS / "boot28_ndk_bmi2_selftest.py"),
                                 "--quick"], capture_output=True, text=True, timeout=900)
        self.assertEqual(result.returncode, 0, result.stdout[-800:] + result.stderr[-800:])
        self.assertIn("mismatches=0", result.stdout)
        # Addresses built from rax, rcx or rdx, which the stubs spill, must be rewritten, not skipped.
        self.assertIn("skipped=0", result.stdout)


class RipRelativeSourceTest(unittest.TestCase):
    """shlx/shrx/bzhi/mulx may take a rip-relative memory source; the stub reads it from the original address."""

    def setUp(self):
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
        import boot28_ndk_bmi2_stubs as stubs
        self.stubs = stubs

    def test_shlx_with_rip_relative_source_uses_the_original_target(self):
        lines = self.stubs.gen_any("shlx", ["%r15d", "0x2659e(%rip)", "%edi"], 0x58b28)
        self.assertIn("mov {RIP:363304:r},%eax", lines)
        self.assertIn("shl %cl,%eax", lines)

    def test_rip_relative_source_is_supported_for_every_bmi2_form(self):
        for op, operands in (("shrx", ["%rax", "0x7e4d(%rip)", "%rax"]),
                             ("sarx", ["%rcx", "0x10(%rip)", "%rdx"]),
                             ("bzhi", ["%rcx", "0x10(%rip)", "%rdx"]),
                             ("mulx", ["0x10(%rip)", "%rax", "%rdx"])):
            lines = self.stubs.gen_any(op, operands, 0x1000)
            self.assertTrue(any("{RIP:4096:r}" in line for line in lines), op)

    def test_rip_relative_source_without_a_target_is_refused_not_miscompiled(self):
        with self.assertRaises(self.stubs.Unsupported):
            self.stubs.gen_any("shlx", ["%r15d", "0x2659e(%rip)", "%edi"])


if __name__ == "__main__":
    unittest.main()
