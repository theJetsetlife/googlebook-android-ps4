/* SPDX-License-Identifier: GPL-2.0 */
#include <stdint.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <assert.h>
#include <immintrin.h>
#include <string.h>
typedef uint64_t u64;typedef uint32_t u32;
#include "jaguar_fma.h"
static u64 state=0x9279a0b4c39d32abULL;
static u64 rand64(void){state^=state<<13;state^=state>>7;state^=state<<17;return state;}
static u64 bits(bool w,int mode){u64 r=rand64();int f=w?52:23,eb=w?11:8,b=w?1023:127;u64 exp=mode?1+r%((1<<eb)-2):b+(int)(r%41)-20;return ((r>>(63))<<(f+eb))|(exp<<f)|(r&(((u64)1<<f)-1));}
static u64 native(u64 a,u64 b,u64 c,bool w,u32 mx,u32 *flags){
 _mm_setcsr(mx);if(w){__m128d x,y,z; x=_mm_castsi128_pd(_mm_cvtsi64_si128(a));y=_mm_castsi128_pd(_mm_cvtsi64_si128(b));z=_mm_castsi128_pd(_mm_cvtsi64_si128(c));asm volatile("vfmadd213sd %2,%1,%0":"+x"(x):"x"(y),"x"(z));a=_mm_cvtsi128_si64(_mm_castpd_si128(x));}else{__m128 x,y,z;x=_mm_castsi128_ps(_mm_cvtsi32_si128(a));y=_mm_castsi128_ps(_mm_cvtsi32_si128(b));z=_mm_castsi128_ps(_mm_cvtsi32_si128(c));asm volatile("vfmadd213ss %2,%1,%0":"+x"(x):"x"(y),"x"(z));a=(u32)_mm_cvtsi128_si32(_mm_castps_si128(x));}*flags=_mm_getcsr()&63;return a;}
int main(void){unsigned pass=0,reject=0;u32 orig=_mm_getcsr();for(int w=0;w<2;w++)for(int rc=0;rc<4;rc++)for(int i=0;i<50000;i++){
 u64 a=bits(w,i&1),b=bits(w,i&1),c=bits(w,i&1),out=0,ref,sign=1ULL<<(w?63:31);u32 flags=0,nflags,mx=0x1f80|(rc<<13);bool np=i&2,nz=i&4;
 if(i%31==0)a&=sign;if(i%37==0)c&=sign;if(i%43==0){b=w?0x3ff0000000000000ULL:0x3f800000;c=a^sign;np=nz=false;}
 if(!jag_fma_bits(a,b,c,w,np,nz,mx,&out,&flags)){reject++;continue;}
 ref=native(a^(np?sign:0),b,c^(nz?sign:0),w,mx,&nflags);
 if(out!=ref||flags!=nflags){fprintf(stderr,"mismatch w=%d rc=%d a=%llx b=%llx c=%llx got=%llx expected=%llx flags=%x/%x\n",w,rc,(unsigned long long)a,(unsigned long long)b,(unsigned long long)c,(unsigned long long)out,(unsigned long long)ref,flags,nflags);return 1;}pass++;
 }
 _mm_setcsr(orig);printf("FMA normal/zero cases: %u passed; %u unsupported cases rejected\n",pass,reject);return 0;}
