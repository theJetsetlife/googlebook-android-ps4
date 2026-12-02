/* SPDX-License-Identifier: GPL-2.0 */
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <assert.h>
#include <immintrin.h>
typedef uint8_t u8;typedef uint64_t u64;typedef int64_t s64;
#include "jaguar_ops.h"
static u64 state=0xe8be95cb3578ULL;
static u64 rng(void){state^=state<<13;state^=state>>7;return state^=state<<17;}
int main(void){u8 a[32],b[32],d[32],e[32];unsigned long tests=0;
 for(int t=0;t<4096;t++){
 for(int i=0;i<32;i++){a[i]=rng();b[i]=rng();}if(!(t&15)){memset(a,0x80,32);memset(b,0x80,32);}if((t&15)==1){memset(a,255,32);memset(b,0,32);}
 __m256i A=_mm256_loadu_si256((void*)a),B=_mm256_loadu_si256((void*)b),R;
 #define CMP(expr) do {R=(expr);_mm256_storeu_si256((void*)e,R);if(memcmp(d,e,32)){fprintf(stderr,"Mismatch line %d case %d\n",__LINE__,t);return 1;}tests++;}while(0)
 #define T(op,expr) do {assert(jag_binary3(d,a,b,32,op));CMP(expr);}while(0)
 #define M(op,expr) do {assert(jag_map23(d,a,b,32,op));CMP(expr);}while(0)
 T(0xf6,_mm256_sad_epu8(A,B));
 T(0xec,_mm256_adds_epi8(A,B));T(0xed,_mm256_adds_epi16(A,B));T(0xdc,_mm256_adds_epu8(A,B));T(0xdd,_mm256_adds_epu16(A,B));
 T(0xe8,_mm256_subs_epi8(A,B));T(0xe9,_mm256_subs_epi16(A,B));T(0xd8,_mm256_subs_epu8(A,B));T(0xd9,_mm256_subs_epu16(A,B));
 T(0xe0,_mm256_avg_epu8(A,B));T(0xe3,_mm256_avg_epu16(A,B));
 T(0xda,_mm256_min_epu8(A,B));T(0xde,_mm256_max_epu8(A,B));T(0xea,_mm256_min_epi16(A,B));T(0xee,_mm256_max_epi16(A,B));
 T(0xe4,_mm256_mulhi_epu16(A,B));T(0xe5,_mm256_mulhi_epi16(A,B));T(0xf4,_mm256_mul_epu32(A,B));T(0xf5,_mm256_madd_epi16(A,B));
 T(0x60,_mm256_unpacklo_epi8(A,B));T(0x61,_mm256_unpacklo_epi16(A,B));T(0x62,_mm256_unpacklo_epi32(A,B));T(0x6c,_mm256_unpacklo_epi64(A,B));
 T(0x68,_mm256_unpackhi_epi8(A,B));T(0x69,_mm256_unpackhi_epi16(A,B));T(0x6a,_mm256_unpackhi_epi32(A,B));T(0x6d,_mm256_unpackhi_epi64(A,B));
 T(0x63,_mm256_packs_epi16(A,B));T(0x67,_mm256_packus_epi16(A,B));T(0x6b,_mm256_packs_epi32(A,B));
 M(0x1c,_mm256_abs_epi8(B));M(0x1d,_mm256_abs_epi16(B));M(0x1e,_mm256_abs_epi32(B));M(0x28,_mm256_mul_epi32(A,B));M(0x2b,_mm256_packus_epi32(A,B));M(0x04,_mm256_maddubs_epi16(A,B));M(0x0b,_mm256_mulhrs_epi16(A,B));
 M(0x01,_mm256_hadd_epi16(A,B));M(0x02,_mm256_hadd_epi32(A,B));M(0x03,_mm256_hadds_epi16(A,B));M(0x05,_mm256_hsub_epi16(A,B));M(0x06,_mm256_hsub_epi32(A,B));M(0x07,_mm256_hsubs_epi16(A,B));
 #define S(op,g,c,expr) do{assert(jag_shift_group(d,b,32,op,g,c));CMP(expr);}while(0)
 S(0x71,2,7,_mm256_srli_epi16(B,7));S(0x72,2,31,_mm256_srli_epi32(B,31));S(0x73,2,64,_mm256_srli_epi64(B,64));
 S(0x71,4,19,_mm256_srai_epi16(B,19));S(0x72,4,8,_mm256_srai_epi32(B,8));S(0x71,6,8,_mm256_slli_epi16(B,8));S(0x72,6,0,_mm256_slli_epi32(B,0));S(0x73,6,63,_mm256_slli_epi64(B,63));
 S(0x73,3,5,_mm256_srli_si256(B,5));S(0x73,7,13,_mm256_slli_si256(B,13));S(0x73,7,16,_mm256_slli_si256(B,16));
 #define I(k,imm,expr) do{jag_imm3(d,a,b,32,k,imm);CMP(expr);}while(0)
 I(0,0x39,_mm256_permute4x64_epi64(B,0x39));I(1,0x96,_mm256_blend_epi32(A,B,0x96));I(2,0x5a,_mm256_blend_epi16(A,B,0x5a));I(3,19,_mm256_alignr_epi8(A,B,19));I(3,32,_mm256_alignr_epi8(A,B,32));I(4,0x72,_mm256_shuffle_epi32(B,0x72));I(5,0x1b,_mm256_shufflehi_epi16(B,0x1b));I(6,0x1b,_mm256_shufflelo_epi16(B,0x1b));
 }
 printf("%lu new native AVX2 comparisons passed\n",tests);return 0;}
