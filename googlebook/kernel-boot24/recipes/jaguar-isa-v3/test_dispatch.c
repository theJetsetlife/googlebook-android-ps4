/* SPDX-License-Identifier: GPL-2.0 */
/* Simulated kernel register/uaccess integration for exact opcode forms.
 * This exercises the actual dispatch headers, not Linux's instruction decoder. */
#include <stdint.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>
#include <assert.h>
#include <immintrin.h>
typedef uint8_t u8;typedef int8_t s8;typedef int32_t s32;typedef uint32_t u32;typedef uint64_t u64;typedef int64_t s64;
#define __user
#define min(a,b) ((a)<(b)?(a):(b))
#define max(a,b) ((a)>(b)?(a):(b))
#define X86_MODRM_MOD(m) ((m)>>6)
#define X86_FEATURE_AVX 1
#define X86_FEATURE_XSAVE 2
#define boot_cpu_has(x) 1
#define SIGSEGV 11
#define SEGV_MAPERR 1
#define X86_EFLAGS_CF 1
#define X86_EFLAGS_OF 2048
#define X86_EFLAGS_ZF 64
#define X86_EFLAGS_SF 128
struct fld {int nbytes;union{unsigned value;u8 bytes[4];};};
struct insn {struct fld prefixes,opcode,modrm,vex_prefix,rex_prefix,immediate,sib,displacement;int length;};
struct pt_regs {unsigned long g[16],flags,ip;};
struct xregs_state {u8 v[16][32];};static struct xregs_state xs;static u8 mem[256];static int faults;static unsigned long fault_at;static unsigned long limit=sizeof(mem);static unsigned long *gpr(struct pt_regs *r,int n){return &r->g[n];}
static void *insn_get_addr_ref(struct insn *in,struct pt_regs *regs){(void)in;return (void*)regs->g[6];}
static int safe_mem(const void *a,int n){return (uintptr_t)a>=(uintptr_t)mem&&(uintptr_t)a-(uintptr_t)mem<=limit&&(unsigned)n<=limit-((uintptr_t)a-(uintptr_t)mem);}
static int copy_from_user(void *d,const void *a,int n){if(!safe_mem(a,n))return n;memcpy(d,a,n);return 0;}
static int copy_to_user(void *d,const void *a,int n){if(!safe_mem(d,n))return n;memcpy(d,a,n);return 0;}
static void force_sig_fault(int sig,int code,void *addr){assert(sig==11&&code==1);faults++;fault_at=(uintptr_t)addr;}
static struct xregs_state *fpu_emu_begin(void){return &xs;}static void fpu_emu_end(void){}
static void vreg_load(struct xregs_state *x,int n,int len,u8 *out){assert(n>=0&&n<16&&(len==16||len==32));memcpy(out,x->v[n],len);}
static void vreg_store(struct xregs_state *x,int n,int len,const u8 *out,bool vex){assert(n>=0&&n<16&&(len==16||len==32));memcpy(x->v[n],out,len);if(vex&&len==16)memset(x->v[n]+16,0,16);}
#include "jaguar_ext.h"
static struct insn dec(const u8 *p,int n,int immediate){struct insn in={0};int v=p[0]==0xc4?3:2;in.vex_prefix.nbytes=v;memcpy(in.vex_prefix.bytes,p,v);in.opcode.nbytes=in.modrm.nbytes=1;in.opcode.value=p[v];in.modrm.value=p[v+1];if((p[v+1]>>6)!=3&&(p[v+1]&7)==4){in.sib.nbytes=1;in.sib.value=p[v+2];}if(immediate){in.immediate.nbytes=1;in.immediate.value=p[n-1];}in.length=n;return in;}
#define RUN(imm,...) do{const u8 raw[]={__VA_ARGS__};struct insn in=dec(raw,sizeof(raw),imm);assert(jaguar_vector(&in,&regs));}while(0)
int main(void){struct pt_regs regs={0};u8 want[32];u8 old[32];int i,j;unsigned tests=0;
 for(int t=0;t<512;t++){
 for(i=0;i<16;i++)for(j=0;j<32;j++)xs.v[i][j]=(i*71+j*13+t*17)&255;
 __m256i A=_mm256_loadu_si256((void*)xs.v[9]),B=_mm256_loadu_si256((void*)xs.v[8]);
 _mm256_storeu_si256((void*)want,_mm256_sad_epu8(A,B));RUN(0,0xc4,0x41,0x35,0xf6,0xc8);assert(!memcmp(want,xs.v[9],32));tests++;
 _mm256_storeu_si256((void*)want,_mm256_slli_epi64(B,7));RUN(1,0xc4,0xc1,0x35,0x73,0xf0,7);assert(!memcmp(want,xs.v[9],32));tests++;
 _mm256_storeu_si256((void*)want,_mm256_permute4x64_epi64(B,0x39));RUN(1,0xc4,0x43,0xfd,0,0xc8,0x39);assert(!memcmp(want,xs.v[9],32));tests++;
 for(i=0;i<256;i++)mem[i]=i+t;
 regs.g[6]=(uintptr_t)mem+32;for(i=0;i<8;i++)jag_put(xs.v[8]+4*i,4,(u32)(i-2));for(i=0;i<8;i++)jag_put(xs.v[10]+4*i,4,(i+t)&1?0xffffffff:0);
 memcpy(old,xs.v[9],32);__m128i dd=_mm_loadu_si128((void*)old),mm=_mm_loadu_si128((void*)xs.v[10]);__m256i ii=_mm256_loadu_si256((void*)xs.v[8]);
 /* QD gather uses 64-bit indices, so reset them and use the correct native form. */
 for(i=0;i<4;i++)jag_put(xs.v[8]+8*i,8,(u64)(i-2));ii=_mm256_loadu_si256((void*)xs.v[8]);
 _mm_storeu_si128((void*)want,_mm256_mask_i64gather_epi32(dd,(const int*)(mem+32),ii,mm,4));memset(want+16,0,16);
 RUN(0,0xc4,0x22,0x2d,0x91,0x0c,0x86);assert(!memcmp(want,xs.v[9],32));for(i=0;i<32;i++)assert(xs.v[10][i]==0);tests++;
 for(i=0;i<4;i++)jag_put(xs.v[9]+8*i,8,(i+t)&1?~0ULL:0);for(i=0;i<32;i++)xs.v[8][i]=i+t;memset(mem,0x42,32);regs.g[6]=(uintptr_t)mem;
 RUN(0,0xc4,0x62,0xb5,0x8e,0x06);for(i=0;i<32;i++)assert(mem[i]==(((i/8+t)&1)?(u8)(i+t):0x42));tests++;
 RUN(1,0xc4,0x63,0x7d,0x39,0x0e,1);assert(!memcmp(mem,xs.v[9]+16,16));tests++;
 }
 /* Candidate 010 desktop_init_dev_config SIGILL at ELF VA 0x27902:
  * VPERMPD ymm0,ymm0,0xc4. Exercise the exact encoding and aliasing,
  * preserve flags and other vector registers, and advance by six bytes. */
 for(int t=0;t<512;t++){
  struct xregs_state before;
  for(i=0;i<16;i++)for(j=0;j<32;j++)xs.v[i][j]=(i*71+j*13+t*17)&255;
  before=xs;
  __m256d source=_mm256_loadu_pd((const double*)before.v[0]);
  _mm256_storeu_pd((double*)want,_mm256_permute4x64_pd(source,0xc4));
  regs.ip=0x27902;regs.flags=0xad7;
  RUN(1,0xc4,0xe3,0xfd,0x01,0xc0,0xc4);
  assert(!memcmp(want,xs.v[0],32));
  assert(!memcmp(before.v[1],xs.v[1],15*32));
  assert(regs.ip==0x27908&&regs.flags==0xad7);tests++;
 }
 /* Fault: gather first lane valid, second invalid, subsequent lanes unaccessed. */
 memset(&xs,0,sizeof(xs));regs.g[6]=(uintptr_t)mem;limit=32;for(i=0;i<4;i++){jag_put(xs.v[8]+8*i,8,i==1?100:0);jag_put(xs.v[10]+4*i,4,0x80000000);}
 unsigned long ip=regs.ip;RUN(0,0xc4,0x22,0x2d,0x91,0x0c,0x86);assert(faults==1&&fault_at==(uintptr_t)mem+400&&regs.ip==ip);assert(jag_get(xs.v[9],4)==jag_get(mem,4));assert(jag_get(xs.v[10],4)==0&&jag_get(xs.v[10]+4,4)==0xffffffff);tests++;
 /* All-off masked store must not access even an invalid address. */
 memset(xs.v[9],0,32);regs.g[6]=1;RUN(0,0xc4,0x62,0xb5,0x8e,0x06);assert(faults==1);tests++;
 printf("%u dispatch/register/memory tests passed\n",tests);return 0;}
