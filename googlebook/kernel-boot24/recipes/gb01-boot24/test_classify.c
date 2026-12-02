/* SPDX-License-Identifier: GPL-2.0 */
#define main old_main
#include "test_dispatch.c"
#undef main
int main(void){u8 a[32],b[32],d[32],old[32];unsigned count=0;
 for(int i=0;i<32;i++){a[i]=i*13;b[i]=i*19;old[i]=i^0x57;}
 for(int op=0;op<256;op++){
  int (*fn[])(u8*,const u8*,const u8*,int,int)={jag_binary,jag_map2,jag_binary3,jag_map23};
  for(int j=0;j<4;j++){memcpy(d,old,32);int z=fn[j](d,a,b,0,op);assert(!memcmp(d,old,32));assert(z==fn[j](d,a,b,32,op));count++;}
 }
 for(int op=0x71;op<=0x73;op++)for(int g=0;g<8;g++){memcpy(d,old,32);int z=jag_shift_group(d,b,0,op,g,0);assert(!memcmp(d,old,32));assert(z==jag_shift_group(d,b,32,op,g,0));count++;}
 printf("%u zero-work vector classification equivalence checks passed\n",count);return 0;
}
