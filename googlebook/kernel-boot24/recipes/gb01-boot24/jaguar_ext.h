/* SPDX-License-Identifier: GPL-2.0 */
/* Included after the upstream register helpers. Only exact supported encodings. */
#include "jaguar_ops.h"
static bool jaguar_vex(struct insn *in, int *map,int *pp,int *w,int *l,int *v,int *r,int *m)
{
 u8 *p=in->vex_prefix.bytes, mr=in->modrm.value, q;
 if(in->prefixes.nbytes || in->opcode.nbytes!=1 || in->modrm.nbytes!=1) return false;
 if(p[0]==0xc4 && in->vex_prefix.nbytes==3) { *map=p[1]&31; q=p[2]; *w=q>>7; *m=(mr&7)+((p[1]&0x20)?0:8); }
 else if(p[0]==0xc5 && in->vex_prefix.nbytes==2) { *map=1; q=p[1]; *w=0; *m=mr&7; }
 else return false;
 *pp=q&3;*l=(q>>2)&1;*v=(~(q>>3))&15;*r=((mr>>3)&7)+((p[1]&0x80)?0:8);
 return true;
}
static void __user *jaguar_addr(struct insn *in,struct pt_regs *regs)
{
 u8 *p=in->vex_prefix.bytes;
 in->rex_prefix.value=0x40;
 if(p[0]==0xc4) { if(!(p[1]&0x20)) in->rex_prefix.value|=1; if(!(p[1]&0x40)) in->rex_prefix.value|=2; }
 in->rex_prefix.nbytes=1;
 return insn_get_addr_ref(in,regs);
}
static bool jaguar_bmi(struct insn *in,struct pt_regs *regs)
{
 int map,pp,w,l,v,r,m,bits,op,group; u64 x=0,y,z=0,mask,flags=0,change=0; bool mul=false; void __user *addr;
 if(!jaguar_vex(in,&map,&pp,&w,&l,&v,&r,&m)||l) return false;
 op=in->opcode.bytes[0];group=(in->modrm.value>>3)&7;bits=w?64:32;mask=jag_mask(bits);
 if(!((map==2 && ((op==0xf2&&pp==0)||(op==0xf3&&pp==0&&group>=1&&group<=3&&r<8)||(op==0xf5&&pp!=1)||(op==0xf6&&pp==3)||(op==0xf7)))||(map==3&&op==0xf0&&pp==3&&v==0&&in->immediate.nbytes==1))) return false;
 if(X86_MODRM_MOD(in->modrm.value)==3) x=*gpr(regs,m)&mask;
 else { addr=jaguar_addr(in,regs); if(addr==(void __user *)-1L) return false; if(copy_from_user(&x,addr,bits/8)){force_sig_fault(SIGSEGV,SEGV_MAPERR,addr);return true;} }
 y=*gpr(regs,v)&mask;
 if(map==3){int c=in->immediate.value&(bits-1);z=c?((x>>c)|(x<<(bits-c)))&mask:x;}
 else if(op==0xf7 && pp){z=jag_shift(x,y&(bits-1),bits,pp==1?0:pp==2?2:1);}
 else if(op==0xf7){int start=y&255,n=(y>>8)&255; z=start>=bits||!n?0:(x>>start)&jag_mask(min(n,bits-start)); change=X86_EFLAGS_CF|X86_EFLAGS_OF|X86_EFLAGS_ZF;}
 else if(op==0xf5 && pp){z=jag_deposit(y,x,pp==2);}
 else if(op==0xf5){int c=y&255;z=c>=bits?x:(c?x&jag_mask(c):0);change=X86_EFLAGS_CF|X86_EFLAGS_ZF|X86_EFLAGS_SF|X86_EFLAGS_OF;if(c>=bits)flags|=X86_EFLAGS_CF;}
 else if(op==0xf2){z=~y&x;change=X86_EFLAGS_CF|X86_EFLAGS_OF|X86_EFLAGS_ZF|X86_EFLAGS_SF;}
 else if(op==0xf3){z=group==1?x&(x-1):group==2?x^(x-1):x&(0-x);change=X86_EFLAGS_CF|X86_EFLAGS_OF|X86_EFLAGS_SF|X86_EFLAGS_ZF;if(group==3?x!=0:x==0)flags|=X86_EFLAGS_CF;r=v;}
 else if(op==0xf6){u64 low,hi,dx=*gpr(regs,2)&mask; if(w){unsigned __int128 product=(unsigned __int128)dx*x;low=(u64)product;hi=product>>64;}else{u64 product=dx*x;low=(u32)product;hi=product>>32;} *gpr(regs,v)=low;z=hi;mul=true;}
 else return false;
 z&=mask; if(!z)flags|=X86_EFLAGS_ZF;if(z&((u64)1<<(bits-1)))flags|=X86_EFLAGS_SF;
 *gpr(regs,r)=z; if(!mul)regs->flags=(regs->flags&~change)|(flags&change);regs->ip+=in->length;return true;
}
/* Masked loads must not access inactive lanes, including guard pages. Do not
 * hold the FPU lock across user copies; a load failure does not commit dst. */
static bool jaguar_maskload(struct insn *in,struct pt_regs *regs,int v,int r,int len,int n)
{
 u8 mask[32],out[32]={0};struct xregs_state *xs;void __user *addr;int i;
 addr=jaguar_addr(in,regs);if(addr==(void __user *)-1L)return false;
 xs=fpu_emu_begin();vreg_load(xs,v,len,mask);fpu_emu_end();
 for(i=0;i<len/n;i++)if(jag_mask_lane(mask,n,i)){
  unsigned long base=(unsigned long)addr,off=i*n;void __user *lane=(void __user *)(base+off);
  if(base+off<base||copy_from_user(out+off,lane,n)){force_sig_fault(SIGSEGV,SEGV_MAPERR,lane);return true;}
 }
 xs=fpu_emu_begin();vreg_store(xs,r,len,out,true);fpu_emu_end();regs->ip+=in->length;return true;
}
#include "jaguar_more.h"
static bool jaguar_vector(struct insn *in,struct pt_regs *regs)
{
 int map,pp,w,l,v,r,m,op,len,kind=-1,bytes=0,i,dst,unit=4,win=0,wout=0,wsigned=0; bool mem; u8 a[32]={0},b[32]={0},d[32]={0}; struct xregs_state *xs; void __user *addr;
 if(jaguar_vector3(in,regs))return true;
 if(!jaguar_vex(in,&map,&pp,&w,&l,&v,&r,&m)||pp!=1) return false;
 op=in->opcode.bytes[0];len=l?32:16;mem=X86_MODRM_MOD(in->modrm.value)!=3;dst=r;
 if(!boot_cpu_has(X86_FEATURE_AVX)||!boot_cpu_has(X86_FEATURE_XSAVE))return false;
 if(map==2&&op==0x8c&&mem)return jaguar_maskload(in,regs,v,r,len,w?8:4);
 if(map==2&&(op==0x45||op==0x46||op==0x47)&&(!w||op!=0x46)){kind=5;bytes=len;unit=w?8:4;}
 else if(w)return false;
 else if(map==3&&l&&op==0x39&&v==0&&in->immediate.nbytes==1&&!mem){kind=0;dst=m;}
 else if(map==3&&l&&(op==0x38||op==0x46)&&in->immediate.nbytes==1){kind=op==0x38?1:2;bytes=kind==1?16:32;}
 else if(map==2&&v==0&&(op==0x78||op==0x79||op==0x58||op==0x59||op==0x5a)){kind=3;bytes=op==0x78?1:op==0x79?2:op==0x58?4:op==0x59?8:16;if(bytes==16&&(!l||!mem))return false;}
 else if(map==1&&l&&v==0&&op==0xd7&&!mem){kind=4;}
 else if(map==1&&l&&jag_binary(d,a,b,32,op)){kind=6;bytes=32;}
 else if(map==2&&l&&jag_map2(d,a,b,32,op)){kind=7;bytes=32;}
 else if(map==2&&l&&op==0x36){kind=8;bytes=32;}
 else if(map==2&&l&&v==0&&((op>=0x20&&op<=0x25)||(op>=0x30&&op<=0x35))){
  static const u8 widths[6][2]={{1,2},{1,4},{1,8},{2,4},{2,8},{4,8}};
  kind=9;win=widths[op&15][0];wout=widths[op&15][1];wsigned=op<0x30;bytes=len/wout*win;
 }
 else return false;
 if(mem){addr=jaguar_addr(in,regs);if(addr==(void __user *)-1L)return false;if(copy_from_user(b,addr,bytes)){force_sig_fault(SIGSEGV,SEGV_MAPERR,addr);return true;}}
 xs=fpu_emu_begin();
 if(kind==0){vreg_load(xs,r,32,a);jag_lane(d,a,b,in->immediate.value,0);vreg_store(xs,dst,16,d,true);}
 else if(kind==4){u32 mask=0;vreg_load(xs,m,32,b);for(i=0;i<32;i++)mask|=(u32)(b[i]>>7)<<i;*gpr(regs,r)=mask;}
 else {vreg_load(xs,v,len,a);if(!mem)vreg_load(xs,m,kind==1||kind==3||kind==9?16:len,b);
 if(kind==1||kind==2)jag_lane(d,a,b,in->immediate.value,kind);
 else if(kind==3)for(i=0;i<len;i++)d[i]=b[i%bytes];
 else if(kind==5)for(i=0;i<len;i+=unit)jag_put(d+i,unit,jag_shift(jag_get(a+i,unit),jag_get(b+i,unit),unit*8,op==0x47?0:op==0x45?1:2));
 else if(kind==7)jag_map2(d,a,b,len,op);
 else if(kind==8)jag_permute32(d,a,b);
 else if(kind==9)jag_widen(d,b,len,win,wout,wsigned);
 else jag_binary(d,a,b,len,op);
 vreg_store(xs,dst,len,d,true);}
 fpu_emu_end();regs->ip+=in->length;return true;
}
