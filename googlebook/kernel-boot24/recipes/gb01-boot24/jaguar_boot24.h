/* SPDX-License-Identifier: GPL-2.0 */
/* Register-only fast path: exactly one instruction, no userspace writes,
 * no changed exception ordering, no speculative emulation of later opcodes.
 * All memory forms and unfamiliar prefixes go through the old decoder. */
static inline u64 jaguar_addcarry(u64 a, u64 b, bool ci, bool wide, bool *co)
{
 if (!wide) {
  u64 s=(u64)(u32)a+(u32)b+ci;
  *co=!!(s>>32); return (u32)s;
 }
 u64 s=a+b, r=s+ci;
 *co=(s<a)||(r<s); return r;
}
static int jaguar_fast_integer(const u8 *p, int n, struct pt_regs *regs)
{
 int i=0,r,m,v,wide,kind; u8 rex=0,modrm;
 u64 a,b,lo,hi,flag; bool co;
 if (n<4 || n>15) return 0;
 if (p[0]==0x66 || p[0]==0xf3) {
  kind=p[0]==0x66?18:19;
  i=1;
  if (i<n && (p[i]&0xf0)==0x40) rex=p[i++];
  if (n-i<4 || p[i]!=0x0f || p[i+1]!=0x38 || p[i+2]!=0xf6 || (p[i+3]&0xc0)!=0xc0) return 0;
  modrm=p[i+3]; wide=!!(rex&8);
  r=((modrm>>3)&7)+((rex&4)?8:0); m=(modrm&7)+((rex&1)?8:0);
  flag=kind==18?X86_EFLAGS_CF:X86_EFLAGS_OF;
  a=*gpr(regs,r); b=*gpr(regs,m);
  *gpr(regs,r)=jaguar_addcarry(a,b,!!(regs->flags&flag),wide,&co);
  regs->flags=(regs->flags&~flag)|(co?flag:0);
  regs->ip+=i+4; return kind;
 }
 while (i<n && p[i]==0x67) i++;
 if (n-i<5 || p[i]!=0xc4 || (p[i+1]&31)!=2 || (p[i+2]&7)!=3 || p[i+3]!=0xf6 || (p[i+4]&0xc0)!=0xc0) return 0;
 modrm=p[i+4]; wide=!!(p[i+2]&0x80);
 r=((modrm>>3)&7)+((p[i+1]&0x80)?0:8);
 m=(modrm&7)+((p[i+1]&0x20)?0:8); v=(~(p[i+2]>>3))&15;
 a=*gpr(regs,2); b=*gpr(regs,m);
 if (wide) { unsigned __int128 prod=(unsigned __int128)a*b; lo=(u64)prod; hi=prod>>64; }
 else { u64 prod=(u64)(u32)a*(u32)b; lo=(u32)prod; hi=prod>>32; }
 /* Intel specifies high half wins when the destination registers alias. */
 *gpr(regs,v)=lo; *gpr(regs,r)=hi;
 regs->ip+=i+5; return i?103:100;
}
