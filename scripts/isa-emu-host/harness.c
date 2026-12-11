#include "kshim.h"
#include <asm/insn.h>
#define insn_fetch_from_user(regs, buf) hx_fetch((regs), (buf))
#define insn_decode_from_regs(i, regs, buf, n) (insn_decode((i), (buf), (n), INSN_MODE_64) == 0)
#define insn_get_addr_ref(i, regs) hx_addr((i), (regs))
static u8 g_code[32]; static int g_codelen;
static int hx_fetch(struct pt_regs *r, u8 *buf) { (void)r; memcpy(buf, g_code, g_codelen); return g_codelen; }
static void *hx_addr(struct insn *in, struct pt_regs *r);
#define count_hit_decl
#include "isa_emu.c"
struct xregs_state g_xs; int g_sigsegv, g_last_kind;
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
	} else if (mod == 0 && rm == 5) { ea = 0; }
	else ea = *hx_gpr(r, rm + ((rex & 1) ? 8 : 0));
	if (in->displacement.nbytes == 1) ea += (s64)(s8)in->displacement.value;
	else if (in->displacement.nbytes == 4) ea += (s64)(s32)in->displacement.value;
	return (void *)ea;
}
int main(void)
{
	char line[256]; isa_emu_enabled = true; isa_emu_core_init();
	while (fgets(line, sizeof line, stdin)) {
		struct pt_regs r; int n = 0; unsigned v;
		char *p = line;
		while (sscanf(p, "%2x", &v) == 1 && n < 15) { g_code[n++] = v; p += 2; }
		g_codelen = n; if (!n) continue;
		memset(&r, 0, sizeof r); g_sigsegv = 0; g_last_kind = 0;
		static u8 page[8192]; unsigned long base = (unsigned long)page + 4096;
		r.ax=r.bx=r.cx=r.dx=r.si=r.di=r.bp=r.r8=r.r9=r.r10=r.r11=r.r12=r.r13=r.r14=r.r15=0;
		r.ax=r.bx=r.si=r.di=r.bp=r.r8=r.r9=r.r10=r.r11=r.r12=r.r13=r.r14=r.r15=base; r.cx=base; r.dx=base;
		r.ip = 0x1000; r.sp = base;
		bool ok = jaguar_handle_ud_inner(&r);
		printf("%s %lu %d\n", ok ? "HANDLED" : "DECLINED", ok ? r.ip - 0x1000 : 0UL, g_sigsegv);
		/* note: line echoed below by caller via paste */
	}
	return 0;
}
