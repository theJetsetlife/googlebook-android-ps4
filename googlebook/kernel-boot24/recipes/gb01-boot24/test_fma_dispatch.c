/* SPDX-License-Identifier: GPL-2.0 */
#define main old_main
#include "test_dispatch.c"
#undef main
/* Native opcode oracle for the actual dispatcher. Explicit operands r=0,v=1,m=2. */
#define CASE(OP,NAME,TYPE,W,L) do { \
 for(int t=0;t<64;t++){ \
  struct pt_regs regs={0}; u8 raw[]={0xc4,0xe2,(u8)(0x71|((W)<<7)|((L)<<2)),OP,0xc2}; \
  struct insn in=dec(raw,5,0); u8 ref[32]; \
  memset(&xs,0,sizeof(xs));xs.i387.mxcsr=0x1f80|((t%4)<<13); \
  for(int j=0;j<32/(W?8:4);j++){TYPE x=(TYPE)(j+1)*0.75,y=(TYPE)(t+2)*0.0625,z=(TYPE)(t-j+1)*0.125;memcpy(xs.v[0]+j*sizeof(TYPE),&x,sizeof(TYPE));memcpy(xs.v[1]+j*sizeof(TYPE),&y,sizeof(TYPE));memcpy(xs.v[2]+j*sizeof(TYPE),&z,sizeof(TYPE));} \
  _mm_setcsr(xs.i387.mxcsr); \
  asm volatile("vmovdqu %1, %%ymm0; vmovdqu %2, %%ymm1; vmovdqu %3, %%ymm2; " NAME "; vmovdqu %%ymm0,%0":"=m"(ref):"m"(xs.v[0]),"m"(xs.v[1]),"m"(xs.v[2]):"ymm0","ymm1","ymm2","memory"); \
  u32 mx=_mm_getcsr(); assert(jaguar_fma(&in,&regs));assert(regs.ip==5);assert(!memcmp(ref,xs.v[0],32));assert(mx==xs.i387.mxcsr); tests++; \
 } } while(0)
int main(void){unsigned tests=0;u32 old=_mm_getcsr();
 CASE(0x96,"vfmaddsub132ps %%xmm2,%%xmm1,%%xmm0",float,0,0);
 CASE(0x96,"vfmaddsub132ps %%ymm2,%%ymm1,%%ymm0",float,0,1);
 CASE(0x96,"vfmaddsub132pd %%xmm2,%%xmm1,%%xmm0",double,1,0);
 CASE(0x96,"vfmaddsub132pd %%ymm2,%%ymm1,%%ymm0",double,1,1);
 CASE(0x97,"vfmsubadd132ps %%xmm2,%%xmm1,%%xmm0",float,0,0);
 CASE(0x97,"vfmsubadd132ps %%ymm2,%%ymm1,%%ymm0",float,0,1);
 CASE(0x97,"vfmsubadd132pd %%xmm2,%%xmm1,%%xmm0",double,1,0);
 CASE(0x97,"vfmsubadd132pd %%ymm2,%%ymm1,%%ymm0",double,1,1);
 CASE(0x98,"vfmadd132ps %%xmm2,%%xmm1,%%xmm0",float,0,0);
 CASE(0x98,"vfmadd132ps %%ymm2,%%ymm1,%%ymm0",float,0,1);
 CASE(0x98,"vfmadd132pd %%xmm2,%%xmm1,%%xmm0",double,1,0);
 CASE(0x98,"vfmadd132pd %%ymm2,%%ymm1,%%ymm0",double,1,1);
 CASE(0x99,"vfmadd132ss %%xmm2,%%xmm1,%%xmm0",float,0,0);
 CASE(0x99,"vfmadd132sd %%xmm2,%%xmm1,%%xmm0",double,1,0);
 CASE(0x9a,"vfmsub132ps %%xmm2,%%xmm1,%%xmm0",float,0,0);
 CASE(0x9a,"vfmsub132ps %%ymm2,%%ymm1,%%ymm0",float,0,1);
 CASE(0x9a,"vfmsub132pd %%xmm2,%%xmm1,%%xmm0",double,1,0);
 CASE(0x9a,"vfmsub132pd %%ymm2,%%ymm1,%%ymm0",double,1,1);
 CASE(0x9b,"vfmsub132ss %%xmm2,%%xmm1,%%xmm0",float,0,0);
 CASE(0x9b,"vfmsub132sd %%xmm2,%%xmm1,%%xmm0",double,1,0);
 CASE(0x9c,"vfnmadd132ps %%xmm2,%%xmm1,%%xmm0",float,0,0);
 CASE(0x9c,"vfnmadd132ps %%ymm2,%%ymm1,%%ymm0",float,0,1);
 CASE(0x9c,"vfnmadd132pd %%xmm2,%%xmm1,%%xmm0",double,1,0);
 CASE(0x9c,"vfnmadd132pd %%ymm2,%%ymm1,%%ymm0",double,1,1);
 CASE(0x9d,"vfnmadd132ss %%xmm2,%%xmm1,%%xmm0",float,0,0);
 CASE(0x9d,"vfnmadd132sd %%xmm2,%%xmm1,%%xmm0",double,1,0);
 CASE(0x9e,"vfnmsub132ps %%xmm2,%%xmm1,%%xmm0",float,0,0);
 CASE(0x9e,"vfnmsub132ps %%ymm2,%%ymm1,%%ymm0",float,0,1);
 CASE(0x9e,"vfnmsub132pd %%xmm2,%%xmm1,%%xmm0",double,1,0);
 CASE(0x9e,"vfnmsub132pd %%ymm2,%%ymm1,%%ymm0",double,1,1);
 CASE(0x9f,"vfnmsub132ss %%xmm2,%%xmm1,%%xmm0",float,0,0);
 CASE(0x9f,"vfnmsub132sd %%xmm2,%%xmm1,%%xmm0",double,1,0);
 CASE(0xa6,"vfmaddsub213ps %%xmm2,%%xmm1,%%xmm0",float,0,0);
 CASE(0xa6,"vfmaddsub213ps %%ymm2,%%ymm1,%%ymm0",float,0,1);
 CASE(0xa6,"vfmaddsub213pd %%xmm2,%%xmm1,%%xmm0",double,1,0);
 CASE(0xa6,"vfmaddsub213pd %%ymm2,%%ymm1,%%ymm0",double,1,1);
 CASE(0xa7,"vfmsubadd213ps %%xmm2,%%xmm1,%%xmm0",float,0,0);
 CASE(0xa7,"vfmsubadd213ps %%ymm2,%%ymm1,%%ymm0",float,0,1);
 CASE(0xa7,"vfmsubadd213pd %%xmm2,%%xmm1,%%xmm0",double,1,0);
 CASE(0xa7,"vfmsubadd213pd %%ymm2,%%ymm1,%%ymm0",double,1,1);
 CASE(0xa8,"vfmadd213ps %%xmm2,%%xmm1,%%xmm0",float,0,0);
 CASE(0xa8,"vfmadd213ps %%ymm2,%%ymm1,%%ymm0",float,0,1);
 CASE(0xa8,"vfmadd213pd %%xmm2,%%xmm1,%%xmm0",double,1,0);
 CASE(0xa8,"vfmadd213pd %%ymm2,%%ymm1,%%ymm0",double,1,1);
 CASE(0xa9,"vfmadd213ss %%xmm2,%%xmm1,%%xmm0",float,0,0);
 CASE(0xa9,"vfmadd213sd %%xmm2,%%xmm1,%%xmm0",double,1,0);
 CASE(0xaa,"vfmsub213ps %%xmm2,%%xmm1,%%xmm0",float,0,0);
 CASE(0xaa,"vfmsub213ps %%ymm2,%%ymm1,%%ymm0",float,0,1);
 CASE(0xaa,"vfmsub213pd %%xmm2,%%xmm1,%%xmm0",double,1,0);
 CASE(0xaa,"vfmsub213pd %%ymm2,%%ymm1,%%ymm0",double,1,1);
 CASE(0xab,"vfmsub213ss %%xmm2,%%xmm1,%%xmm0",float,0,0);
 CASE(0xab,"vfmsub213sd %%xmm2,%%xmm1,%%xmm0",double,1,0);
 CASE(0xac,"vfnmadd213ps %%xmm2,%%xmm1,%%xmm0",float,0,0);
 CASE(0xac,"vfnmadd213ps %%ymm2,%%ymm1,%%ymm0",float,0,1);
 CASE(0xac,"vfnmadd213pd %%xmm2,%%xmm1,%%xmm0",double,1,0);
 CASE(0xac,"vfnmadd213pd %%ymm2,%%ymm1,%%ymm0",double,1,1);
 CASE(0xad,"vfnmadd213ss %%xmm2,%%xmm1,%%xmm0",float,0,0);
 CASE(0xad,"vfnmadd213sd %%xmm2,%%xmm1,%%xmm0",double,1,0);
 CASE(0xae,"vfnmsub213ps %%xmm2,%%xmm1,%%xmm0",float,0,0);
 CASE(0xae,"vfnmsub213ps %%ymm2,%%ymm1,%%ymm0",float,0,1);
 CASE(0xae,"vfnmsub213pd %%xmm2,%%xmm1,%%xmm0",double,1,0);
 CASE(0xae,"vfnmsub213pd %%ymm2,%%ymm1,%%ymm0",double,1,1);
 CASE(0xaf,"vfnmsub213ss %%xmm2,%%xmm1,%%xmm0",float,0,0);
 CASE(0xaf,"vfnmsub213sd %%xmm2,%%xmm1,%%xmm0",double,1,0);
 CASE(0xb6,"vfmaddsub231ps %%xmm2,%%xmm1,%%xmm0",float,0,0);
 CASE(0xb6,"vfmaddsub231ps %%ymm2,%%ymm1,%%ymm0",float,0,1);
 CASE(0xb6,"vfmaddsub231pd %%xmm2,%%xmm1,%%xmm0",double,1,0);
 CASE(0xb6,"vfmaddsub231pd %%ymm2,%%ymm1,%%ymm0",double,1,1);
 CASE(0xb7,"vfmsubadd231ps %%xmm2,%%xmm1,%%xmm0",float,0,0);
 CASE(0xb7,"vfmsubadd231ps %%ymm2,%%ymm1,%%ymm0",float,0,1);
 CASE(0xb7,"vfmsubadd231pd %%xmm2,%%xmm1,%%xmm0",double,1,0);
 CASE(0xb7,"vfmsubadd231pd %%ymm2,%%ymm1,%%ymm0",double,1,1);
 CASE(0xb8,"vfmadd231ps %%xmm2,%%xmm1,%%xmm0",float,0,0);
 CASE(0xb8,"vfmadd231ps %%ymm2,%%ymm1,%%ymm0",float,0,1);
 CASE(0xb8,"vfmadd231pd %%xmm2,%%xmm1,%%xmm0",double,1,0);
 CASE(0xb8,"vfmadd231pd %%ymm2,%%ymm1,%%ymm0",double,1,1);
 CASE(0xb9,"vfmadd231ss %%xmm2,%%xmm1,%%xmm0",float,0,0);
 CASE(0xb9,"vfmadd231sd %%xmm2,%%xmm1,%%xmm0",double,1,0);
 CASE(0xba,"vfmsub231ps %%xmm2,%%xmm1,%%xmm0",float,0,0);
 CASE(0xba,"vfmsub231ps %%ymm2,%%ymm1,%%ymm0",float,0,1);
 CASE(0xba,"vfmsub231pd %%xmm2,%%xmm1,%%xmm0",double,1,0);
 CASE(0xba,"vfmsub231pd %%ymm2,%%ymm1,%%ymm0",double,1,1);
 CASE(0xbb,"vfmsub231ss %%xmm2,%%xmm1,%%xmm0",float,0,0);
 CASE(0xbb,"vfmsub231sd %%xmm2,%%xmm1,%%xmm0",double,1,0);
 CASE(0xbc,"vfnmadd231ps %%xmm2,%%xmm1,%%xmm0",float,0,0);
 CASE(0xbc,"vfnmadd231ps %%ymm2,%%ymm1,%%ymm0",float,0,1);
 CASE(0xbc,"vfnmadd231pd %%xmm2,%%xmm1,%%xmm0",double,1,0);
 CASE(0xbc,"vfnmadd231pd %%ymm2,%%ymm1,%%ymm0",double,1,1);
 CASE(0xbd,"vfnmadd231ss %%xmm2,%%xmm1,%%xmm0",float,0,0);
 CASE(0xbd,"vfnmadd231sd %%xmm2,%%xmm1,%%xmm0",double,1,0);
 CASE(0xbe,"vfnmsub231ps %%xmm2,%%xmm1,%%xmm0",float,0,0);
 CASE(0xbe,"vfnmsub231ps %%ymm2,%%ymm1,%%ymm0",float,0,1);
 CASE(0xbe,"vfnmsub231pd %%xmm2,%%xmm1,%%xmm0",double,1,0);
 CASE(0xbe,"vfnmsub231pd %%ymm2,%%ymm1,%%ymm0",double,1,1);
 CASE(0xbf,"vfnmsub231ss %%xmm2,%%xmm1,%%xmm0",float,0,0);
 CASE(0xbf,"vfnmsub231sd %%xmm2,%%xmm1,%%xmm0",double,1,0);
 /* Memory operand, scalar upper half preserved, unsupported cases fail closed. */
 struct pt_regs regs={0};u8 raw[]={0xc4,0xe2,0xf1,0xa9,0x06};struct insn in=dec(raw,5,0);
 memset(&xs,0,sizeof(xs));xs.i387.mxcsr=0x1f80;double a=2,b=3,c=4,d=10;memcpy(xs.v[0],&a,8);memcpy(xs.v[1],&b,8);memcpy(mem,&c,8);regs.g[6]=(uintptr_t)mem;assert(jaguar_fma(&in,&regs));assert(!memcmp(xs.v[0],&d,8));tests++;
 u64 nan=0x7ff8000000000000ULL;memcpy(mem,&nan,8);u8 saved[32];memcpy(saved,xs.v[0],32);unsigned long ip=regs.ip;assert(!jaguar_fma(&in,&regs));assert(regs.ip==ip&&!memcmp(saved,xs.v[0],32));tests++;
 regs.g[6]=1;int n=faults;assert(jaguar_fma(&in,&regs));assert(faults==n+1&&regs.ip==ip&&!memcmp(saved,xs.v[0],32));tests++;
 _mm_setcsr(old);printf("%u FMA dispatch cases passed\n",tests);return 0;}
