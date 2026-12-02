/* SPDX-License-Identifier: GPL-2.0 */
/* Integer-only finite FMA3 subset. No kernel floating-point instructions.
 * Unsupported NaN/Inf, denormal inputs (unless DAZ), subnormal/overflow
 * outputs and unmasked exceptions are NOT approximated. */
typedef unsigned __int128 jag_u128;
static int jag_top128(jag_u128 x)
{
 u64 hi=(u64)(x>>64),lo=(u64)x;
 return hi?127-__builtin_clzll(hi):lo?63-__builtin_clzll(lo):-1;
}
static jag_u128 jag_jam128(jag_u128 x,int n)
{
 if(n<=0)return x;
 if(n>=128)return !!x;
 return (x>>n)|!!(x&(((jag_u128)1<<n)-1));
}
struct jag_fp {u64 sig;int e;bool sign;};
static bool jag_fp_unpack(u64 x,int f,int eb,int bias,u32 mx,struct jag_fp *o)
{
 u64 mask=((u64)1<<f)-1,ex=(x>>f)&(((u64)1<<eb)-1);
 o->sign=(x>>(f+eb))&1;o->sig=x&mask;
 if(ex==(((u64)1<<eb)-1))return false;
 if(!ex){if(o->sig&&!(mx&0x40))return false;o->sig=0;o->e=1-bias-f;return true;}
 o->sig|=(u64)1<<f;o->e=(int)ex-bias-f;return true;
}
/* Normalize both exact operands to bit120; align with sticky. Cancellation
 * can only be deep when exponents are close, where alignment is exact. */
static bool jag_fma_bits(u64 x,u64 y,u64 z,bool wide,bool negp,bool negz,u32 mx,u64 *out,u32 *flags)
{
 int f=wide?52:23,eb=wide?11:8,bias=wide?1023:127,rc=(mx>>13)&3;
 int pe,ce,ep,cp,ex,top,shift;bool ps,cs,sign,inc=false;
 struct jag_fp a,b,c;jag_u128 p,q,t,rem,half;u64 sig,signbit=(u64)1<<(f+eb);
 if(!jag_fp_unpack(x,f,eb,bias,mx,&a)||!jag_fp_unpack(y,f,eb,bias,mx,&b)||!jag_fp_unpack(z,f,eb,bias,mx,&c))return false;
 ps=a.sign^b.sign^negp;cs=c.sign^negz;p=(jag_u128)a.sig*b.sig;q=c.sig;
 if(!p&&!q){*out=(ps==cs?ps:rc==1)?signbit:0;return true;}
 pe=jag_top128(p);ce=jag_top128(q);ep=a.e+b.e+pe;cp=c.e+ce;
 if(p)p<<=120-pe;if(q)q<<=120-ce;
 if(!p){ex=cp;sign=cs;t=q;}else if(!q){ex=ep;sign=ps;t=p;}
 else {ex=ep>cp?ep:cp;p=jag_jam128(p,ex-ep);q=jag_jam128(q,ex-cp);
  if(ps==cs){t=p+q;sign=ps;}else if(p>=q){t=p-q;sign=ps;}else{t=q-p;sign=cs;}}
 if(!t){*out=rc==1?signbit:0;return true;}
 top=jag_top128(t);ex+=top-120;shift=top-f;
 if(ex<1-bias||ex>bias)return false;
 if(shift>0){rem=t&(((jag_u128)1<<shift)-1);half=(jag_u128)1<<(shift-1);sig=(u64)(t>>shift);
  if(rem){if(!(mx&0x1000))return false;*flags|=0x20;inc=rc==0?(rem>half||(rem==half&&(sig&1))):rc==1?sign:rc==2?!sign:false;}}
 else sig=(u64)(t<<(-shift));
 if(inc&&++sig==((u64)1<<(f+1))){sig>>=1;if(++ex>bias)return false;}
 *out=(sign?signbit:0)|((u64)(ex+bias)<<f)|(sig&(((u64)1<<f)-1));return true;
}
