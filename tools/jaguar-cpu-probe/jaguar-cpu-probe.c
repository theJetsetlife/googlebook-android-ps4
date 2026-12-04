// SPDX-License-Identifier: Apache-2.0
//
// BOOT28 Jaguar CPU probe.
//
// Records what a process actually sees on the PS4, a QEMU guest or a host:
// CPUID identity and feature leaves, XCR0, the XSAVE layout, and whether
// individual instructions execute, and if so whether they produce the
// architecturally correct result and how many TSC cycles they take.
//
// Every instruction under test is emitted as raw bytes, so the compiler's
// -march cannot introduce or remove them. The program itself is built for the
// x86-64 baseline (no AVX) and is safe to run on Jaguar.
//
// An instruction that reaches the BOOT28 kernel ISA emulator does not raise
// SIGILL; it executes slowly. The cycle column separates native execution
// (tens of cycles) from trap-and-emulate (thousands). On QEMU TCG cycle counts
// are not meaningful; only executed/SIGILL and result correctness are.
//
// Build (host or cross):  cc -O2 -static -march=x86-64 -o jaguar-cpu-probe jaguar-cpu-probe.c
// Output: one JSON object per line, then a summary line.

#define _GNU_SOURCE
#include <cpuid.h>
#include <setjmp.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <x86intrin.h>

static sigjmp_buf jump;
static volatile sig_atomic_t last_signal;

static void on_signal(int sig) {
  last_signal = sig;
  siglongjmp(jump, 1);
}

static void cpuid2(uint32_t leaf, uint32_t sub, uint32_t r[4]) {
  __cpuid_count(leaf, sub, r[0], r[1], r[2], r[3]);
}

static void print_leaf(uint32_t leaf, uint32_t sub) {
  uint32_t r[4];
  cpuid2(leaf, sub, r);
  printf("{\"type\":\"cpuid\",\"leaf\":\"0x%x\",\"subleaf\":%u,"
         "\"eax\":\"0x%08x\",\"ebx\":\"0x%08x\",\"ecx\":\"0x%08x\",\"edx\":\"0x%08x\"}\n",
         leaf, sub, r[0], r[1], r[2], r[3]);
}

struct bit { const char *name; uint32_t leaf, sub; int reg; int bit; };
// reg: 0=eax 1=ebx 2=ecx 3=edx
static const struct bit bits[] = {
  {"sse3", 1, 0, 2, 0},      {"pclmulqdq", 1, 0, 2, 1},  {"ssse3", 1, 0, 2, 9},
  {"fma", 1, 0, 2, 12},      {"cx16", 1, 0, 2, 13},      {"sse4_1", 1, 0, 2, 19},
  {"sse4_2", 1, 0, 2, 20},   {"x2apic", 1, 0, 2, 21},    {"movbe", 1, 0, 2, 22},
  {"popcnt", 1, 0, 2, 23},   {"aes", 1, 0, 2, 25},       {"xsave", 1, 0, 2, 26},
  {"osxsave", 1, 0, 2, 27},  {"avx", 1, 0, 2, 28},       {"f16c", 1, 0, 2, 29},
  {"rdrand", 1, 0, 2, 30},   {"hypervisor", 1, 0, 2, 31},
  {"htt", 1, 0, 3, 28},
  {"fsgsbase", 7, 0, 1, 0},  {"bmi1", 7, 0, 1, 3},       {"avx2", 7, 0, 1, 5},
  {"smep", 7, 0, 1, 7},      {"bmi2", 7, 0, 1, 8},       {"erms", 7, 0, 1, 9},
  {"rdseed", 7, 0, 1, 18},   {"adx", 7, 0, 1, 19},       {"smap", 7, 0, 1, 20},
  {"clflushopt", 7, 0, 1, 23}, {"clwb", 7, 0, 1, 24},    {"avx512f", 7, 0, 1, 16},
  {"sha_ni", 7, 0, 1, 29},   {"pku", 7, 0, 2, 3},        {"gfni", 7, 0, 2, 8},
  {"vaes", 7, 0, 2, 9},      {"vpclmulqdq", 7, 0, 2, 10}, {"rdpid", 7, 0, 2, 22},
  {"la57", 7, 0, 2, 16},     {"fsrm", 7, 0, 3, 4},
  {"lahf_lm", 0x80000001, 0, 2, 0}, {"cmp_legacy", 0x80000001, 0, 2, 1},
  {"svm", 0x80000001, 0, 2, 2}, {"abm", 0x80000001, 0, 2, 5},
  {"sse4a", 0x80000001, 0, 2, 6}, {"misalignsse", 0x80000001, 0, 2, 7},
  {"3dnowprefetch", 0x80000001, 0, 2, 8}, {"xop", 0x80000001, 0, 2, 11},
  {"fma4", 0x80000001, 0, 2, 16}, {"tbm", 0x80000001, 0, 2, 21},
  {"topoext", 0x80000001, 0, 2, 22},
  {"nx", 0x80000001, 0, 3, 20}, {"mmxext", 0x80000001, 0, 3, 22},
  {"pdpe1gb", 0x80000001, 0, 3, 26}, {"rdtscp", 0x80000001, 0, 3, 27},
  {"lm", 0x80000001, 0, 3, 29}, {"3dnowext", 0x80000001, 0, 3, 30},
  {"3dnow", 0x80000001, 0, 3, 31},
};

// ---------------------------------------------------------------------------
// Instruction tests. Each test sets up inputs, executes raw bytes, and
// optionally checks the result. Registers used by the raw bytes are pinned
// with explicit constraints or saved around the block.

typedef int (*test_fn)(void);  // returns 1 = correct result, 0 = wrong, -1 = no check

static uint8_t buf_a[64] __attribute__((aligned(64)));
static uint8_t buf_b[64] __attribute__((aligned(64)));
static uint8_t buf_c[64] __attribute__((aligned(64)));

static void fill(void) {
  for (int i = 0; i < 64; i++) {
    buf_a[i] = (uint8_t)(i * 7 + 1);
    buf_b[i] = (uint8_t)(i * 13 + 5);
    buf_c[i] = 0xEE;
  }
}

// VEX.256 AVX1: vmovups ymm0,[rdi]; vaddps ymm0,ymm0,[rsi]; vmovups [rdx],ymm0; vzeroupper
static int t_avx_vaddps_ymm(void) {
  fill();
  float *a = (float *)buf_a, *b = (float *)buf_b;
  for (int i = 0; i < 8; i++) { a[i] = (float)i; b[i] = (float)(i * 2); }
  __asm__ volatile(".byte 0xc5,0xfc,0x10,0x07\n\t"
                   ".byte 0xc5,0xfc,0x58,0x06\n\t"
                   ".byte 0xc5,0xfc,0x11,0x02\n\t"
                   ".byte 0xc5,0xf8,0x77\n\t"
                   :: "D"(buf_a), "S"(buf_b), "d"(buf_c) : "xmm0", "memory");
  float *c = (float *)buf_c;
  for (int i = 0; i < 8; i++) if (c[i] != (float)(i * 3)) return 0;
  return 1;
}

// AVX2 VPADDD ymm0,ymm0,[rsi]
static int t_avx2_vpaddd_ymm(void) {
  fill();
  uint32_t *a = (uint32_t *)buf_a, *b = (uint32_t *)buf_b;
  for (int i = 0; i < 8; i++) { a[i] = 0x10000000u + i; b[i] = 0x01000000u * (i + 1); }
  __asm__ volatile(".byte 0xc5,0xfe,0x6f,0x07\n\t"        // vmovdqu ymm0,[rdi]
                   ".byte 0xc5,0xfd,0xfe,0x06\n\t"        // vpaddd ymm0,ymm0,[rsi]
                   ".byte 0xc5,0xfe,0x7f,0x02\n\t"        // vmovdqu [rdx],ymm0
                   ".byte 0xc5,0xf8,0x77\n\t"
                   :: "D"(buf_a), "S"(buf_b), "d"(buf_c) : "xmm0", "memory");
  uint32_t *c = (uint32_t *)buf_c;
  for (int i = 0; i < 8; i++) if (c[i] != a[i] + b[i]) return 0;
  return 1;
}

// AVX2 VPERMPD ymm0,ymm0,0xc4 (exact desktop_init_dev_config SIGILL encoding)
static int t_avx2_vpermpd_c4(void) {
  fill();
  uint64_t *a = (uint64_t *)buf_a;
  for (int i = 0; i < 4; i++) a[i] = 0x1111111111111111ull * (i + 1);
  __asm__ volatile(".byte 0xc5,0xfe,0x6f,0x07\n\t"        // vmovdqu ymm0,[rdi]
                   ".byte 0xc4,0xe3,0xfd,0x01,0xc0,0xc4\n\t"  // vpermpd ymm0,ymm0,0xc4
                   ".byte 0xc5,0xfe,0x7f,0x02\n\t"
                   ".byte 0xc5,0xf8,0x77\n\t"
                   :: "D"(buf_a), "d"(buf_c) : "xmm0", "memory");
  uint64_t *c = (uint64_t *)buf_c;
  // imm 0xc4 = 11 00 01 00 -> lanes [0,1,0,3]
  return c[0] == a[0] && c[1] == a[1] && c[2] == a[0] && c[3] == a[3];
}

// VEX.128 VAESENC xmm0,xmm0,[rsi] : needs AES+AVX, not VAES
static int t_vex128_vaesenc(void) {
  fill();
  __asm__ volatile(".byte 0xc5,0xfa,0x6f,0x07\n\t"        // vmovdqu xmm0,[rdi]
                   ".byte 0xc4,0xe2,0x79,0xdc,0x06\n\t"   // vaesenc xmm0,xmm0,[rsi]
                   ".byte 0xc5,0xfa,0x7f,0x02\n\t"        // vmovdqu [rdx],xmm0
                   :: "D"(buf_a), "S"(buf_b), "d"(buf_c) : "xmm0", "memory");
  uint8_t want[16];
  memcpy(buf_a + 32, buf_a, 16);
  __asm__ volatile("movdqu (%0),%%xmm1\n\t"
                   ".byte 0x66,0x0f,0x38,0xdc,0x0e\n\t"   // aesenc xmm1,[rsi]
                   "movdqu %%xmm1,(%1)\n\t"
                   :: "r"(buf_a + 32), "r"(want), "S"(buf_b) : "xmm1", "memory");
  return memcmp(want, buf_c, 16) == 0;
}

// Legacy AESENC xmm1,xmm2
static int t_aesenc_legacy(void) {
  __asm__ volatile(".byte 0x66,0x0f,0x38,0xdc,0xca" ::: "xmm1");
  return -1;
}

// Legacy PCLMULQDQ xmm1,xmm2,0
static int t_pclmul_legacy(void) {
  __asm__ volatile(".byte 0x66,0x0f,0x3a,0x44,0xca,0x00" ::: "xmm1");
  return -1;
}

// VEX.128 VPCLMULQDQ xmm1,xmm1,xmm2,0 : needs PCLMUL+AVX
static int t_vex128_vpclmul(void) {
  __asm__ volatile(".byte 0xc4,0xe3,0x71,0x44,0xca,0x00" ::: "xmm1");
  return -1;
}

// VEX.256 VAESENC ymm1,ymm1,ymm2 : needs VAES
static int t_vaes_ymm(void) {
  __asm__ volatile(".byte 0xc4,0xe2,0x75,0xdc,0xca\n\t.byte 0xc5,0xf8,0x77" ::: "xmm1");
  return -1;
}

// VEX.256 VPCLMULQDQ ymm1,ymm1,ymm2,0 : needs VPCLMULQDQ
static int t_vpclmul_ymm(void) {
  __asm__ volatile(".byte 0xc4,0xe3,0x75,0x44,0xca,0x00\n\t.byte 0xc5,0xf8,0x77" ::: "xmm1");
  return -1;
}

// F16C VCVTPH2PS xmm1,xmm2
static int t_f16c(void) {
  __asm__ volatile(".byte 0xc4,0xe2,0x79,0x13,0xca" ::: "xmm1");
  return -1;
}

// FMA3 VFMADD231PS xmm0,xmm1,xmm2
static int t_fma3(void) {
  __asm__ volatile(".byte 0xc4,0xe2,0x71,0xb8,0xc2" ::: "xmm0");
  return -1;
}

// BMI1 ANDN eax,ebx,ecx ; check result
static int t_bmi1_andn(void) {
  uint32_t out, b = 0xF0F0F0F0u, c = 0xFFFF0000u;
  __asm__ volatile(".byte 0xc4,0xe2,0x60,0xf2,0xc1" : "=a"(out) : "b"(b), "c"(c));
  return out == (~b & c);
}

// BMI2 MULX rax(hi),rbx(lo),rcx with implicit rdx; check the 128-bit product
static int t_bmi2_mulx(void) {
  uint64_t lo, hi, x = 0x123456789abcdef0ull, y = 0x0fedcba987654321ull;
  __asm__ volatile(".byte 0xc4,0xe2,0xe3,0xf6,0xc1"  // mulx rax,rbx,rcx
                   : "=a"(hi), "=b"(lo) : "d"(x), "c"(y));
  unsigned __int128 p = (unsigned __int128)x * y;
  return lo == (uint64_t)p && hi == (uint64_t)(p >> 64);
}

static int t_movbe(void) {
  uint32_t v = 0x11223344, out;
  __asm__ volatile(".byte 0x0f,0x38,0xf0,0x07" : "=a"(out) : "D"(&v) : "memory");  // movbe eax,[rdi]
  return out == 0x44332211u;
}

static int t_popcnt(void) {
  uint32_t out;
  __asm__ volatile(".byte 0xf3,0x0f,0xb8,0xc3" : "=a"(out) : "b"(0xF00Fu));  // popcnt eax,ebx
  return out == 8;
}

static int t_sha256rnds2(void) {
  __asm__ volatile(".byte 0x0f,0x38,0xcb,0xca" ::: "xmm0", "xmm1");  // sha256rnds2 xmm1,xmm2,<xmm0>
  return -1;
}

static int t_gfni(void) {
  __asm__ volatile(".byte 0x66,0x0f,0x3a,0xce,0xca,0x00" ::: "xmm1");  // gf2p8affineqb xmm1,xmm2,0
  return -1;
}

static int t_adx(void) {
  __asm__ volatile(".byte 0x66,0x48,0x0f,0x38,0xf6,0xc3" ::: "rax", "cc");  // adcx rax,rbx
  return -1;
}

static int t_rdrand(void) {
  __asm__ volatile(".byte 0x0f,0xc7,0xf0" ::: "eax", "cc");
  return -1;
}

static int t_rdseed(void) {
  __asm__ volatile(".byte 0x0f,0xc7,0xf8" ::: "eax", "cc");
  return -1;
}

static int t_clflushopt(void) {
  __asm__ volatile(".byte 0x66,0x0f,0xae,0x3f" :: "D"(buf_a) : "memory");  // clflushopt [rdi]
  return -1;
}

static int t_rdpid(void) {
  __asm__ volatile(".byte 0xf3,0x0f,0xc7,0xf8" ::: "rax");
  return -1;
}

static int t_rdfsbase(void) {
  __asm__ volatile(".byte 0xf3,0x48,0x0f,0xae,0xc0" ::: "rax");
  return -1;
}

static int t_xop_vpcmov(void) {
  __asm__ volatile(".byte 0x8f,0xe8,0x70,0xa2,0xc2,0x30" ::: "xmm0");
  return -1;
}

struct test {
  const char *name;
  const char *requires;
  test_fn fn;
  int timed;
};

static const struct test tests[] = {
  {"avx_vaddps_ymm", "AVX", t_avx_vaddps_ymm, 1},
  {"aesenc_legacy", "AES", t_aesenc_legacy, 0},
  {"vaesenc_xmm_vex128", "AES+AVX", t_vex128_vaesenc, 1},
  {"pclmulqdq_legacy", "PCLMULQDQ", t_pclmul_legacy, 0},
  {"vpclmulqdq_xmm_vex128", "PCLMULQDQ+AVX", t_vex128_vpclmul, 0},
  {"f16c_vcvtph2ps", "F16C", t_f16c, 0},
  {"bmi1_andn", "BMI1", t_bmi1_andn, 1},
  {"movbe", "MOVBE", t_movbe, 0},
  {"popcnt", "POPCNT", t_popcnt, 0},
  {"avx2_vpaddd_ymm", "AVX2", t_avx2_vpaddd_ymm, 1},
  {"avx2_vpermpd_ymm_c4", "AVX2", t_avx2_vpermpd_c4, 1},
  {"bmi2_mulx", "BMI2", t_bmi2_mulx, 1},
  {"fma3_vfmadd231ps", "FMA3", t_fma3, 1},
  {"sha_ni_sha256rnds2", "SHA", t_sha256rnds2, 1},
  {"vaes_ymm", "VAES", t_vaes_ymm, 0},
  {"vpclmulqdq_ymm", "VPCLMULQDQ", t_vpclmul_ymm, 0},
  {"gfni", "GFNI", t_gfni, 0},
  {"adx_adcx", "ADX", t_adx, 0},
  {"rdrand", "RDRAND", t_rdrand, 0},
  {"rdseed", "RDSEED", t_rdseed, 0},
  {"clflushopt", "CLFLUSHOPT", t_clflushopt, 0},
  {"rdpid", "RDPID", t_rdpid, 0},
  {"rdfsbase", "FSGSBASE+CR4", t_rdfsbase, 0},
  {"xop_vpcmov", "XOP", t_xop_vpcmov, 0},
};

static int cmp_u64(const void *a, const void *b) {
  uint64_t x = *(const uint64_t *)a, y = *(const uint64_t *)b;
  return x < y ? -1 : x > y;
}

int main(void) {
  struct sigaction sa;
  memset(&sa, 0, sizeof(sa));
  sa.sa_handler = on_signal;
  sa.sa_flags = SA_NODEFER;
  sigaction(SIGILL, &sa, NULL);
  sigaction(SIGSEGV, &sa, NULL);
  sigaction(SIGBUS, &sa, NULL);

  uint32_t r[4];
  cpuid2(0, 0, r);
  uint32_t max_leaf = r[0];
  char vendor[13];
  memcpy(vendor, &r[1], 4); memcpy(vendor + 4, &r[3], 4); memcpy(vendor + 8, &r[2], 4);
  vendor[12] = 0;
  cpuid2(1, 0, r);
  uint32_t fam = (r[0] >> 8) & 0xf, model = (r[0] >> 4) & 0xf, step = r[0] & 0xf;
  if (fam == 0xf) fam += (r[0] >> 20) & 0xff;
  if (fam >= 6) model |= ((r[0] >> 16) & 0xf) << 4;
  cpuid2(0x80000000, 0, r);
  uint32_t max_ext = r[0];
  printf("{\"type\":\"identity\",\"vendor\":\"%s\",\"family\":%u,\"family_hex\":\"0x%x\","
         "\"model\":%u,\"stepping\":%u,\"max_leaf\":\"0x%x\",\"max_ext_leaf\":\"0x%x\"}\n",
         vendor, fam, fam, model, step, max_leaf, max_ext);

  print_leaf(0, 0);
  print_leaf(1, 0);
  if (max_leaf >= 7) print_leaf(7, 0);
  if (max_leaf >= 0xd) for (uint32_t s = 0; s < 4; s++) print_leaf(0xd, s);
  for (uint32_t l = 0x80000001; l <= max_ext && l <= 0x80000008; l++)
    if (l == 0x80000001 || l == 0x80000008) print_leaf(l, 0);

  printf("{\"type\":\"features\"");
  for (size_t i = 0; i < sizeof(bits) / sizeof(bits[0]); i++) {
    const struct bit *b = &bits[i];
    if ((b->leaf < 0x80000000 && b->leaf > max_leaf) || (b->leaf >= 0x80000000 && b->leaf > max_ext)) {
      printf(",\"%s\":null", b->name);
      continue;
    }
    cpuid2(b->leaf, b->sub, r);
    printf(",\"%s\":%s", b->name, (r[b->reg] >> b->bit) & 1 ? "true" : "false");
  }
  printf("}\n");

  cpuid2(1, 0, r);
  if ((r[2] >> 27) & 1) {
    uint32_t lo, hi;
    __asm__ volatile("xgetbv" : "=a"(lo), "=d"(hi) : "c"(0));
    uint64_t xcr0 = ((uint64_t)hi << 32) | lo;
    printf("{\"type\":\"xcr0\",\"value\":\"0x%llx\",\"x87\":%s,\"sse\":%s,\"avx_ymm\":%s}\n",
           (unsigned long long)xcr0, xcr0 & 1 ? "true" : "false",
           xcr0 & 2 ? "true" : "false", xcr0 & 4 ? "true" : "false");
  } else {
    printf("{\"type\":\"xcr0\",\"value\":null,\"note\":\"OSXSAVE clear; XGETBV not permitted\"}\n");
  }
  if (max_ext >= 0x80000008) {
    cpuid2(0x80000008, 0, r);
    printf("{\"type\":\"address_sizes\",\"physical\":%u,\"virtual\":%u}\n", r[0] & 0xff, (r[0] >> 8) & 0xff);
  }

  int executed = 0, sigill = 0, wrong = 0;
  for (size_t i = 0; i < sizeof(tests) / sizeof(tests[0]); i++) {
    const struct test *volatile t = &tests[i];
    last_signal = 0;
    volatile int result = -2;
    if (sigsetjmp(jump, 1) == 0) {
      result = t->fn();
    }
    if (last_signal) {
      printf("{\"type\":\"insn\",\"name\":\"%s\",\"requires\":\"%s\",\"status\":\"%s\"}\n",
             t->name, t->requires, last_signal == SIGILL ? "sigill" : strsignal(last_signal));
      sigill += last_signal == SIGILL;
      continue;
    }
    executed++;
    const char *check = result == 1 ? "correct" : result == 0 ? "WRONG" : "not_checked";
    wrong += result == 0;
    if (t->timed) {
      enum { N = 64 };
      uint64_t samples[N];
      for (int k = 0; k < N; k++) {
        uint64_t s = __rdtsc();
        t->fn();
        samples[k] = __rdtsc() - s;
      }
      qsort(samples, N, sizeof(samples[0]), cmp_u64);
      printf("{\"type\":\"insn\",\"name\":\"%s\",\"requires\":\"%s\",\"status\":\"executed\","
             "\"result\":\"%s\",\"median_tsc_cycles\":%llu}\n",
             t->name, t->requires, check, (unsigned long long)samples[N / 2]);
    } else {
      printf("{\"type\":\"insn\",\"name\":\"%s\",\"requires\":\"%s\",\"status\":\"executed\","
             "\"result\":\"%s\"}\n", t->name, t->requires, check);
    }
  }
  printf("{\"type\":\"summary\",\"executed\":%d,\"sigill\":%d,\"wrong_results\":%d}\n",
         executed, sigill, wrong);
  return wrong ? 2 : 0;
}
