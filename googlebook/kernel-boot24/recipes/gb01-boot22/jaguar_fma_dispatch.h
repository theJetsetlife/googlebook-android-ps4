/* SPDX-License-Identifier: GPL-2.0 */
#include "jaguar_fma.h"
static bool jaguar_fma(struct insn *in,struct pt_regs *regs)
{
 int map,pp,w,l,v,r,m,op,grp,k,n,len,i;bool scalar,mem,negp,negz;
 u8 a[32],b[32],c[32],d[32];u32 flags=0,mx;u64 result;struct xregs_state *xs;void __user *addr;
 if(!jaguar_vex(in,&map,&pp,&w,&l,&v,&r,&m)||map!=2||pp!=1)return false;
 op=in->opcode.bytes[0];grp=op>>4;k=op&15;
 if((grp!=9&&grp!=10&&grp!=11)||k<6||k>15)return false;
 scalar=k>=8&&(k&1);if(scalar&&l)return false;
 n=w?8:4;len=l?32:16;mem=X86_MODRM_MOD(in->modrm.value)!=3;
 if(mem){addr=jaguar_addr(in,regs);if(addr==(void __user *)-1L)return false;
  if(copy_from_user(c,addr,scalar?n:len)){force_sig_fault(SIGSEGV,SEGV_MAPERR,addr);return true;}}
 xs=fpu_emu_begin();mx=xs->i387.mxcsr;vreg_load(xs,r,len,a);vreg_load(xs,v,len,b);if(!mem)vreg_load(xs,m,len,c);memcpy(d,a,len);
 negp=k>=12;
 for(i=0;i<(scalar?n:len);i+=n){u64 x=jag_get(a+i,n),y=jag_get(b+i,n),z=jag_get(c+i,n),p,q,s;
  if(grp==9){p=x;q=z;s=y;}else if(grp==10){p=y;q=x;s=z;}else{p=y;q=z;s=x;}
  negz=k==6?!(i/n&1):k==7?!!(i/n&1):k==10||k==11||k==14||k==15;
  if(!jag_fma_bits(p,q,s,w,negp,negz,mx,&result,&flags)){fpu_emu_end();return false;}jag_put(d+i,n,result);
 }
 xs->i387.mxcsr=mx|flags;vreg_store(xs,r,len,d,true);fpu_emu_end();regs->ip+=in->length;return true;
}
