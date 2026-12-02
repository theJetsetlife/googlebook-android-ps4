/* SPDX-License-Identifier: GPL-2.0 */
/* Included after jaguar_vex and jaguar_addr. All access is to user memory. */
static bool jaguar_memwrite(struct insn *in,struct pt_regs *regs,int v,int r,int len,int unit,bool extract)
{
 struct xregs_state *xs; u8 src[32],mask[32]; void __user *addr; int i;
 addr=jaguar_addr(in,regs);if(addr==(void __user *)-1L)return false;
 xs=fpu_emu_begin();vreg_load(xs,r,extract?32:len,src);if(!extract)vreg_load(xs,v,len,mask);fpu_emu_end();
 if(extract){if(copy_to_user(addr,src+16*(in->immediate.value&1),16)){force_sig_fault(SIGSEGV,SEGV_MAPERR,addr);return true;}}
 else for(i=0;i<len/unit;i++)if(jag_mask_lane(mask,unit,i)){
  unsigned long base=(unsigned long)addr,off=i*unit;void __user *lane=(void __user *)(base+off);
  if(base+off<base||copy_to_user(lane,src+off,unit)){force_sig_fault(SIGSEGV,SEGV_MAPERR,lane);return true;}
 }
 regs->ip+=in->length;return true;
}
/* VSIB addressing is not ordinary SIB addressing. Only 64-bit default
 * addressing, no segment/address-size prefixes. Commit successful lanes
 * and cleared masks before reporting a fault, without holding fpregs_lock
 * over user memory access. The lower-numbered lanes complete first. */
static bool jaguar_gather(struct insn *in,struct pt_regs *regs,int w,int l,int v,int r,int op)
{
 u8 *vp=in->vex_prefix.bytes;u8 sib=in->sib.value,mr=in->modrm.value;
 int mod=X86_MODRM_MOD(mr),ix,base,scale,n=w?8:4,idx=(op&1)?8:4,vl=l?32:16,count,dl,il,i;
 unsigned long ea;struct xregs_state *xs;u8 d[32]={0},mask[32]={0},indices[32]={0};void __user *fault=NULL;bool failed=false;
 if(in->vex_prefix.nbytes!=3||mod==3||(mr&7)!=4||in->sib.nbytes!=1)return false;
 ix=((sib>>3)&7)+((vp[1]&0x40)?0:8);base=(sib&7)+((vp[1]&0x20)?0:8);scale=sib>>6;
 if(r==v||r==ix||v==ix)return false;
 ea=(mod==0&&(sib&7)==5)?0:*gpr(regs,base);
 if(in->displacement.nbytes==1)ea+=(s64)(s8)in->displacement.value;
 else if(in->displacement.nbytes==4)ea+=(s64)(s32)in->displacement.value;
 else if(in->displacement.nbytes)return false;
 count=vl/max(n,idx);dl=count*n>16?32:16;il=count*idx>16?32:16;
 xs=fpu_emu_begin();vreg_load(xs,r,dl,d);vreg_load(xs,v,dl,mask);vreg_load(xs,ix,il,indices);fpu_emu_end();
 for(i=0;i<count;i++)memset(mask+i*n,jag_mask_lane(mask,n,i)?255:0,n);
 for(i=0;i<count;i++)if(jag_mask_lane(mask,n,i)){
  u64 offset=idx==4?(u64)jag_signed(jag_get(indices+i*idx,idx),idx):jag_get(indices+i*idx,idx);
  u8 lane[8];void __user *addr=(void __user *)(ea+(offset<<scale));
  if(copy_from_user(lane,addr,n)){fault=addr;failed=true;break;}
  memcpy(d+i*n,lane,n);memset(mask+i*n,0,n);
 }
 /* Unused high elements are zero. Completed inactive lanes also have zero masks. */
 for(i=0;i<count;i++)if(!jag_mask_lane(mask,n,i))memset(mask+i*n,0,n);
 memset(d+count*n,0,dl-count*n);memset(mask+count*n,0,dl-count*n);
 xs=fpu_emu_begin();vreg_store(xs,r,dl,d,true);vreg_store(xs,v,dl,mask,true);fpu_emu_end();
 if(failed){force_sig_fault(SIGSEGV,SEGV_MAPERR,fault);return true;}
 regs->ip+=in->length;return true;
}
static bool jaguar_vector3(struct insn *in,struct pt_regs *regs)
{
 int map,pp,w,l,v,r,m,op,len,kind=-1,bytes=0,imm,group,dst,i,unit=0; bool mem;
 u8 a[32]={0},b[32]={0},d[32]={0},c[32]={0};struct xregs_state *xs;void __user *addr;u64 count;
 if(!jaguar_vex(in,&map,&pp,&w,&l,&v,&r,&m))return false;
 if(!boot_cpu_has(X86_FEATURE_AVX)||!boot_cpu_has(X86_FEATURE_XSAVE))return false;
 op=in->opcode.bytes[0];len=l?32:16;mem=X86_MODRM_MOD(in->modrm.value)!=3;dst=r;imm=in->immediate.value;group=(in->modrm.value>>3)&7;
 if(map==2&&pp==1&&op>=0x90&&op<=0x93&&mem)return jaguar_gather(in,regs,w,l,v,r,op);
 if(map==2&&pp==1&&op==0x8e&&mem)return jaguar_memwrite(in,regs,v,r,len,w?8:4,false);
 if(map==3&&pp==1&&l&&!w&&op==0x39&&v==0&&mem&&in->immediate.nbytes==1)return jaguar_memwrite(in,regs,v,r,len,16,true);
 if(map==3&&pp==1&&w&&l&&v==0&&(op==0x00||op==0x01)&&in->immediate.nbytes==1){kind=10;bytes=32;}
 else if(map==3&&pp==1&&!w&&in->immediate.nbytes==1&&(op==0x02||op==0x0e||op==0x0f)){kind=op==2?11:op==0x0e?12:13;bytes=len;}
 else if(map==3&&pp==1&&!w&&l&&op==0x4c&&in->immediate.nbytes==1){kind=18;bytes=len;}
 else if(map==1&&l&&!w&&op==0x70&&v==0&&pp&&in->immediate.nbytes==1){kind=pp==1?14:pp==2?15:16;bytes=len;}
 else if(map==1&&pp==1&&l&&!w&&op>=0x71&&op<=0x73&&r<8&&!mem&&in->immediate.nbytes==1&&jag_shift_group(d,b,len,op,group,0)){kind=20;dst=v;bytes=len;}
 else if(map==1&&pp==1&&l&&!w&&(op==0xd1||op==0xd2||op==0xd3||op==0xe1||op==0xe2||op==0xf1||op==0xf2||op==0xf3)){kind=21;unit=1<<(op&3);bytes=16;}
 else if(map==1&&pp==1&&l&&!w&&jag_binary3(d,a,b,len,op)){kind=22;bytes=len;}
 else if(map==2&&pp==1&&l&&!w&&jag_map23(d,a,b,len,op)&&(!(op>=0x1c&&op<=0x1e)||v==0)){kind=23;bytes=len;}
 else return false;
 if(mem){addr=jaguar_addr(in,regs);if(addr==(void __user *)-1L)return false;if(copy_from_user(b,addr,bytes)){force_sig_fault(SIGSEGV,SEGV_MAPERR,addr);return true;}}
 xs=fpu_emu_begin();vreg_load(xs,v,len,a);if(!mem)vreg_load(xs,m,bytes,b);
 if(kind>=10&&kind<=16)jag_imm3(d,a,b,len,kind-10,imm);
 else if(kind==18){vreg_load(xs,(imm>>4)&15,len,c);for(i=0;i<len;i++)d[i]=(c[i]&128)?b[i]:a[i];}
 else if(kind==20)jag_shift_group(d,b,len,op,group,imm&255);
 else if(kind==21){count=jag_get(b,8);for(i=0;i<len;i+=unit)jag_put(d+i,unit,jag_shift(jag_get(a+i,unit),count,unit*8,(op&0xf0)==0xf0?0:(op&0xf0)==0xe0?2:1));}
 else if(kind==22)jag_binary3(d,a,b,len,op);
 else jag_map23(d,a,b,len,op);
 vreg_store(xs,dst,len,d,true);fpu_emu_end();regs->ip+=in->length;return true;
}
