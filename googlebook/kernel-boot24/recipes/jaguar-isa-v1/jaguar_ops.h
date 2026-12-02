/* SPDX-License-Identifier: GPL-2.0 */
/* Pure integer operations; usable by kernel and host test harness. */
#ifndef JAGUAR_OPS_H
#define JAGUAR_OPS_H
static inline u64 jag_mask(int bits) { return bits == 64 ? ~(u64)0 : ((u64)1 << bits)-1; }
static inline u64 jag_get(const u8 *p, int n) { u64 v=0; int i; for(i=0;i<n;i++) v|=(u64)p[i]<<(8*i); return v; }
static inline void jag_put(u8 *p,int n,u64 v) { int i; for(i=0;i<n;i++) p[i]=v>>(8*i); }
static inline u64 jag_shift(u64 x,u64 c,int bits,int kind) {
 u64 m=jag_mask(bits); x&=m;
 if(c>=(u64)bits) return kind==2 && (x&((u64)1<<(bits-1))) ? m : 0;
 if(kind==0) return (x<<c)&m;
 if(kind==1 || !c) return x>>c;
 return (x>>c) | ((x&((u64)1<<(bits-1))) ? (m^(m>>c)) : 0);
}
static inline u64 jag_deposit(u64 x,u64 mask,int extract) {
 u64 out=0, bit=1; while(mask) { u64 low=mask & (0-mask); if(extract) { if(x&low) out|=bit; } else if(x&bit) out|=low; mask^=low; bit<<=1; } return out;
}
static inline void jag_lane(u8 *d,const u8 *a,const u8 *b,int imm,int kind) {
 int i,j; if(kind==0) { for(i=0;i<16;i++) d[i]=a[16*(imm&1)+i]; return; }
 if(kind==1) { for(i=0;i<32;i++) d[i]=(i/16==(imm&1))?b[i%16]:a[i]; return; }
 for(i=0;i<2;i++) { int sel=(imm>>(4*i))&3; const u8 *s=sel&2?b:a; for(j=0;j<16;j++) d[16*i+j]=(imm&(8<<(4*i)))?0:s[16*(sel&1)+j]; }
}
/* map 1 packed integer binary opcodes, no saturation or alignment assumptions. */
static inline int jag_binary(u8 *d,const u8 *a,const u8 *b,int len,int op) {
 int n=0,k=0,i; u64 x,y,v;
 switch(op) {
 case 0xfc:n=1;k=0;break; case 0xfd:n=2;k=0;break; case 0xfe:n=4;k=0;break;case 0xd4:n=8;k=0;break;
 case 0xf8:n=1;k=1;break; case 0xf9:n=2;k=1;break; case 0xfa:n=4;k=1;break;case 0xfb:n=8;k=1;break;
 case 0xdb:n=1;k=2;break;case 0xdf:n=1;k=3;break;case 0xeb:n=1;k=4;break;case 0xef:n=1;k=5;break;
 case 0x74:n=1;k=6;break;case 0x75:n=2;k=6;break;case 0x76:n=4;k=6;break;
 case 0x64:n=1;k=7;break;case 0x65:n=2;k=7;break;case 0x66:n=4;k=7;break;
 case 0xd5:n=2;k=8;break;default:return 0; }
 for(i=0;i<len;i+=n) { x=jag_get(a+i,n);y=jag_get(b+i,n);switch(k){case 0:v=x+y;break;case 1:v=x-y;break;case 2:v=x&y;break;case 3:v=~x&y;break;case 4:v=x|y;break;case 5:v=x^y;break;case 6:v=x==y?~(u64)0:0;break;case 7:v=(x^((u64)1<<(n*8-1)))>(y^((u64)1<<(n*8-1)))?~(u64)0:0;break;default:v=x*y;break;} jag_put(d+i,n,v); }
 return 1;
}
#endif
