"""Tests for scripts/boot28-isa-guard-scan.py using libraries compiled at test time.

Two shared objects model the cases found in real Ruby and project BoringSSL
builds: one carries AVX2 inside an exported function (a compiled CPU baseline),
the other keeps SHA-NI in an internal routine and calls it only after testing a
CPUID capability bit.
"""

from pathlib import Path
import importlib.util
import shutil
import sys
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/boot28-isa-guard-scan.py"

BASELINE_SOURCE = r"""
int api_sum(const int *values) {
    int result;
    __asm__ volatile("vpaddd %%ymm0, %%ymm1, %%ymm2" ::: "xmm0", "xmm1", "xmm2");
    result = values[0];
    return result;
}
"""

DISPATCH_SOURCE = r"""
extern unsigned capability_word(void);

__attribute__((noinline)) static void block_shani(void) {
    __asm__ volatile("sha256rnds2 %%xmm0, %%xmm1, %%xmm2" ::: "xmm0", "xmm1", "xmm2");
}

__attribute__((noinline)) static void block_generic(void) {
    __asm__ volatile("paddd %%xmm1, %%xmm2" ::: "xmm1", "xmm2");
}

void api_hash(void) {
    if (capability_word() & 0x20000000u)
        block_shani();
    else
        block_generic();
}

unsigned capability_word(void) { return 0; }
"""


def capstone_available() -> bool:
    return importlib.util.find_spec("capstone") is not None


def load_tool():
    spec = importlib.util.spec_from_file_location("boot28_isa_guard_scan", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@unittest.skipUnless(shutil.which("cc") and capstone_available(),
                     "needs a C compiler and capstone (scripts/requirements-isa-audit.txt)")
class GuardScanTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tool = load_tool()
        cls.profile = cls.tool.AUDIT.default_profile()
        cls.tmp = tempfile.TemporaryDirectory()
        cls.libs = {}
        for name, source in (("baseline", BASELINE_SOURCE), ("dispatch", DISPATCH_SOURCE)):
            src = Path(cls.tmp.name) / f"{name}.c"
            src.write_text(source)
            out = Path(cls.tmp.name) / f"lib{name}.so"
            subprocess.run(["cc", "-O1", "-shared", "-fPIC", "-fno-inline", "-o", str(out),
                            str(src)], check=True)
            cls.libs[name] = out

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_avx2_inside_exported_function_is_a_baseline_finding(self):
        report = self.tool.scan(self.libs["baseline"], self.profile)
        names = {item["symbol"]: item for item in report["baseline_functions"]}
        self.assertIn("api_sum", names)
        self.assertEqual(names["api_sum"]["features"], ["AVX2"])

    def test_cpuid_dispatched_internal_routine_is_not_baseline(self):
        report = self.tool.scan(self.libs["dispatch"], self.profile)
        self.assertEqual(report["baseline_functions"], [])
        routines = [r for r in report["routines"] if "SHA_NI" in r["features"]]
        self.assertEqual(len(routines), 1)
        self.assertEqual(routines[0]["verdict"], "guarded")

    def test_generic_code_is_not_reported(self):
        report = self.tool.scan(self.libs["dispatch"], self.profile)
        for routine in report["routines"]:
            self.assertIn("SHA_NI", routine["features"])

    def test_command_line_fails_only_on_baseline(self):
        python = sys.executable
        bad = subprocess.run([python, str(SCRIPT), "--fail-on-baseline", str(self.libs["baseline"])],
                             capture_output=True, text=True)
        good = subprocess.run([python, str(SCRIPT), "--fail-on-baseline", str(self.libs["dispatch"])],
                              capture_output=True, text=True)
        self.assertEqual(bad.returncode, 1, bad.stdout + bad.stderr)
        self.assertIn("BASELINE", bad.stdout)
        self.assertEqual(good.returncode, 0, good.stdout + good.stderr)


class FeatureTestHeuristicTests(unittest.TestCase):
    """Mask rules that decide whether a TEST/BT/AND looks like a CPUID bit test."""

    @unittest.skipUnless(capstone_available(), "needs capstone")
    def test_masks(self):
        import capstone
        tool = load_tool()
        md = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_64)
        md.detail = True

        def first(code: bytes):
            return next(md.disasm(code, 0x1000))

        self.assertTrue(tool.is_feature_test(first(bytes.fromhex("a900000020"))))  # test eax,0x20000000
        self.assertFalse(tool.is_feature_test(first(bytes.fromhex("a83f"))))        # test al,0x3f (alignment)
        self.assertFalse(tool.is_feature_test(first(bytes.fromhex("4883e4c0"))))    # and rsp,-0x40
        self.assertTrue(tool.is_feature_test(first(bytes.fromhex("0fa2"))))         # cpuid


if __name__ == "__main__":
    unittest.main()
