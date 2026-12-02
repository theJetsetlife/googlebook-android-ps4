/* SPDX-License-Identifier: GPL-2.0 */
/* BOOT23: exact register MULX with address-size prefixes, and AVX2 FP
 * lane movement. All vector data is treated as bits, including NaNs. */
static bool jaguar_prefixed_mulx(const u8 *raw, int n, struct pt_regs *regs)
{
 struct insn in = {0};
 int p = 0;
 while (p < n && raw[p] == 0x67) p++;
 /* Only register operands: address-size overrides cannot affect them.
  * Do not strip prefixes from memory operands or any other instruction. */
 if (!p || p > 10 || n-p < 5 || raw[p] != 0xc4 ||
     (raw[p+1]&31) != 2 || (raw[p+2]&7) != 3 ||
     raw[p+3] != 0xf6 || (raw[p+4]&0xc0) != 0xc0)
  return false;
 in.vex_prefix.nbytes=3; memcpy(in.vex_prefix.bytes,raw+p,3);
 in.opcode.nbytes=1; in.opcode.value=0xf6;
 in.modrm.nbytes=1; in.modrm.value=raw[p+4]; in.length=p+5;
 return jaguar_bmi(&in,regs);
}
static bool jaguar_fp_moves(struct insn *in, struct pt_regs *regs)
{
 int map,pp,w,l,v,r,m,op,len,bytes,i;
 bool mem,perm;
 u8 a[32]={0},b[32]={0},d[32]={0};
 struct xregs_state *xs; void __user *addr;
 if (!jaguar_vex(in,&map,&pp,&w,&l,&v,&r,&m) || map!=2 || pp!=1 || w)
  return false;
 if (!boot_cpu_has(X86_FEATURE_AVX) || !boot_cpu_has(X86_FEATURE_XSAVE)) return false;
 op=in->opcode.bytes[0]; len=l?32:16; mem=X86_MODRM_MOD(in->modrm.value)!=3;
 perm=op==0x16; /* VPERMPS ymm,ymm,ymm/m256 */
 if (perm) { if (!l) return false; bytes=32; }
 else {
  if (v) return false;
  if (op==0x18) bytes=4; /* VBROADCASTSS xmm/ymm,xmm/m32 */
  else if (op==0x19 && l) bytes=8; /* VBROADCASTSD ymm,xmm/m64 */
  else if (op==0x1a && l && mem) bytes=16; /* VBROADCASTF128 ymm,m128 */
  else return false;
 }
 if (mem) {
  addr=jaguar_addr(in,regs);
  if (addr==(void __user *)-1L) return false;
  if (copy_from_user(b,addr,bytes)) { force_sig_fault(SIGSEGV,SEGV_MAPERR,addr); return true; }
 }
 xs=fpu_emu_begin();
 if (!mem) vreg_load(xs,m,perm?32:16,b);
 if (perm) { vreg_load(xs,v,32,a); jag_permute32(d,a,b); }
 else for(i=0;i<len;i++) d[i]=b[i%bytes];
 vreg_store(xs,r,len,d,true); fpu_emu_end(); regs->ip+=in->length; return true;
}
