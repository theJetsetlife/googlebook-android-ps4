#include "kshim.h"
#include <asm/insn.h>
#include <signal.h>
#include <setjmp.h>
#include <sys/mman.h>
#define insn_fetch_from_user(regs, buf) hx_fetch((regs), (buf))
#define insn_decode_from_regs(i, regs, buf, n) (insn_decode((i), (buf), (n), INSN_MODE_64) == 0)
#define insn_get_addr_ref(i, regs) hx_addr((i), (regs))
static u8 g_code[32]; static int g_codelen;
static int hx_fetch(struct pt_regs *r, u8 *buf) { (void)r; memcpy(buf, g_code, g_codelen); return g_codelen; }
static void *hx_addr(struct insn *in, struct pt_regs *r);
#include "isa_emu.c"
struct xregs_state g_xs; int g_sigsegv, g_last_kind;
struct st { u8 ymm[16][32]; u64 gpr[16]; u64 flags; u64 saved_rsp; u64 rsp_alt; u64 use_rsp; };
extern void run_native(struct st *, void *); extern char native_ret[];
static unsigned long *hx_gpr(struct pt_regs *r, int n) { return gpr(r, n); }
static void *hx_addr(struct insn *in, struct pt_regs *r)
{
	u8 mr = in->modrm.value; int mod = X86_MODRM_MOD(mr), rm = X86_MODRM_RM(mr);
	u8 rex = in->rex_prefix.nbytes ? in->rex_prefix.value : 0;
	unsigned long ea = 0;
	if (rm == 4) {
		u8 sib = in->sib.value; int base = (sib & 7) + ((rex & 1) ? 8 : 0), idx = ((sib >> 3) & 7) + ((rex & 2) ? 8 : 0);
		if (!(mod == 0 && (sib & 7) == 5)) ea += *hx_gpr(r, base);
		if (idx != 4) ea += *hx_gpr(r, idx) << (sib >> 6);
	} else if (mod == 0 && rm == 5) { ea = r->ip + in->length; }
	else ea = *hx_gpr(r, rm + ((rex & 1) ? 8 : 0));
	if (in->displacement.nbytes == 1) ea += (s64)(s8)in->displacement.value;
	else if (in->displacement.nbytes == 4) ea += (s64)(s32)in->displacement.value;
	return (void *)ea;
}
static u64 rs = 88172645463325252ULL;
static u64 rnd(void) { rs ^= rs << 13; rs ^= rs >> 7; rs ^= rs << 17; return rs; }
static sigjmp_buf jb; static volatile int got_sig;
static void on_sig(int s) { got_sig = s; siglongjmp(jb, 1); }
static void fill_bytes(u8 *p, int n, int mode)
{
	for (int i = 0; i < n; i++) {
		switch (mode) {
		case 0: p[i] = rnd(); break;
		case 1: p[i] = 0; break;
		case 2: p[i] = 0xff; break;
		case 3: p[i] = (i & 3) ? 0 : (rnd() & 7); break;
		case 4: p[i] = (i % 4 == 3) ? 0x80 : rnd(); break;
		default: p[i] = rnd() & 0x81; break;
		}
	}
}
static const u64 gprpat[] = { 0, 1, ~0ULL, 0x8000000000000000ULL, 0x7fffffffULL, 0x80000000ULL, 63, 64, 0xffff };
static void fill_gpr(u64 *g)
{
	int m = rnd() % 6;
	*g = m < 2 ? rnd() : m < 4 ? gprpat[rnd() % 9] : (rnd() & 0xff);
}
#define FLAGMASK 0x8c5 /* CF PF? no: CF(1) ZF(0x40) SF(0x80) OF(0x800); PF/AF undefined for many */
int main(int argc, char **argv)
{
	char line[512]; int nst = argc > 1 ? atoi(argv[1]) : 6;
	isa_emu_enabled = true; isa_emu_core_init();
	u8 *region = mmap(0, 65536, PROT_READ | PROT_WRITE | PROT_EXEC, MAP_PRIVATE | MAP_ANONYMOUS | MAP_32BIT, -1, 0);
	u8 *code = region, *membuf = region + 8192;
	static u8 mem0[16384], memn[16384], meme[16384];
#define MEMSZ 16384
	struct sigaction sa = { .sa_handler = on_sig }; sigaction(SIGILL, &sa, 0); sigaction(SIGSEGV, &sa, 0); sigaction(SIGFPE, &sa, 0); sigaction(SIGBUS, &sa, 0);
	while (fgets(line, sizeof line, stdin)) {
		char *tab = strchr(line, '\t'); char *ops = tab ? tab + 1 : (char *)""; if (tab) *tab = 0;
		char *nl = strchr(ops, '\n'); if (nl) *nl = 0;
		u8 bytes[16]; int n = 0; unsigned v; char *p = line;
		while (sscanf(p, "%2x", &v) == 1 && n < 15) { bytes[n++] = v; p += 2; }
		if (!n) continue;
		const char *res = "ok"; int fails = 0; char detail[200] = "";
		{ char noMem[300]; int w = 0, depth = 0; for (const char *c = ops; *c; c++) { if (*c == '[') depth++; else if (*c == ']') depth--; else if (!depth && w < 299) noMem[w++] = *c; } noMem[w] = 0;
		  if (strstr(noMem, "rsp") || strstr(noMem, "esp") || strstr(ops, "fs:") || strstr(ops, "gs:")) { printf("%s\tSKIP\t-\n", line); continue; } }
		memcpy(g_code, bytes, n); g_codelen = n;
		memcpy(code, bytes, n); code[n] = 0xff; code[n+1] = 0x25; memset(code + n + 2, 0, 4); { void *ra = (void *)native_ret; memcpy(code + n + 6, &ra, 8); }
		struct insn in; if (insn_decode(&in, bytes, n, INSN_MODE_64)) { printf("%s\tSKIP\tdecode\n", line); continue; }
		u8 mr = in.modrm.value; int mem = in.modrm.nbytes && X86_MODRM_MOD(mr) != 3;
		int ripabs = 0;
		if (mem && in.displacement.nbytes == 4) {
			int rm0 = X86_MODRM_RM(mr), mod0 = X86_MODRM_MOD(mr);
			int isrip = (mod0 == 0 && rm0 == 5), isabs = (mod0 == 0 && rm0 == 4 && in.sib.nbytes && (in.sib.value & 7) == 5);
			if (isrip || isabs) {
				int off = n - in.immediate.nbytes - 4; unsigned long tgt = (unsigned long)membuf + 4096;
				int32_t nd = isrip ? (int32_t)(tgt - ((unsigned long)code + n)) : (int32_t)tgt;
				memcpy(bytes + off, &nd, 4); memcpy(g_code, bytes, n); memcpy(code, bytes, n);
				code[n] = 0xff; code[n+1] = 0x25; memset(code + n + 2, 0, 4); { void *ra = (void *)native_ret; memcpy(code + n + 6, &ra, 8); }
				ripabs = isrip ? 1 : 2;
				if (insn_decode(&in, bytes, n, INSN_MODE_64)) { printf("%s\tSKIP\tdecode\n", line); continue; }
			}
		}
		int bidx = -1, xidx = -1, vsib = 0;
		if (mem) {
			u8 rex = 0x40;
			if (in.vex_prefix.nbytes == 3) { if (!X86_VEX_X(in.vex_prefix.bytes[1])) rex |= 2; if (!X86_VEX_B(in.vex_prefix.bytes[1])) rex |= 1; }
			else if (in.rex_prefix.nbytes) rex = in.rex_prefix.value;
			int rm = X86_MODRM_RM(mr);
			if (rm == 4) { u8 sib = in.sib.value; bidx = (sib & 7) + ((rex & 1) ? 8 : 0); xidx = ((sib >> 3) & 7) + ((rex & 2) ? 8 : 0); if (xidx == 4) xidx = -1; if ((X86_MODRM_MOD(mr) == 0) && (sib & 7) == 5) bidx = -1; }
			else bidx = rm + ((rex & 1) ? 8 : 0);
			if (in.vex_prefix.nbytes && in.opcode.nbytes == 1 && in.opcode.bytes[0] >= 0x90 && in.opcode.bytes[0] <= 0x93 && in.sib.nbytes) vsib = 1;
		}
		for (int t = 0; t < nst; t++) {
			struct st a, b; memset(&a, 0, sizeof a);
			int mode = t % 6;
			fill_bytes(&a.ymm[0][0], 512, mode == 5 ? 0 : mode);
			if (t >= 6) fill_bytes(&a.ymm[0][0], 512, rnd() % 6);
			for (int i = 0; i < 16; i++) fill_gpr(&a.gpr[i]);
			a.gpr[4] = 0; a.flags = 0x202 | (rnd() & FLAGMASK) | ((rnd() & 1) ? 0x800 : 0);
			fill_bytes(membuf, MEMSZ, mode);
			unsigned long base = (unsigned long)membuf + 4096;
			if (mem) {
				if (bidx >= 0) a.gpr[bidx] = base; else if (0) {}
				if (xidx >= 0 && !vsib) a.gpr[xidx] = rnd() % 8;
				if (vsib) { for (int i = 0; i < 32; i++) a.ymm[xidx][i] = 0; for (int i = 0; i < 8; i++) { a.ymm[xidx][4 * i] = rnd() % 32; } for (int i = 0; i < 4; i++) { u64 q = rnd() % 32; memcpy(&a.ymm[xidx][8 * i], &q, 8); } if (in.opcode.bytes[0] & 1) {} }
				/* data regs must not collide with base/index for the emulator */
			}
			memcpy(mem0, membuf, MEMSZ);
			a.rsp_alt = a.gpr[4]; a.use_rsp = a.gpr[4] != 0;
			b = a;
			/* native */
			got_sig = 0; if (!sigsetjmp(jb, 1)) run_native(&b, code);
			if (got_sig) { res = got_sig == SIGILL ? "NATIVE_SIGILL" : "NATIVE_FAULT"; break; }
			memcpy(memn, membuf, MEMSZ); memcpy(membuf, mem0, MEMSZ); if (a.gpr[4]) memset(memn + 4096 - 32, 0, 32);
			/* emulator */
			struct pt_regs r; memset(&r, 0, sizeof r);
			static const int map[16] = {0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15};
			for (int i = 0; i < 16; i++) *gpr(&r, i) = a.gpr[map[i]];
			r.flags = a.flags; r.ip = (unsigned long)code;
			memset(&g_xs, 0, sizeof g_xs); g_xs.header.xfeatures = 2 | 4; g_xs.i387.mxcsr = 0x1f80;
			for (int i = 0; i < 16; i++) { memcpy(&g_xs.i387.xmm_space[4 * i], &a.ymm[i][0], 16); memcpy(g_xs.ymmh[i], &a.ymm[i][16], 16); }
			g_sigsegv = 0;
			bool ok = jaguar_handle_ud_inner(&r);
			if (!ok) { res = "EMU_DECLINED"; break; }
			if (g_sigsegv) { res = "EMU_SEGV"; break; }
			memcpy(meme, membuf, MEMSZ); if (a.gpr[4]) memset(meme + 4096 - 32, 0, 32);
			int bad = 0; char why[64] = "";
			for (int i = 0; i < 16 && !bad; i++) { u8 e[32]; memcpy(e, &g_xs.i387.xmm_space[4 * i], 16); memcpy(e + 16, g_xs.ymmh[i], 16); if (memcmp(e, b.ymm[i], 32)) { bad = 1; snprintf(why, sizeof why, "ymm%d", i); } }
			for (int i = 0; i < 16 && !bad; i++) if (*gpr(&r, i) != b.gpr[i]) { bad = 1; snprintf(why, sizeof why, "gpr%d", i); }
			unsigned fm = strstr(ops, "bextr") ? 0x841 : 0x8c1;
			if (!bad && ((r.flags ^ b.flags) & fm)) { bad = 1; snprintf(why, sizeof why, "flags"); }
			if (!bad && memcmp(memn, meme, MEMSZ)) { bad = 1; snprintf(why, sizeof why, "mem"); }
			if (!bad && r.ip != (unsigned long)code + (unsigned long)n) { bad = 1; snprintf(why, sizeof why, "ip"); }
			if (bad) { fails++; if (!detail[0]) snprintf(detail, sizeof detail, "%s@t%d", why, t); }
			memcpy(membuf, mem0, MEMSZ);
		}
		if (strcmp(res, "ok")) printf("%s\t%s\t-\n", line, res);
		else printf("%s\t%s\t%s\n", line, fails ? "MISMATCH" : "PASS", detail);
	}
	return 0;
}
