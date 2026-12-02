/* SPDX-License-Identifier: GPL-2.0 */
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <assert.h>
#include <immintrin.h>
typedef uint64_t u64;typedef uint8_t u8;typedef int64_t s64;
#include "jaguar_ops.h"
static u64 state=0xa7fb23a987ULL;
static u64 rng(void){state^=state<<13;state^=state>>7;return state^=state<<17;}
int main(void){u8 a[32],b[32],d[32],e[32];unsigned long tests=0;
for(int t=0;t<4096;t++){for(int i=0;i<32;i++){a[i]=rng();b[i]=rng();}if(!(t&7))memcpy(b,a,32);
 __m256i A=_mm256_loadu_si256((void*)a),B=_mm256_loadu_si256((void*)b),R;
 #define CMP(expr) do{R=(expr);_mm256_storeu_si256((void*)e,R);assert(!memcmp(d,e,32));tests++;}while(0)
 #define TEST(op,expr) do{assert(jag_map2(d,a,b,32,op));CMP(expr);}while(0)
 TEST(0x29,_mm256_cmpeq_epi64(A,B));TEST(0x37,_mm256_cmpgt_epi64(A,B));
 TEST(0x38,_mm256_min_epi8(A,B));TEST(0x39,_mm256_min_epi32(A,B));TEST(0x3a,_mm256_min_epu16(A,B));TEST(0x3b,_mm256_min_epu32(A,B));
 TEST(0x3c,_mm256_max_epi8(A,B));TEST(0x3d,_mm256_max_epi32(A,B));TEST(0x3e,_mm256_max_epu16(A,B));TEST(0x3f,_mm256_max_epu32(A,B));
 TEST(0x40,_mm256_mullo_epi32(A,B));TEST(0x08,_mm256_sign_epi8(A,B));TEST(0x09,_mm256_sign_epi16(A,B));TEST(0x0a,_mm256_sign_epi32(A,B));TEST(0x00,_mm256_shuffle_epi8(A,B));
 jag_permute32(d,a,b);CMP(_mm256_permutevar8x32_epi32(B,A));
 __m128i X=_mm256_castsi256_si128(B);
 #define W(in,out,sg,expr) do{jag_widen(d,b,32,in,out,sg);CMP(expr);}while(0)
 W(1,2,1,_mm256_cvtepi8_epi16(X));W(1,4,1,_mm256_cvtepi8_epi32(X));W(1,8,1,_mm256_cvtepi8_epi64(X));W(2,4,1,_mm256_cvtepi16_epi32(X));W(2,8,1,_mm256_cvtepi16_epi64(X));W(4,8,1,_mm256_cvtepi32_epi64(X));
 W(1,2,0,_mm256_cvtepu8_epi16(X));W(1,4,0,_mm256_cvtepu8_epi32(X));W(1,8,0,_mm256_cvtepu8_epi64(X));W(2,4,0,_mm256_cvtepu16_epi32(X));W(2,8,0,_mm256_cvtepu16_epi64(X));W(4,8,0,_mm256_cvtepu32_epi64(X));
 for(int n=4;n<=8;n*=2){memset(d,0,32);for(int i=0;i<32/n;i++)if(jag_mask_lane(a,n,i))memcpy(d+i*n,b+i*n,n);CMP(n==4?_mm256_maskload_epi32((const int*)b,A):_mm256_maskload_epi64((const long long*)b,A));}
 for(int i=0;i<4;i++)jag_put(b+8*i,8,rng()%129);B=_mm256_loadu_si256((void*)b);
 for(int k=0;k<2;k++){for(int i=0;i<32;i+=8)jag_put(d+i,8,jag_shift(jag_get(a+i,8),jag_get(b+i,8),64,k));CMP(k?_mm256_srlv_epi64(A,B):_mm256_sllv_epi64(A,B));}
 }
 printf("%lu extra native AVX2 comparisons passed\n",tests);return 0;}
