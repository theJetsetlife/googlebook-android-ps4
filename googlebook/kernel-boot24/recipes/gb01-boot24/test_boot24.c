/* SPDX-License-Identifier: GPL-2.0 */
#define main old_main
#include "test_dispatch.c"
#undef main
#include "jaguar_boot24.h"
static u64 seed=0xb16378a926e4ULL;
static u64 rng(void){seed^=seed<<13;seed^=seed>>7;return seed^=seed<<17;}
#define NATIVE(OP,WIDTH,A,B,F,OUT,FLAGS) \
 asm volatile("pushfq; pop %%r10; mov %%r10,%%r11; and $-2262,%%r11; or %[f],%%r11; push %%r11; popfq; mov %[a],%%r8; mov %[b],%%r9; " OP " %%r9" WIDTH ",%%r8" WIDTH "; pushfq; pop %%r11; mov %%r8,%[out]; mov %%r11,%[flags]; push %%r10; popfq" \
 :[out]"=&r"(OUT),[flags]"=&r"(FLAGS):[a]"r"(A),[b]"r"(B),[f]"r"(F):"r8","r9","r10","r11","cc","memory")
int main(void){
 unsigned count=0; struct pt_regs r={0};
 const u64 status=0x8d5;
 for(int t=0;t<65536;t++){
  u64 a=rng(),b=rng(),f=rng()&status,o,of;
  if(t%8==0)a=~0ULL; if(t%8==1)b=~0ULL; if(t%8==2)a=0xffffffff; if(t%8==3)b=0;
  for(int k=0;k<2;k++)for(int wide=0;wide<2;wide++){
   u8 raw[]={k?0xf3:0x66,wide?0x4d:0x45,0x0f,0x38,0xf6,0xc1};
   if(k&&wide){NATIVE("adox","",a,b,f,o,of);} else if(k){NATIVE("adox","d",a,b,f,o,of);} else if(wide){NATIVE("adcx","",a,b,f,o,of);} else {NATIVE("adcx","d",a,b,f,o,of);}
   r.g[8]=a;r.g[9]=b;r.flags=f|0x202;r.ip=0x1000;
   assert(jaguar_fast_integer(raw,6,&r)==18+k);assert(r.g[8]==o&&r.g[9]==b&&(r.flags&status)==(of&status)&&r.ip==0x1006&&(r.flags&~status)==0x202);count++;
  }
  const u8 mul[]={0x67,0x67,0xc4,0x42,0xbb,0xf6,0xf0};u64 hi,lo;
  asm volatile("mov %2,%%r8; mov %3,%%rdx; .byte 0x67,0x67,0xc4,0x42,0xbb,0xf6,0xf0; mov %%r14,%0; mov %%r8,%1":"=&r"(hi),"=&r"(lo):"r"(a),"r"(b):"r8","r14","rdx");
  r.g[8]=a;r.g[2]=b;r.flags=f;r.ip=0x1000;
  assert(jaguar_fast_integer(mul,7,&r)==103&&r.g[8]==lo&&r.g[14]==hi&&r.flags==f&&r.ip==0x1007);count++;
  const u8 mul_alias[]={0xc4,0x42,0xbb,0xf6,0xc0};
  asm volatile("mov %1,%%r8; mov %2,%%rdx; .byte 0xc4,0x42,0xbb,0xf6,0xc0; mov %%r8,%0":"=&r"(hi):"r"(a),"r"(b):"r8","rdx");
  r.g[8]=a;r.g[2]=b;r.ip=0x1000;assert(jaguar_fast_integer(mul_alias,5,&r)==100&&r.g[8]==hi&&r.flags==f);count++;
  const u8 mul32[]={0xc4,0x42,0x3b,0xf6,0xf0};u64 prod=(u64)(u32)a*(u32)b;
  r.g[8]=a;r.g[2]=b;r.ip=0x1000;assert(jaguar_fast_integer(mul32,5,&r)==100&&r.g[8]==(u32)prod&&r.g[14]==prod>>32&&r.flags==f&&r.ip==0x1005);count++;
 }
 const u8 bad[][7]={{0x66,0x4d,0x0f,0x38,0xf6,0x01},{0xf3,0x4d,0x0f,0x38,0xf5,0xc1},{0x66,0xf3,0x0f,0x38,0xf6,0xc1},{0x67,0x67,0xc4,0x42,0xbb,0xf6,0x30},{0xc4,0x42,0xbf,0xf6,0xf0},{0xc4,0x42,0xbb,0xf5,0xf0}};
 for(unsigned i=0;i<sizeof(bad)/sizeof(bad[0]);i++){struct pt_regs old=r;assert(!jaguar_fast_integer(bad[i],7,&r)&&!memcmp(&r,&old,sizeof(r)));count++;}
 for(int n=-1;n<5;n++){struct pt_regs old=r;assert(!jaguar_fast_integer((const u8[]){0x67,0xc4,0x42,0xbb,0xf6,0xf0},n,&r)&&!memcmp(&r,&old,sizeof(r)));count++;}
 printf("%u BOOT24 arithmetic native and rejection checks passed\n",count);return 0;
}
