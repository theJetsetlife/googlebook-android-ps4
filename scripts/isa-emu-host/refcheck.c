#include <immintrin.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "isa_emu_core.h"
static unsigned long long rs = 0x9e3779b97f4a7c15ULL;
static unsigned long long rnd(void) { rs ^= rs << 13; rs ^= rs >> 7; rs ^= rs << 17; return rs; }
static void rb(u8 *p, int n) { for (int i = 0; i < n; i++) p[i] = rnd() >> 7; }
static u8 gmul(u8 a, u8 b) { u8 r = 0; while (b) { if (b & 1) r ^= a; u8 h = a & 0x80; a <<= 1; if (h) a ^= 0x1b; b >>= 1; } return r; }
static u8 ginv(u8 a) { if (!a) return 0; for (int i = 1; i < 256; i++) if (gmul(a, i) == 1) return i; return 0; }
static u8 par(u8 x) { return __builtin_parity(x); }
static u8 aff(u64 m, u8 x, u8 imm) { u8 r = 0; for (int i = 0; i < 8; i++) { u8 row = (m >> (8 * (7 - i))) & 0xff; r |= (par(row & x) ^ ((imm >> i) & 1)) << i; } return r; }
int main(void)
{
	long bad[8] = {0}; int N = 200000; u8 a[32], b[32], d[32], e[32];
	isa_emu_core_init();
	for (int t = 0; t < N; t++) {
		int len = (t & 1) ? 32 : 16;
		rb(a, 32); rb(b, 32);
		/* AES: ymm form = per-lane aesenc */
		for (int op = 0; op < 4; op++) {
			memcpy(d, a, 32); emu_vaes(d, a, b, len, op);
			for (int l = 0; l < len / 16; l++) {
				__m128i s = _mm_loadu_si128((void *)(a + 16 * l)), k = _mm_loadu_si128((void *)(b + 16 * l)), r;
				r = op == 0 ? _mm_aesenc_si128(s, k) : op == 1 ? _mm_aesenclast_si128(s, k) : op == 2 ? _mm_aesdec_si128(s, k) : _mm_aesdeclast_si128(s, k);
				_mm_storeu_si128((void *)(e + 16 * l), r);
			}
			if (memcmp(d, e, len)) bad[op]++;
		}
		u8 imm = rnd();
#define CL(I) case I: for (int l = 0; l < len / 16; l++) _mm_storeu_si128((void *)(e + 16 * l), _mm_clmulepi64_si128(_mm_loadu_si128((void *)(a + 16 * l)), _mm_loadu_si128((void *)(b + 16 * l)), I)); break;
		int sel = ((imm & 1) | ((imm >> 3) & 2)); u8 cim = (sel & 1) ? 0x01 : 0; if (sel & 2) cim |= 0x10;
		memset(d, 0, 32); emu_vpclmulqdq(d, a, b, cim, len);
		switch (cim) { CL(0x00) CL(0x01) CL(0x10) CL(0x11) }
		if (memcmp(d, e, len)) bad[4]++;
		/* GFNI */
		memset(d, 0, 32); emu_gf2p8mulb(d, a, b, len);
		for (int i = 0; i < len; i++) e[i] = gmul(a[i], b[i]);
		if (memcmp(d, e, len)) bad[5]++;
		memset(d, 0, 32); emu_gf2p8affineqb(d, a, b, imm, len);
		for (int q = 0; q < len / 8; q++) { u64 m; memcpy(&m, b + 8 * q, 8); for (int j = 0; j < 8; j++) e[8 * q + j] = aff(m, a[8 * q + j], imm); }
		if (memcmp(d, e, len)) bad[6]++;
		memset(d, 0, 32); emu_gf2p8affineinvqb(d, a, b, imm, len);
		for (int q = 0; q < len / 8; q++) { u64 m; memcpy(&m, b + 8 * q, 8); for (int j = 0; j < 8; j++) e[8 * q + j] = aff(m, ginv(a[8 * q + j]), imm); }
		if (memcmp(d, e, len)) bad[7]++;
	}
	const char *nm[] = {"vaesenc","vaesenclast","vaesdec","vaesdeclast","vpclmulqdq","gf2p8mulb","gf2p8affineqb","gf2p8affineinvqb"};
	for (int i = 0; i < 8; i++) printf("%-18s %s (%ld mismatches / %d)\n", nm[i], bad[i] ? "FAIL" : "ok", bad[i], N);
	return 0;
}
