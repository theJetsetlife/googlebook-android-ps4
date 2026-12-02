/* SPDX-License-Identifier: GPL-2.0 */
#define main old_main
#include "test_dispatch.c"
#undef main
#include "jaguar_boot23.h"
static u64 rng_state=0x13fa7b6c2185ULL;
static u64 next(void){rng_state^=rng_state<<13;rng_state^=rng_state>>7;return rng_state^=rng_state<<17;}
static void execute(struct pt_regs *r,const u8 *raw,int n){struct insn in=dec(raw,n,0);unsigned long ip=r->ip;assert(jaguar_fp_moves(&in,r));assert(r->ip==ip+n);}
#define DO(...) do {const u8 code[]={__VA_ARGS__};execute(&regs,code,sizeof(code));}while(0)
int main(void){unsigned tests=0;struct pt_regs regs={0};u8 want[32];
 for(int t=0;t<8192;t++){
  for(int j=0;j<32;j++){xs.v[0][j]=next();xs.v[1][j]=next();xs.v[4][j]=next();mem[j]=next();}
  __m256 A=_mm256_castsi256_ps(_mm256_loadu_si256((void*)xs.v[0]));__m256i I=_mm256_loadu_si256((void*)xs.v[1]);
  _mm256_storeu_ps((void*)want,_mm256_permutevar8x32_ps(A,I));DO(0xc4,0xe2,0x75,0x16,0xc0);assert(!memcmp(want,xs.v[0],32));tests++;
  _mm_storeu_ps((void*)want,_mm_broadcastss_ps(_mm_loadu_ps((void*)xs.v[0])));memset(want+16,0,16);DO(0xc4,0xe2,0x79,0x18,0xe0);assert(!memcmp(want,xs.v[4],32));tests++;
  _mm256_storeu_ps((void*)want,_mm256_broadcastss_ps(_mm_loadu_ps((void*)xs.v[0])));DO(0xc4,0xe2,0x7d,0x18,0xe0);assert(!memcmp(want,xs.v[4],32));tests++;
  _mm256_storeu_pd((void*)want,_mm256_broadcastsd_pd(_mm_loadu_pd((void*)xs.v[0])));DO(0xc4,0xe2,0x7d,0x19,0xe0);assert(!memcmp(want,xs.v[4],32));tests++;
  regs.g[6]=(uintptr_t)mem;
  _mm256_storeu_ps((void*)want,_mm256_permutevar8x32_ps(_mm256_loadu_ps((void*)mem),I));DO(0xc4,0xe2,0x75,0x16,0x06);assert(!memcmp(want,xs.v[0],32));tests++;
  _mm256_storeu_ps((void*)want,_mm256_broadcast_ss((void*)mem));DO(0xc4,0xe2,0x7d,0x18,0x26);assert(!memcmp(want,xs.v[4],32));tests++;
  _mm256_storeu_pd((void*)want,_mm256_broadcast_sd((void*)mem));DO(0xc4,0xe2,0x7d,0x19,0x26);assert(!memcmp(want,xs.v[4],32));tests++;
  _mm256_storeu_ps((void*)want,_mm256_broadcast_ps((void*)mem));DO(0xc4,0xe2,0x7d,0x1a,0x26);assert(!memcmp(want,xs.v[4],32));tests++;
  /* Actual fault bytes: addr32 addr32 mulx r14,r8,r8. */
  u64 x=next(),y=next(),hi,lo;const u8 mul[]={0x67,0x67,0xc4,0x42,0xbb,0xf6,0xf0};
  asm volatile("mov %2,%%r8; mov %3,%%rdx; .byte 0x67,0x67,0xc4,0x42,0xbb,0xf6,0xf0; mov %%r14,%0; mov %%r8,%1":"=&r"(hi),"=&r"(lo):"r"(x),"r"(y):"r8","r14","rdx");
  regs.g[8]=x;regs.g[2]=y;regs.flags=next();unsigned long flags=regs.flags,ip=regs.ip;
  assert(jaguar_prefixed_mulx(mul,sizeof(mul),&regs));assert(regs.g[14]==hi&&regs.g[8]==lo&&regs.flags==flags&&regs.ip==ip+7);tests++;
  /* 32-bit form clears upper destination bits. */
  const u8 mul32[]={0x67,0xc4,0x42,0x3b,0xf6,0xf0};unsigned long long prod=(u64)(u32)x*(u32)y;
  regs.g[8]=x;regs.g[2]=y;regs.g[14]=~0ULL;assert(jaguar_prefixed_mulx(mul32,sizeof(mul32),&regs));assert(regs.g[14]==prod>>32&&regs.g[8]==(u32)prod&&regs.flags==flags);tests++;
 }
 /* Read only the scalar width; guard page model, destination unchanged on failure. */
 limit=4;regs.g[6]=(uintptr_t)mem;DO(0xc4,0xe2,0x79,0x18,0x26);tests++;
 memcpy(want,xs.v[4],32);const u8 badread[]={0xc4,0xe2,0x7d,0x19,0x26};struct insn in=dec(badread,5,0);unsigned long ip=regs.ip;assert(jaguar_fp_moves(&in,&regs)&&faults==1&&regs.ip==ip&&!memcmp(want,xs.v[4],32));tests++;
 const u8 invalid[][5]={{0xc4,0xe2,0x71,0x16,0xc0},{0xc4,0xe2,0x71,0x18,0xe0},{0xc4,0xe2,0xf9,0x18,0xe0},{0xc4,0xe2,0x79,0x19,0xe0},{0xc4,0xe2,0x7d,0x1a,0xe0}};
 for(int i=0;i<5;i++){in=dec(invalid[i],5,0);assert(!jaguar_fp_moves(&in,&regs)&&regs.ip==ip);tests++;}
 const u8 badmul[][7]={{0x67,0x67,0xc4,0x42,0xbb,0xf6,0x30},{0x67,0x66,0xc4,0x42,0xbb,0xf6,0xf0},{0x67,0x67,0xc4,0x42,0xbf,0xf6,0xf0}};
 for(int i=0;i<3;i++){assert(!jaguar_prefixed_mulx(badmul[i],7,&regs)&&regs.ip==ip);tests++;}assert(!jaguar_prefixed_mulx(badmul[0],4,&regs));tests++;
 printf("%u BOOT23 dispatcher, native comparisons and reject/fault tests passed\n",tests);return 0;
}
