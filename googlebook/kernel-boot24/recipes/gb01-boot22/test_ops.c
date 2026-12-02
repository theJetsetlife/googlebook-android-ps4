/* SPDX-License-Identifier: GPL-2.0 */
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <assert.h>
#include <immintrin.h>
typedef uint64_t u64;typedef uint8_t u8;typedef int64_t s64;
#include "jaguar_ops.h"
static u64 state=0xdecaf12345678ULL;
static u64 rng(void){state^=state<<13;state^=state>>7;return state^=state<<17;}
int main(void){u8 a[32],b[32],d[32],e[32];unsigned long tests=0;
 for(int t=0;t<4096;t++){for(int i=0;i<32;i++){a[i]=rng();b[i]=rng();}
 __m256i A=_mm256_loadu_si256((void*)a),B=_mm256_loadu_si256((void*)b),R;
 #define TEST(op,expr) do {assert(jag_binary(d,a,b,32,op));R=(expr);_mm256_storeu_si256((void*)e,R);assert(!memcmp(d,e,32));tests++;}while(0)
 TEST(0xfc,_mm256_add_epi8(A,B));TEST(0xfd,_mm256_add_epi16(A,B));TEST(0xfe,_mm256_add_epi32(A,B));TEST(0xd4,_mm256_add_epi64(A,B));
 TEST(0xf8,_mm256_sub_epi8(A,B));TEST(0xf9,_mm256_sub_epi16(A,B));TEST(0xfa,_mm256_sub_epi32(A,B));TEST(0xfb,_mm256_sub_epi64(A,B));
 TEST(0xdb,_mm256_and_si256(A,B));TEST(0xdf,_mm256_andnot_si256(A,B));TEST(0xeb,_mm256_or_si256(A,B));TEST(0xef,_mm256_xor_si256(A,B));
 TEST(0x74,_mm256_cmpeq_epi8(A,B));TEST(0x75,_mm256_cmpeq_epi16(A,B));TEST(0x76,_mm256_cmpeq_epi32(A,B));TEST(0x64,_mm256_cmpgt_epi8(A,B));TEST(0x65,_mm256_cmpgt_epi16(A,B));TEST(0x66,_mm256_cmpgt_epi32(A,B));TEST(0xd5,_mm256_mullo_epi16(A,B));
 jag_lane(d,a,b,1,0);_mm_storeu_si128((void*)e,_mm256_extracti128_si256(A,1));assert(!memcmp(d,e,16));tests++;
 jag_lane(d,a,b,1,1);_mm256_storeu_si256((void*)e,_mm256_inserti128_si256(A,_mm256_castsi256_si128(B),1));assert(!memcmp(d,e,32));tests++;
 jag_lane(d,a,b,0x31,2);_mm256_storeu_si256((void*)e,_mm256_permute2x128_si256(A,B,0x31));assert(!memcmp(d,e,32));tests++;
 jag_lane(d,a,b,0x83,2);_mm256_storeu_si256((void*)e,_mm256_permute2x128_si256(A,B,0x83));assert(!memcmp(d,e,32));tests++;
 u64 x=rng(),m=rng();assert(jag_deposit(x,m,0)==_pdep_u64(x,m));assert(jag_deposit(x,m,1)==_pext_u64(x,m));tests+=2;
 for(int i=0;i<8;i++)jag_put(b+4*i,4,rng()%65);
 B=_mm256_loadu_si256((void*)b);
 for(int k=0;k<3;k++){for(int i=0;i<32;i+=4)jag_put(d+i,4,jag_shift(jag_get(a+i,4),jag_get(b+i,4),32,k));R=k==0?_mm256_sllv_epi32(A,B):k==1?_mm256_srlv_epi32(A,B):_mm256_srav_epi32(A,B);_mm256_storeu_si256((void*)e,R);assert(!memcmp(d,e,32));tests++;}
 }
 printf("%lu native AVX2/BMI2 comparisons passed\n",tests);return 0;}
