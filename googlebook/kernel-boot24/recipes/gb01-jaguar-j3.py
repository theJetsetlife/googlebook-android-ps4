#!/usr/bin/env python3
"""GB01-J3: exact-image, register-only BMI lowering + baseline libc primitives.
Requires GNU binutils, GCC, Python and the original J2 utility. No disk writes.
"""
import argparse, collections, gzip, hashlib, json, pathlib, re, runpy, shutil, struct, subprocess, tempfile
H='2e541e6e15e419023166ee4cd58415d406e01e7b5a4d0870195d35bd8888dad7'
PH=struct.Struct('<IIQQQQQQ')
NAMES=('bzImage','initramfs.cpio.gz','bootargs.txt','vram.txt','GB01.json')
# Derived from the uploaded ELF's .gnu_debugdata, not guessed offsets.
FUN={0x312800:'memchr',0x312b40:'strnlen',0x312e90:'wmemchr',0x3131e0:'memmove',0x313940:'memset',0x313ab0:'strchrnul',0x313c30:'strchr',0x314140:'strrchr',0x314400:'strlen',0x3145a0:'wcslen',0x2efff0:'memcmp',0x2f1630:'strcmp',0x2f2890:'strncmp',0x2ef010:'strncpy',0x47e6d0:'strcpy',0x2e3dd0:'strspn',0x2e41b0:'strcspn'}
C=r'''
typedef unsigned long size_t; typedef unsigned int wchar_t;
#define F __attribute__((noinline,used))
F void *j_memset(void *d,int c,size_t n){unsigned char *p=d;while(n--)*p++=(unsigned char)c;return d;}
F void *j_memmove(void *d,const void *s,size_t n){unsigned char *p=d;const unsigned char *q=s;if((size_t)p>(size_t)q && (size_t)p-(size_t)q<n){while(n){--n;p[n]=q[n];}}else{for(size_t i=0;i<n;i++)p[i]=q[i];}return d;}
F void *j_memchr(const void *s,int c,size_t n){const unsigned char *p=s;while(n--){if(*p==(unsigned char)c)return (void*)p;p++;}return 0;}
F void *j_wmemchr(const wchar_t *p,wchar_t c,size_t n){while(n--){if(*p==c)return (void*)p;p++;}return 0;}
F size_t j_strlen(const char *p){size_t n=0;while(p[n])n++;return n;}
F size_t j_wcslen(const wchar_t *p){size_t n=0;while(p[n])n++;return n;}
F size_t j_strnlen(const char *p,size_t m){size_t n=0;while(n<m && p[n])n++;return n;}
F char *j_strchrnul(const char *p,int c){while(*p && (unsigned char)*p!=(unsigned char)c)p++;return (char*)p;}
F char *j_strchr(const char *p,int c){while(1){if((unsigned char)*p==(unsigned char)c)return (char*)p;if(!*p)return 0;p++;}}
F char *j_strrchr(const char *p,int c){const char *r=0;do{if((unsigned char)*p==(unsigned char)c)r=p;}while(*p++);return (char*)r;}
F int j_memcmp(const void *a,const void *b,size_t n){const unsigned char *p=a,*q=b;while(n--){int d=*p++-*q++;if(d)return d;}return 0;}
F int j_strcmp(const char *a,const char *b){const unsigned char *p=(void*)a,*q=(void*)b;while(*p && *p==*q){p++;q++;}return *p-*q;}
F int j_strncmp(const char *a,const char *b,size_t n){const unsigned char *p=(void*)a,*q=(void*)b;while(n--){int d=*p-*q;if(d || !*p)return d;p++;q++;}return 0;}
F char *j_strncpy(char *d,const char *s,size_t n){size_t i=0;for(;i<n && s[i];i++)d[i]=s[i];for(;i<n;i++)d[i]=0;return d;}
F char *j_strcpy(char *d,const char *s){char *p=d;while((*p++=*s++));return d;}
F size_t j_strspn(const char *s,const char *a){size_t n=0;for(;s[n];n++){const char *p=a;while(*p && *p!=s[n])p++;if(!*p)break;}return n;}
F size_t j_strcspn(const char *s,const char *a){size_t n=0;for(;s[n];n++){const char *p=a;while(*p && *p!=s[n])p++;if(*p)break;}return n;}
'''
R64='rax rcx rdx rbx rsp rbp rsi rdi r8 r9 r10 r11 r12 r13 r14 r15'.split()
R32='eax ecx edx ebx esp ebp esi edi r8d r9d r10d r11d r12d r13d r14d r15d'.split()
ROOT=dict(zip(R32,R64))|{r:r for r in R64}
OPS=set('shlx shrx sarx rorx mulx bzhi andn blsr blsi'.split())
def check(ok,msg):
    if not ok: raise ValueError(msg)
def sha(b):return hashlib.sha256(b).hexdigest()
def align(n,a):return (n+a-1)&-a
def run(*args):return subprocess.check_output(args,text=True)
def width(r,w):return R32[R64.index(r)] if w==32 else r
def lower(op,args,label):
    # Only register operands (and RORX immediate). No RSP or hidden memory accesses.
    regs=args[:-1] if op=='rorx' else args
    if any(r not in ROOT or ROOT[r]=='rsp' for r in regs):return None
    w=32 if args[0] in R32 else 64
    if any((r in R32)!=(w==32) for r in regs):return None
    used={ROOT[r] for r in regs}; pool=[r for r in R64 if r not in used|{'rsp','rcx','rax','rdx'}]
    if len(pool)<2:return None
    a,b=pool[:2]; A,B=width(a,w),width(b,w); dest=args[0]
    preserve=op in {'shlx','shrx','sarx','rorx','mulx'}
    s=['lea rsp,[rsp-128]']+(['pushfq'] if preserve else [])+[f'push {a}',f'push {b}']
    if op in {'shlx','shrx','sarx'}:
        s+=['push rcx',f'mov {A},{args[1]}',f'mov ecx,{width(ROOT[args[2]],32)}',f'{op[:-1]} {A},cl','pop rcx',f'mov {dest},{A}']
    elif op=='rorx':
        try: n=int(args[2],0)
        except ValueError:return None
        s += [f'mov {A},{args[1]}',f'ror {A},{n}',f'mov {dest},{A}']
    elif op=='mulx':
        # Intel destination 1=high, destination 2=low; alias retains high.
        s+=['push rax','push rdx',f'mov {A},{args[2]}',f'mov {width("rax",w)},{width("rdx",w)}',f'mul {A}',f'mov {A},{width("rdx",w)}',f'mov {B},{width("rax",w)}','pop rdx','pop rax',f'mov {args[1]},{B}',f'mov {dest},{A}']
    elif op=='andn':
        s += [f'mov {A},{args[1]}',f'not {A}',f'and {A},{args[2]}',f'mov {dest},{A}']
    elif op in {'blsi','blsr'}:
        s += [f'mov {A},{args[1]}',f'mov {B},{A}']
        if op=='blsi':s += [f'neg {A}']
        else:s += [f'sub {A},1']
        s += [f'and {A},{B}',f'test {B},{B}',f'jz {label}_zero',f'test {A},{A}']+(['stc'] if op=='blsi' else ['clc'])+[f'jmp {label}_done',f'{label}_zero:',f'test {A},{A}']+(['clc'] if op=='blsi' else ['stc'])+[f'{label}_done:',f'mov {dest},{A}']
    elif op=='bzhi':
        s += ['push rcx',f'mov {A},{args[1]}',f'mov ecx,{width(ROOT[args[2]],32)}','and ecx,255',f'cmp ecx,{w}',f'jae {label}_large',f'mov {B},1',f'shl {B},cl',f'sub {B},1',f'and {A},{B}','clc',f'jmp {label}_done',f'{label}_large:',f'test {A},{A}','stc',f'{label}_done:','pop rcx',f'mov {dest},{A}']
    else:return None
    s += [f'pop {b}',f'pop {a}']+(['popfq'] if preserve else [])+['lea rsp,[rsp+128]']
    return s

def patch(data,report):
    check(sha(data)==H,'Wrong J2 ELF hash; no changes made')
    po=struct.unpack_from('<Q',data,32)[0]; es,num=struct.unpack_from('<HH',data,54)
    check(es==56 and num==11,'Unexpected ELF layout')
    ph=[list(PH.unpack_from(data,po+i*es)) for i in range(num)]; last=ph[-1]
    check(last[0:2]==[1,5] and last[2]+last[5]<=len(data) and not any(data[last[2]+last[5]:]) and last[5]==last[6],'Unexpected J2 RX segment')
    fo=align(len(data),16); va=last[3]+fo-last[2]
    def off(addr,n):
        hits=[x[2]+addr-x[3] for x in ph if x[0]==1 and x[1]&1 and x[3]<=addr and addr+n<=x[3]+x[5]]
        check(len(hits)==1,'Bad executable range');return hits[0]
    with tempfile.TemporaryDirectory() as td:
        t=pathlib.Path(td);(t/'init').write_bytes(data);(t/'lib.c').write_text(C)
        # Original symbol ranges from embedded debug table, used to exclude whole-function replacements.
        subprocess.run(['objcopy','--dump-section','.gnu_debugdata='+str(t/'sym.xz'),str(t/'init'),str(t/'unused-copy')],check=True)
        import lzma
        (t/'sym').write_bytes(lzma.decompress((t/'sym.xz').read_bytes()))
        symbols={}
        for l in run('nm','-n','-S',str(t/'sym')).splitlines():
            m=re.match(r'([0-9a-f]+) ([0-9a-f]+) [tT] (.+)',l)
            if m:symbols[int(m[1],16)]=(int(m[2],16),m[3])
        check(all(v in symbols and symbols[v][0]>=5 for v in FUN),'Missing libc symbols')
        ranges=[(v,v+symbols[v][0]) for v in FUN]
        asm=['.intel_syntax noprefix','.text']; sites=[]; counts=collections.Counter(); skipped=collections.Counter()
        for l in run('objdump','-d','-w','-M','intel',str(t/'init')).splitlines():
            m=re.match(r'\s*([0-9a-f]+):\s+((?:[0-9a-f]{2} )+)\s*([a-z0-9]+)\s*(.*)',l)
            if not m or m[3] not in OPS:continue
            addr=int(m[1],16); op=m[3]; old=bytes.fromhex(m[2]); args=[x.strip() for x in m[4].split('#')[0].split(',')]
            if any(lo<=addr<hi for lo,hi in ranges):skipped['inside replaced function']+=1;continue
            if len(old)<5 or len(args)!=(2 if op in {'blsr','blsi'} else 3):skipped[op+' operand form']+=1;continue
            label=f'j_{addr:x}'; body=lower(op,args,label)
            if body is None:skipped[op+' operand form']+=1;continue
            check(data[off(addr,len(old)):off(addr,len(old))+len(old)]==old,'Disassembly byte mismatch')
            asm += [f'.global {label}',label+':']+body+[f'jmp {addr+len(old):#x}'];sites.append((addr,len(old),label));counts[op]+=1
        (t/'stubs.s').write_text('\n'.join(asm)+'\n.section .note.GNU-stack,"",@progbits\n')
        subprocess.run(['as','--64','-o',str(t/'stubs.o'),str(t/'stubs.s')],check=True)
        subprocess.run(['gcc','-c','-Os','-march=x86-64','-mtune=generic','-fno-builtin','-fno-stack-protector','-fno-pic','-fno-pie','-fno-asynchronous-unwind-tables','-fno-unwind-tables','-fno-tree-vectorize','-o',str(t/'lib.o'),str(t/'lib.c')],check=True)
        subprocess.run(['ld','-Ttext',hex(va),'-e',hex(va),'-o',str(t/'code'),str(t/'stubs.o'),str(t/'lib.o')],check=True)
        subprocess.run(['objcopy','-O','binary','--only-section=.text',str(t/'code'),str(t/'code.bin')],check=True)
        code=(t/'code.bin').read_bytes(); sym={}
        for l in run('nm','-n',str(t/'code')).splitlines():
            m=re.match(r'([0-9a-f]+) [tT] (\w+)$',l)
            if m:sym[m[2]]=int(m[1],16)
        for addr,name in FUN.items():sites.append((addr,5,'j_'+name))
        b=bytearray(data)
        for addr,n,label in sites:
            dest=sym[label];check(va<=dest<va+len(code),'Bad target')
            p=off(addr,n);b[p:p+n]=b'\xe9'+struct.pack('<i',dest-addr-5)+b'\x90'*(n-5)
        b.extend(bytes(fo-len(b)));b.extend(code);last[5]=last[6]=len(b)-last[2];PH.pack_into(b,po+(num-1)*es,*last)
        report.update({'scalar_lowered':dict(counts),'skipped':dict(skipped),'libc_functions':{hex(k):v for k,v in FUN.items()},'rx_added_bytes':len(code),'scope':'Register-only BMI; function-entry libc replacements. Other vector and memory-form instructions remain.'})
        return bytes(b)

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--boot',required=True,type=pathlib.Path);p.add_argument('--out',required=True,type=pathlib.Path);p.add_argument('--j2-tool',type=pathlib.Path,default=pathlib.Path(__file__).with_name('gb01-jaguar-j2.py'));a=p.parse_args()
    try:
        check(not a.out.exists() and not a.out.is_symlink(),'Use new output directory');j2=runpy.run_path(str(a.j2_tool));src=a.boot
        expected={n.strip():h for h,n in (l.split(maxsplit=1) for l in (src/'SHA256SUMS').read_text().splitlines())}
        for n in NAMES:check(expected.get(n)==sha((src/n).read_bytes()),'Checksum mismatch: '+n)
        check(sha((src/'bzImage').read_bytes())==j2['KERNEL_HASH'],'Wrong kernel')
        raw=gzip.decompress((src/'initramfs.cpio.gz').read_bytes());r=[x for x in j2['records'](raw) if x[0]=='init'];check(len(r)==1,'Expected one init')
        _,f,h,d=r[0];old=raw[d:d+f[6]];report={};new=patch(old,report)
        hdr=bytearray(raw[h:d]);hdr[54:62]=f'{len(new):08x}'.encode()
        if hdr[:6]==b'070702':hdr[102:110]=f'{sum(new)&0xffffffff:08x}'.encode()
        packed=raw[:h]+hdr+new+bytes(-len(new)%4)+raw[align(d+len(old),4):]
        r=[x for x in j2['records'](packed) if x[0]=='init'];check(len(r)==1 and r[0][1][6]==len(new),'CPIO validation failure')
        md=json.loads((src/'GB01.json').read_text());report.update({'before_sha256':sha(old),'after_sha256':sha(new)});md['jaguar_j3']=report
        a.out.mkdir()
        for n in ('bzImage','vram.txt','bootargs.txt'):shutil.copyfile(src/n,a.out/n)
        (a.out/'initramfs.cpio.gz').write_bytes(gzip.compress(packed,mtime=0));(a.out/'GB01.json').write_text(json.dumps(md,indent=2)+'\n');(a.out/'J3-report.json').write_text(json.dumps(report,indent=2)+'\n');(a.out/'SHA256SUMS').write_text(''.join(f'{sha((a.out/n).read_bytes())}  {n}\n' for n in NAMES));print(json.dumps(report,indent=2));print('Boot set:',a.out)
    except (ValueError,OSError,subprocess.CalledProcessError,struct.error) as e:p.error(str(e))
if __name__=='__main__':main()
