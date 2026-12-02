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

/* All arithmetic uses bounded integer intermediates. No host floating point. */
static inline s64 jag_signed(u64 x,int n) {
 u64 sign=(u64)1<<(8*n-1); return (s64)((x^sign)-sign);
}
static inline u64 jag_sat(s64 x,int n,int sg) {
 s64 lo=sg?-(1LL<<(8*n-1)):0,hi=sg?(1LL<<(8*n-1))-1:(s64)jag_mask(8*n);
 return (u64)(x<lo?lo:x>hi?hi:x);
}
static inline int jag_binary3(u8 *d,const u8 *a,const u8 *b,int len,int op) {
 int i,j,n=0,sg=0,sub=0,hi=0; u64 x,y,z; s64 t;
 switch(op){
 case 0xf6: /* PSADBW */
  for(i=0;i<len;i+=8){z=0;for(j=0;j<8;j++)z+=a[i+j]>b[i+j]?a[i+j]-b[i+j]:b[i+j]-a[i+j];jag_put(d+i,8,z);}return 1;
 case 0xec:n=1;sg=1;break;case 0xed:n=2;sg=1;break;
 case 0xdc:n=1;break;case 0xdd:n=2;break;
 case 0xe8:n=1;sg=1;sub=1;break;case 0xe9:n=2;sg=1;sub=1;break;
 case 0xd8:n=1;sub=1;break;case 0xd9:n=2;sub=1;break;
 case 0xe0:case 0xe3:n=op==0xe0?1:2;for(i=0;i<len;i+=n)jag_put(d+i,n,(jag_get(a+i,n)+jag_get(b+i,n)+1)>>1);return 1;
 case 0xda:case 0xde:case 0xea:case 0xee:
  n=(op==0xda||op==0xde)?1:2;sg=n==2;hi=op==0xde||op==0xee;
  for(i=0;i<len;i+=n){x=jag_get(a+i,n);y=jag_get(b+i,n);z=sg?(u64)1<<(n*8-1):0;jag_put(d+i,n,((x^z)>(y^z))==hi?x:y);}return 1;
 case 0xe4:case 0xe5:for(i=0;i<len;i+=2){x=jag_get(a+i,2);y=jag_get(b+i,2);z=op==0xe5?(u64)(jag_signed(x,2)*jag_signed(y,2)):x*y;jag_put(d+i,2,z>>16);}return 1;
 case 0xf4:for(i=0;i<len;i+=8)jag_put(d+i,8,jag_get(a+i,4)*jag_get(b+i,4));return 1;
 case 0xf5:for(i=0;i<len;i+=4){t=jag_signed(jag_get(a+i,2),2)*jag_signed(jag_get(b+i,2),2)+jag_signed(jag_get(a+i+2,2),2)*jag_signed(jag_get(b+i+2,2),2);jag_put(d+i,4,t);}return 1;
 case 0x60:case 0x61:case 0x62:case 0x6c:case 0x68:case 0x69:case 0x6a:case 0x6d:
  n=op==0x6c||op==0x6d?8:1<<(op&3);hi=op==0x6d||(op>=0x68&&op<=0x6a);
  for(i=0;i<len;i+=16)for(j=0;j<8/n;j++){int k=i+hi*8+j*n;jag_put(d+i+2*j*n,n,jag_get(a+k,n));jag_put(d+i+(2*j+1)*n,n,jag_get(b+k,n));}return 1;
 case 0x63:case 0x67:case 0x6b: /* packs, independent 128-bit lanes */
  n=op==0x6b?4:2;sg=op!=0x67;
  for(i=0;i<len;i+=16)for(j=0;j<16/n;j++){jag_put(d+i+j*n/2,n/2,jag_sat(jag_signed(jag_get(a+i+j*n,n),n),n/2,sg));jag_put(d+i+8+j*n/2,n/2,jag_sat(jag_signed(jag_get(b+i+j*n,n),n),n/2,sg));}return 1;
 default:return 0;
 }
 for(i=0;i<len;i+=n){x=jag_get(a+i,n);y=jag_get(b+i,n);t=sg?jag_signed(x,n):(s64)x;t+= (sub?-1:1)*(sg?jag_signed(y,n):(s64)y);jag_put(d+i,n,jag_sat(t,n,sg));}return 1;
}
static inline int jag_map23(u8 *d,const u8 *a,const u8 *b,int len,int op){
 int i,j,k,n,sub; s64 x,y,z;
 switch(op){
 case 0x1c:case 0x1d:case 0x1e:n=1<<(op-0x1c);for(i=0;i<len;i+=n){x=jag_signed(jag_get(b+i,n),n);jag_put(d+i,n,x<0?-x:x);}return 1;
 case 0x28:for(i=0;i<len;i+=8)jag_put(d+i,8,jag_signed(jag_get(a+i,4),4)*jag_signed(jag_get(b+i,4),4));return 1;
 case 0x2b:for(i=0;i<len;i+=16)for(j=0;j<4;j++){jag_put(d+i+2*j,2,jag_sat(jag_signed(jag_get(a+i+4*j,4),4),2,0));jag_put(d+i+8+2*j,2,jag_sat(jag_signed(jag_get(b+i+4*j,4),4),2,0));}return 1;
 case 0x04:for(i=0;i<len;i+=2){z=(s64)a[i]*jag_signed(b[i],1)+(s64)a[i+1]*jag_signed(b[i+1],1);jag_put(d+i,2,jag_sat(z,2,1));}return 1;
 case 0x0b:for(i=0;i<len;i+=2){x=jag_signed(jag_get(a+i,2),2);y=jag_signed(jag_get(b+i,2),2);jag_put(d+i,2,((x*y+16384)>>15));}return 1;
 case 0x01:case 0x02:case 0x03:case 0x05:case 0x06:case 0x07:
  n=op==2||op==6?4:2;sub=op>=5;
  for(i=0;i<len;i+=16)for(k=0;k<2;k++){const u8 *p=k?b:a;for(j=0;j<8/n;j++){x=jag_signed(jag_get(p+i+2*j*n,n),n);y=jag_signed(jag_get(p+i+(2*j+1)*n,n),n);z=sub?x-y:x+y;if(op==3||op==7)z=jag_sat(z,2,1);jag_put(d+i+8*k+j*n,n,z);}}return 1;
 default:return 0;
 }
}
/* Shift group: /2 logical right, /4 arithmetic right, /6 logical left;
 * /3 and /7 on opcode 73 shift each 128-bit lane by bytes. */
static inline int jag_shift_group(u8 *d,const u8 *b,int len,int op,int group,u64 c){
 int i,n=op==0x71?2:op==0x72?4:8;
 if(op==0x73&&(group==3||group==7)){for(i=0;i<len;i++){int j=i&15;d[i]=c>=16?0:group==3?(j+c<16?b[i+c]:0):((u64)j>=c?b[i-c]:0);}return 1;}
 if(group!=2&&group!=6&&(group!=4||op==0x73))return 0;
 for(i=0;i<len;i+=n)jag_put(d+i,n,jag_shift(jag_get(b+i,n),c,n*8,group==6?0:group==2?1:2));return 1;
}
static inline void jag_imm3(u8 *d,const u8 *a,const u8 *b,int len,int kind,int imm){
 int i,j,k;switch(kind){
 case 0: /* VPERMQ/VPERMPD */ for(i=0;i<4;i++)jag_put(d+8*i,8,jag_get(b+8*((imm>>(2*i))&3),8));break;
 case 1: /* VPBLENDD */ for(i=0;i<len/4;i++)jag_put(d+4*i,4,jag_get((imm&(1<<i)?b:a)+4*i,4));break;
 case 2: /* VPBLENDW */ for(i=0;i<len/2;i++)jag_put(d+2*i,2,jag_get((imm&(1<<(i&7))?b:a)+2*i,2));break;
 case 3: /* VPALIGNR */ for(i=0;i<len;i+=16)for(j=0;j<16;j++){k=j+imm;d[i+j]=k<16?b[i+k]:k<32?a[i+k-16]:0;}break;
 case 4: /* VPSHUFD */ for(i=0;i<len;i+=16)for(j=0;j<4;j++)jag_put(d+i+4*j,4,jag_get(b+i+4*((imm>>(2*j))&3),4));break;
 case 5:case 6: /* VPSHUFHW/LW */ for(i=0;i<len;i+=16){for(j=0;j<16;j++)d[i+j]=b[i+j];k=i+(kind==5?8:0);for(j=0;j<4;j++)jag_put(d+k+2*j,2,jag_get(b+k+2*((imm>>(2*j))&3),2));}break;
 }
}
#endif
