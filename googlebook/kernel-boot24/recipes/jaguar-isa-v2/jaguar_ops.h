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

/* map 2, 66-prefixed integer operations. */
static inline int jag_map2(u8 *d,const u8 *a,const u8 *b,int len,int op) {
 int n=0,k=0,i; u64 x,y,v,sign;
 switch(op) {
 case 0x29:n=8;k=0;break; case 0x37:n=8;k=1;break;
 case 0x38:n=1;k=2;break; case 0x39:n=4;k=2;break;
 case 0x3a:n=2;k=3;break; case 0x3b:n=4;k=3;break;
 case 0x3c:n=1;k=4;break; case 0x3d:n=4;k=4;break;
 case 0x3e:n=2;k=5;break; case 0x3f:n=4;k=5;break;
 case 0x40:n=4;k=6;break;
 case 0x08:n=1;k=7;break; case 0x09:n=2;k=7;break; case 0x0a:n=4;k=7;break;
 case 0x00:for(i=0;i<len;i++)d[i]=(b[i]&128)?0:a[(i&~15)+(b[i]&15)];return 1;
 default:return 0;
 }
 sign=(u64)1<<(n*8-1);
 for(i=0;i<len;i+=n){x=jag_get(a+i,n);y=jag_get(b+i,n);
 switch(k){case 0:v=x==y?~(u64)0:0;break;case 1:v=(x^sign)>(y^sign)?~(u64)0:0;break;
 case 2:v=(x^sign)<(y^sign)?x:y;break;case 3:v=x<y?x:y;break;
 case 4:v=(x^sign)>(y^sign)?x:y;break;case 5:v=x>y?x:y;break;
 case 6:v=x*y;break;default:v=!y?0:(y&sign)?0-x:x;break;}
 jag_put(d+i,n,v);}
 return 1;
}
static inline void jag_widen(u8 *d,const u8 *b,int len,int in,int out,int signed_in) {
 int i;u64 x;for(i=0;i<len/out;i++){x=jag_get(b+i*in,in);if(signed_in&&(x&((u64)1<<(in*8-1))))x|=~jag_mask(in*8);jag_put(d+i*out,out,x);}
}
static inline void jag_permute32(u8 *d,const u8 *a,const u8 *b) {
 int i;for(i=0;i<8;i++)jag_put(d+4*i,4,jag_get(b+4*(jag_get(a+4*i,4)&7),4));
}
static inline int jag_mask_lane(const u8 *mask,int n,int lane){return !!(mask[lane*n+n-1]&128);}
#endif
