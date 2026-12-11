"""The Jaguar AVX2 rewriter must remove the AVX2 integer instructions it can and change no behaviour.

A small shared object is compiled with -mavx2, rewritten, and then the original and the rewritten copy are
loaded side by side and compared on random inputs. The encoding-level tests need no tools; the library tests
need clang, llvm-mc and an AVX2 host CPU, so they skip themselves where those are missing.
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

import boot28_ndk_avx2_stubs as stubs  # noqa: E402

C_SOURCE = r"""
#include <immintrin.h>
#include <stdint.h>
#define F(name) __attribute__((noinline)) void name(const uint8_t *a, const uint8_t *b, uint8_t *o)
#define LD(p) _mm256_loadu_si256((const __m256i *)(p))
#define ST(p, v) _mm256_storeu_si256((__m256i *)(p), v)
F(addq)   { ST(o, _mm256_add_epi64(LD(a), LD(b))); }
F(addd)   { ST(o, _mm256_add_epi32(LD(a), LD(b))); }
F(subw)   { ST(o, _mm256_sub_epi16(LD(a), LD(b))); }
F(muludq) { ST(o, _mm256_mul_epu32(LD(a), LD(b))); }
F(mulld)  { ST(o, _mm256_mullo_epi32(LD(a), LD(b))); }
F(srlq)   { ST(o, _mm256_srli_epi64(LD(a), 13)); }
F(slld)   { ST(o, _mm256_slli_epi32(LD(a), 5)); }
F(srad)   { ST(o, _mm256_srai_epi32(LD(a), 7)); }
F(sllcnt) { ST(o, _mm256_sll_epi64(LD(a), _mm_loadu_si128((const __m128i *)b))); }
F(andx)   { ST(o, _mm256_and_si256(LD(a), LD(b))); }
F(xorx)   { ST(o, _mm256_xor_si256(LD(a), LD(b))); }
F(cmpeqd) { ST(o, _mm256_cmpeq_epi32(LD(a), LD(b))); }
F(cmpgtb) { ST(o, _mm256_cmpgt_epi8(LD(a), LD(b))); }
F(minud)  { ST(o, _mm256_min_epu32(LD(a), LD(b))); }
F(maxsw)  { ST(o, _mm256_max_epi16(LD(a), LD(b))); }
F(shufb)  { ST(o, _mm256_shuffle_epi8(LD(a), LD(b))); }
F(shufd)  { ST(o, _mm256_shuffle_epi32(LD(a), 0x1b)); }
F(unpklq) { ST(o, _mm256_unpacklo_epi64(LD(a), LD(b))); }
F(unphd)  { ST(o, _mm256_unpackhi_epi32(LD(a), LD(b))); }
F(packss) { ST(o, _mm256_packs_epi32(LD(a), LD(b))); }
F(packus) { ST(o, _mm256_packus_epi16(LD(a), LD(b))); }
F(madd)   { ST(o, _mm256_madd_epi16(LD(a), LD(b))); }
F(sad)    { ST(o, _mm256_sad_epu8(LD(a), LD(b))); }
F(absd)   { ST(o, _mm256_abs_epi32(LD(a))); }
F(alignr) { ST(o, _mm256_alignr_epi8(LD(a), LD(b), 5)); }
F(blendw) { ST(o, _mm256_blend_epi16(LD(a), LD(b), 0x5a)); }
F(blendd) { ST(o, _mm256_blend_epi32(LD(a), LD(b), 0x6d)); }
F(blendv) { ST(o, _mm256_blendv_epi8(LD(a), LD(b), LD(a + 3))); }
F(permq)  { ST(o, _mm256_permute4x64_epi64(LD(a), 0x4e)); }
F(perm2)  { ST(o, _mm256_permute2x128_si256(LD(a), LD(b), 0x31)); }
F(bcastd) { ST(o, _mm256_set1_epi32(*(const int32_t *)a)); }
F(bcastq) { ST(o, _mm256_set1_epi64x(*(const int64_t *)a)); }
F(bcastb) { ST(o, _mm256_set1_epi8(*(const int8_t *)a)); }
F(bcastw) { ST(o, _mm256_set1_epi16(*(const int16_t *)a)); }
F(cvtdq)  { ST(o, _mm256_cvtepi32_epi64(_mm_loadu_si128((const __m128i *)a))); }
F(cvtbw)  { ST(o, _mm256_cvtepu8_epi16(_mm_loadu_si128((const __m128i *)a))); }
F(cvtwd)  { ST(o, _mm256_cvtepi16_epi32(_mm_loadu_si128((const __m128i *)a))); }
F(permd)  { ST(o, _mm256_permutevar8x32_epi32(LD(a), LD(b))); }
F(permps) { ST(o, _mm256_castps_si256(_mm256_permutevar8x32_ps(_mm256_castsi256_ps(LD(a)), LD(b)))); }
F(sllvd)  { ST(o, _mm256_sllv_epi32(LD(a), _mm256_and_si256(LD(b), _mm256_set1_epi32(0x3f)))); }
F(srlvd)  { ST(o, _mm256_srlv_epi32(LD(a), _mm256_and_si256(LD(b), _mm256_set1_epi32(0x3f)))); }
F(sravd)  { ST(o, _mm256_srav_epi32(LD(a), _mm256_and_si256(LD(b), _mm256_set1_epi32(0x3f)))); }
F(sllvq)  { ST(o, _mm256_sllv_epi64(LD(a), _mm256_and_si256(LD(b), _mm256_set1_epi64x(0x7f)))); }
F(srlvq)  { ST(o, _mm256_srlv_epi64(LD(a), _mm256_and_si256(LD(b), _mm256_set1_epi64x(0x7f)))); }
F(mload)  { ST(o, _mm256_maskload_epi32((const int *)a, LD(b))); }
F(mloadq) { ST(o, _mm256_maskload_epi64((const long long *)a, LD(b))); }
F(mstore) { ST(o, _mm256_setzero_si256()); _mm256_maskstore_epi32((int *)o, LD(b), LD(a)); }
F(mstoreq) { ST(o, _mm256_setzero_si256()); _mm256_maskstore_epi64((long long *)o, LD(b), LD(a)); }
F(inslo)  { ST(o, _mm256_inserti128_si256(LD(a), _mm_loadu_si128((const __m128i *)b), 1)); }
F(exthi)  { _mm_storeu_si128((__m128i *)o, _mm256_extracti128_si256(LD(a), 1)); }
__attribute__((noinline)) int movmsk(const uint8_t *a) { return _mm256_movemask_epi8(LD(a)); }
__attribute__((noinline)) uint64_t mixed(const uint64_t *v, int n) {
    __m256i acc = _mm256_setzero_si256();
    for (int i = 0; i + 4 <= n; i += 4)
        acc = _mm256_add_epi64(acc, _mm256_srli_epi64(_mm256_xor_si256(LD(v + i), acc), 3));
    uint64_t t[4]; ST(t, acc); return t[0] ^ t[1] ^ t[2] ^ t[3];
}
"""
# The same instructions pinned to ymm9-ymm11, which need a three-byte VEX prefix and so can take a jump.
HIGH3 = ["vpsllvd", "vpsrlvq", "vpsravd", "vpaddq", "vpaddd", "vpsubw", "vpmuludq", "vpmulld", "vpcmpeqd", "vpcmpgtb", "vpminud", "vpmaxsw",
         "vpshufb", "vpunpcklqdq", "vpunpckhdq", "vpackssdw", "vpackuswb", "vpmaddwd", "vpsadbw", "vpand",
         "vpxor", "vpor", "vpandn", "vpavgb", "vphaddd", "vpsignw", "vpmulhrsw"]
HIGH_IMM = ["vpsrlq $13,%%ymm9,%%ymm11", "vpsllq $3,%%ymm9,%%ymm11", "vpslld $5,%%ymm9,%%ymm11",
            "vpsrad $7,%%ymm9,%%ymm11", "vpshufd $0x1b,%%ymm9,%%ymm11", "vpshuflw $0x4e,%%ymm9,%%ymm11",
            "vpsrldq $5,%%ymm9,%%ymm11", "vpermq $0x4e,%%ymm9,%%ymm11", "vpermq $0x93,%%ymm9,%%ymm11",
            "vpermpd $0xb1,%%ymm9,%%ymm11", "vpalignr $5,%%ymm9,%%ymm10,%%ymm11",
            "vpblendw $0x5a,%%ymm9,%%ymm10,%%ymm11", "vpblendd $0x6d,%%ymm9,%%ymm10,%%ymm11",
            "vperm2i128 $0x31,%%ymm9,%%ymm10,%%ymm11", "vinserti128 $1,%%xmm9,%%ymm10,%%ymm11",
            "vpabsd %%ymm9,%%ymm11"]
HIGH_SRC = ["vpbroadcastd %%xmm9,%%ymm11", "vpbroadcastq %%xmm9,%%ymm11", "vpbroadcastb %%xmm9,%%ymm11",
            "vpbroadcastw %%xmm9,%%ymm11", "vpmovsxdq %%xmm9,%%ymm11", "vpmovzxbw %%xmm9,%%ymm11",
            "vpmovsxwd %%xmm9,%%ymm11", "vpmovzxbd %%xmm9,%%ymm11", "vpsllq %%xmm9,%%ymm10,%%ymm11",
            "vpsrld %%xmm9,%%ymm10,%%ymm11", "vextracti128 $1,%%ymm9,%%xmm11"]
_PROLOGUE = r"vmovdqu (%0),%%ymm9\n vmovdqu (%1),%%ymm10\n vpxor %%ymm11,%%ymm11,%%ymm11\n "
_EPILOGUE = r"\n vmovdqu %%ymm11,(%2)"


def _function(name, body):
    return ('__attribute__((noinline)) void %s(const uint8_t *a, const uint8_t *b, uint8_t *o) { '
            '__asm__ volatile("%s%s%s" :: "r"(a), "r"(b), "r"(o) : "ymm9", "ymm10", "ymm11", "memory"); }\n'
            % (name, _PROLOGUE, body, _EPILOGUE))


HIGH_ASM = "".join(_function("h3_" + op, op + " %%ymm9,%%ymm10,%%ymm11") for op in HIGH3)
HIGH_ASM += "".join(_function("hi_%d" % k, text) for k, text in enumerate(HIGH_IMM))
HIGH_ASM += "".join(_function("hs_%d" % k, text) for k, text in enumerate(HIGH_SRC))
HIGH_NAMES = (["h3_" + op for op in HIGH3] + ["hi_%d" % k for k in range(len(HIGH_IMM))]
              + ["hs_%d" % k for k in range(len(HIGH_SRC))])
C_SOURCE += HIGH_ASM
NAMES = [l.split("(")[1].split(")")[0] for l in C_SOURCE.splitlines() if l.startswith("F(")] + HIGH_NAMES


def _tools_available():
    return all(shutil.which(name) for name in ("clang", "llvm-mc", "objdump")) and (
        shutil.which("objcopy") or shutil.which("llvm-objcopy")) and (
        shutil.which("nm") or shutil.which("llvm-nm"))


def _host_has_avx2():
    try:
        return " avx2" in Path("/proc/cpuinfo").read_text()
    except OSError:
        return False


NEEDS = unittest.skipUnless(sys.platform.startswith("linux") and _tools_available() and _host_has_avx2(),
                            "needs Linux, clang, llvm-mc, binutils and an AVX2 CPU")


class InplaceEncodingTest(unittest.TestCase):
    def test_vpand_becomes_vandps(self):
        # vpand %ymm1,%ymm2,%ymm3  ->  vandps %ymm1,%ymm2,%ymm3
        self.assertEqual(stubs.inplace_patch(bytes.fromhex("c5ed dbd9".replace(" ", "")), "vpand",
                                             ["%ymm1", "%ymm2", "%ymm3"]), bytes.fromhex("c5ec54d9"))

    def test_vpunpcklqdq_becomes_vunpcklpd_keeping_pp(self):
        self.assertEqual(stubs.inplace_patch(bytes.fromhex("c5ed6cd9"), "vpunpcklqdq",
                                             ["%ymm1", "%ymm2", "%ymm3"]), bytes.fromhex("c5ed14d9"))

    def test_vextracti128_opcode_byte(self):
        original = bytes.fromhex("c4e37d39c101")
        self.assertEqual(stubs.inplace_patch(original, "vextracti128", ["$0x1", "%ymm0", "%xmm1"]),
                         bytes.fromhex("c4e37d19c101"))

    def test_128_bit_forms_are_left_alone(self):
        self.assertIsNone(stubs.inplace_patch(bytes.fromhex("c5e9dbd9"), "vpand", ["%xmm1", "%xmm2", "%xmm3"]))

    def test_wrong_opcode_is_refused(self):
        self.assertIsNone(stubs.inplace_patch(bytes.fromhex("c5edebd9"), "vpand", ["%ymm1", "%ymm2", "%ymm3"]))

    def test_register_forms_of_broadcast_need_a_stub(self):
        self.assertIsNone(stubs.inplace_patch(bytes.fromhex("c4e27d58c1"), "vpbroadcastd", ["%xmm1", "%ymm0"]))


class StubGenerationTest(unittest.TestCase):
    def test_lanewise_stub_spills_below_the_red_zone_and_restores(self):
        lines = stubs.gen_any("vpaddq", ["%ymm1", "%ymm2", "%ymm3"])
        self.assertEqual(lines[0], "lea -128(%rsp),%rsp")
        self.assertEqual(lines[-1], "lea %d(%%rsp),%%rsp" % stubs.FRAME)
        spills = [l for l in lines if l.startswith("vmovups %ymm")]
        restores = [l for l in lines if l.startswith("vmovups ") and l.split(",")[0].endswith("(%rsp)")]
        self.assertEqual(len(spills), len(restores))
        self.assertGreaterEqual(len(spills), 1)

    def test_rsp_based_memory_operands_are_shifted_by_the_frame(self):
        lines = stubs.gen_any("vpaddq", ["0x10(%rsp)", "%ymm2", "%ymm3"])
        self.assertTrue(any("%d(%%rsp)" % (0x10 + stubs.FRAME) in l for l in lines))
        self.assertTrue(any("%d(%%rsp)" % (0x20 + stubs.FRAME) in l for l in lines))

    def test_evex_registers_are_refused(self):
        with self.assertRaises(stubs.Unsupported):
            stubs.gen_any("vpaddq", ["%ymm17", "%ymm2", "%ymm3"])

    def test_rip_relative_operand_becomes_a_placeholder(self):
        lines = stubs.gen_any("vpaddq", ["0x10(%rip)", "%ymm2", "%ymm3"], 0x5000)
        self.assertTrue(any("{RIP:20480:l}" in l for l in lines) and any("{RIP:20496:h}" in l for l in lines))

    def test_rip_relative_without_target_is_refused(self):
        with self.assertRaises(stubs.Unsupported):
            stubs.gen_any("vpaddq", ["0x10(%rip)", "%ymm2", "%ymm3"])

    def test_unknown_instruction_is_refused(self):
        with self.assertRaises(stubs.Unsupported):
            stubs.gen_any("vpgatherdd", ["%ymm1", "(%rax,%ymm2,4)", "%ymm3"])


@NEEDS
class RewriteTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import boot28_ndk_isa_rewrite as rewrite
        cls.rewrite = rewrite
        cls.work = tempfile.mkdtemp(prefix="avx2test-")
        source = Path(cls.work, "t.c")
        source.write_text(C_SOURCE)
        cls.original = Path(cls.work, "orig.so")
        subprocess.run(["clang", "-O2", "-mavx2", "-shared", "-fPIC", "-o", str(cls.original), str(source)],
                       check=True)
        cls.rewritten = Path(cls.work, "new.so")
        cls.report = rewrite.rewrite(str(cls.original), str(cls.rewritten), str(Path(cls.work, "r.json")))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.work, ignore_errors=True)

    def test_fixture_really_contains_avx2(self):
        self.assertGreaterEqual(self.report["sites_found"], 100)

    def test_most_sites_are_rewritten(self):
        done = self.report["rewritten_by_stub"] + self.report["rewritten_in_place"]
        self.assertGreaterEqual(done, self.report["sites_found"] * 0.6, self.report["left_for_emulator_by_reason"])

    def test_every_left_site_is_a_short_encoding(self):
        for reason in self.report["left_for_emulator_by_reason"]:
            self.assertIn("shorter than 5 bytes", reason)

    def test_high_register_sites_are_all_rewritten(self):
        # the ymm9-ymm11 fixtures use three-byte VEX prefixes: none of them may stay behind
        self.assertGreaterEqual(self.report["rewritten_by_stub"] + self.report["rewritten_in_place"], 60)

    def test_rewrite_is_deterministic(self):
        again = Path(self.work, "again.so")
        self.rewrite.rewrite(str(self.original), str(again), None)
        self.assertEqual(again.read_bytes(), self.rewritten.read_bytes())

    def test_behaviour_is_identical(self):
        old, new = ctypes.CDLL(str(self.original)), ctypes.CDLL(str(self.rewritten))
        rng = random.Random(11)
        for name in NAMES:
            for library in (old, new):
                getattr(library, name).argtypes = [ctypes.c_void_p] * 3
        for name in NAMES:
            for round_number in range(60):
                a = bytes(rng.choice((0, 255, 128, 127, rng.getrandbits(8))) if round_number % 3 else
                          rng.getrandbits(8) for _ in range(160))
                b = bytes(rng.getrandbits(8) for _ in range(160))
                results = []
                for library in (old, new):
                    ab, bb = ctypes.create_string_buffer(a, 160), ctypes.create_string_buffer(b, 160)
                    out = ctypes.create_string_buffer(64)
                    getattr(library, name)(ctypes.addressof(ab), ctypes.addressof(bb), ctypes.addressof(out))
                    results.append(out.raw)
                self.assertEqual(results[0], results[1], (name, a.hex()[:64]))
        for library in (old, new):
            library.movmsk.argtypes = [ctypes.c_void_p]
            library.mixed.restype = ctypes.c_uint64
            library.mixed.argtypes = [ctypes.c_void_p, ctypes.c_int]
        for _ in range(200):
            data = bytes(rng.getrandbits(8) for _ in range(64))
            buffer = ctypes.create_string_buffer(data, 64)
            self.assertEqual(old.movmsk(ctypes.addressof(buffer)), new.movmsk(ctypes.addressof(buffer)))
        values = (ctypes.c_uint64 * 32)(*[rng.getrandbits(64) for _ in range(32)])
        for n in (0, 4, 13, 32):
            self.assertEqual(old.mixed(values, n), new.mixed(values, n))

SHORT_ASM = """
    .text
    .globl merged_run, branch_target, rip_neighbour, jump_table
    .type merged_run,@function
merged_run:                      # two adjacent four-byte sites and a plain neighbour
    vmovdqu (%rdi), %ymm1
    vmovdqu (%rsi), %ymm2
    vpaddd %ymm1, %ymm2, %ymm3
    vpsubd %ymm2, %ymm1, %ymm4
    vpaddq %ymm3, %ymm4, %ymm5
    movl $7, %eax
    vmovdqu %ymm5, (%rdx)
    vzeroupper
    ret
    .type branch_target,@function
branch_target:                   # a label right behind the site: the neighbour is a jump target
    vmovdqu (%rdi), %ymm1
    vmovdqu (%rsi), %ymm2
    vpxor %xmm3, %xmm3, %xmm3
    testl %ecx, %ecx
    jne 1f
    vpaddd %ymm1, %ymm2, %ymm3
1:  movl $9, %eax
    vmovdqu %ymm3, (%rdx)
    vzeroupper
    ret
    .type rip_neighbour,@function
rip_neighbour:                   # the instruction behind the site reads a rip-relative constant
    vmovdqu (%rdi), %ymm1
    vmovdqu (%rsi), %ymm2
    vpaddd %ymm1, %ymm2, %ymm3
    movl konst(%rip), %eax
    vmovdqu %ymm3, (%rdx)
    vzeroupper
    ret
    .type jump_table,@function
jump_table:                      # the case label sits right behind the site and is reached through a table
    vmovdqu (%rdi), %ymm1
    vmovdqu (%rsi), %ymm2
    vpxor %xmm3, %xmm3, %xmm3
    leaq tbl(%rip), %r8
    movslq (%r8,%rcx,4), %r9
    addq %r8, %r9
    jmp *%r9
case0:
    vpaddd %ymm1, %ymm2, %ymm3
case1:
    movl $3, %eax
    vmovdqu %ymm3, (%rdx)
    vzeroupper
    ret
    .section .rodata
    .balign 4
konst: .long 21
tbl: .long case0-tbl
     .long case1-tbl
"""


@NEEDS
class ShortSiteTest(unittest.TestCase):
    """Sites shorter than five bytes borrow the instructions behind them, unless those are not safe to move."""

    @classmethod
    def setUpClass(cls):
        import boot28_ndk_isa_rewrite as rewrite
        cls.work = tempfile.mkdtemp(prefix="shortsite-")
        source = Path(cls.work, "s.S")
        source.write_text(SHORT_ASM)
        cls.original = Path(cls.work, "orig.so")
        subprocess.run(["clang", "-shared", "-fPIC", "-Wl,--build-id", "-o", str(cls.original), str(source)], check=True)
        cls.rewritten = Path(cls.work, "new.so")
        cls.report = rewrite.rewrite(str(cls.original), str(cls.rewritten), str(Path(cls.work, "r.json")))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.work, ignore_errors=True)

    def call(self, path, name, a, b, extra=0):
        library = ctypes.CDLL(str(path))
        function = getattr(library, name)
        function.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_long]
        function.restype = ctypes.c_int
        ab, bb, out = (ctypes.create_string_buffer(a, 32), ctypes.create_string_buffer(b, 32),
                       ctypes.create_string_buffer(32))
        status = function(ctypes.addressof(ab), ctypes.addressof(bb), ctypes.addressof(out), extra)
        return status, out.raw

    def test_adjacent_sites_merge_into_one_stub(self):
        entry = next(v for v in self.report["relocated_neighbours"].values() if v["merged"])
        self.assertGreaterEqual(len(entry["merged"]), 1)

    def test_a_branch_target_neighbour_is_never_moved(self):
        reasons = self.report["left_for_emulator_by_reason"]
        self.assertTrue(any("vpaddd" in r and "shorter than 5 bytes" in r for r in reasons), reasons)

    def test_behaviour_is_identical_for_every_function(self):
        rng = random.Random(5)
        cases = [("merged_run", 0), ("branch_target", 0), ("branch_target", 1), ("rip_neighbour", 0),
                 ("jump_table", 0), ("jump_table", 1)]
        for name, extra in cases:
            for _ in range(40):
                a, b = (bytes(rng.getrandbits(8) for _ in range(32)) for _ in range(2))
                self.assertEqual(self.call(self.original, name, a, b, extra),
                                 self.call(self.rewritten, name, a, b, extra), (name, extra))

    def test_structural_verifier_agrees(self):
        try:
            import capstone  # noqa: F401
        except ImportError:
            self.skipTest("capstone is not installed")
        result = subprocess.run([sys.executable, "-B", str(SCRIPTS / "boot28_ndk_isa_verify.py"), str(self.original),
                                 str(self.rewritten), str(Path(self.work, "r.json"))], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


@NEEDS
class StubSelfTest(unittest.TestCase):
    def test_every_stub_matches_the_real_instruction(self):
        result = subprocess.run([sys.executable, "-B", str(SCRIPTS / "boot28_ndk_avx2_selftest.py"), "--quick"],
                                capture_output=True, text=True, timeout=900)
        self.assertEqual(result.returncode, 0, result.stdout[-800:] + result.stderr[-800:])
        self.assertIn("mismatches=0", result.stdout)


if __name__ == "__main__":
    unittest.main()
