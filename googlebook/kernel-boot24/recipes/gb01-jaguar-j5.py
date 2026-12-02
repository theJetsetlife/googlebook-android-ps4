#!/usr/bin/env python3
"""GB01-J5: exact-source scalar Scudo path + conservative batch ISA lowering.
Requires Python, GNU binutils and J2/J3 tools. No disk access beyond named files.
"""
import argparse, collections, gzip, hashlib, json, pathlib as pl, re, runpy, shutil, struct, subprocess, tempfile
P=pl.Path
PH=struct.Struct('<IIQQQQQQ')
NAMES=('bzImage','initramfs.cpio.gz','bootargs.txt','vram.txt','GB01.json')
J2_SHA='2e541e6e15e419023166ee4cd58415d406e01e7b5a4d0870195d35bd8888dad7'
# Existing scalar allocator loop: count >0 established by preceding branch.
SCUDO=0x2d4d04; SCUDO_END=0x2d4ef9
SCUDO_OLD=bytes.fromhex('4183fc03770731d2e9bd010000')
LANE=set('vpaddb vpaddw vpaddd vpaddq vpsubb vpsubw vpsubd vpsubq vpand vpandn vpor vpxor vpmuludq vpmuldq vpmulld vpmullw vpmulhuw vpminub vpminud vpmaxud vpmaxsd vpcmpeqb vpcmpeqw vpcmpeqd vpcmpeqq vpcmpgtd vpcmpgtq vpackssdw vpacksswb vpackusdw vpackuswb vpunpcklbw vpunpckhbw vpunpckldq vpunpckhdq vpunpcklqdq vpshufb vpsadbw vpsubusw'.split())
SHIFT=set('vpslld vpsllq vpsllw vpsrld vpsrlq vpsrlw vpsrad vpshufd vpblendw'.split())
BROADCAST={'vpbroadcastb':1,'vpbroadcastw':2,'vpbroadcastd':4,'vpbroadcastq':8,'vbroadcasti128':16}
PERM={'vpermd','vpermps','vpermq','vpermpd'}
VECTOR=LANE|SHIFT|set(BROADCAST)|PERM|{'vpblendd','vperm2i128','vpmovmskb','vpsllvq','vpsllvd','vpsrlvd','vpsrlvq','vgf2p8affineqb'}
EXTEND=re.compile(r'vpmov[sz]x([bwd])([wdq])$')
LINE=re.compile(r'^\s*([0-9a-f]+):\s+((?:[0-9a-f]{2} )+)\s*([a-z][a-z0-9]*)\s*(.*)$')
REG=re.compile(r'^(xmm|ymm)([0-9]|1[0-5])$')
R64='rax rcx rdx rbx rsp rbp rsi rdi r8 r9 r10 r11 r12 r13 r14 r15'.split()
R32='eax ecx edx ebx esp ebp esi edi r8d r9d r10d r11d r12d r13d r14d r15d'.split()
ROOT=dict(zip(R32,R64))|{r:r for r in R64}
WIDTH={'BYTE':1,'WORD':2,'DWORD':4,'QWORD':8,'XMMWORD':16,'YMMWORD':32}

def check(v,msg):
    if not v:raise ValueError(msg)
def sha(b):return hashlib.sha256(b).hexdigest()
def run(*args):return subprocess.check_output(args,text=True)
def addrstr(s,delta,target):
    # Only plain flat addressing; FS/GS/VSIB excluded. ET_EXEC absolute targets fit disp32.
    if not re.fullmatch(r'(?:BYTE|WORD|DWORD|QWORD|XMMWORD|YMMWORD) PTR \[[a-z0-9*+\-x]+\]',s):raise ValueError('unsupported memory operand')
    if 'rip' in s:
        check(target is not None and target<0x80000000,'RIP target out of range')
        return s[:s.index('[')]+f'[{target:#x}]'
    if re.search(r'\b(?:xmm|ymm|zmm)\d+',s):raise ValueError('VSIB operand')
    if re.search(r'\brsp\b',s):s=s[:-1]+f'+{delta}]'
    if re.search(r'\besp\b',s):raise ValueError('32-bit stack address')
    return s

def insns(text):
    out=[]
    for line in text.splitlines():
        m=LINE.match(line)
        if not m:continue
        a=int(m[1],16); raw=bytes.fromhex(m[2]); op=m[3]; arg,_,comment=m[4].partition('#'); args=[x.strip() for x in arg.split(',')] if arg.strip() else []
        c=re.search(r'0x([0-9a-f]+)',comment)
        out.append((a,raw,op,args,int(c[1],16) if c else None))
    return out

def vector(ins,label):
    a,raw,op,args,target=ins
    if not args:return None
    dest=args[0]; dm=REG.fullmatch(dest); ismask=op=='vpmovmskb'
    if not dm and not ismask:return None
    if ismask and (len(args)!=2 or args[0] not in R32 or args[0]=='esp' or not args[1].startswith('ymm')):return None
    if op not in VECTOR and not EXTEND.fullmatch(op):return None
    wide=ismask or (dm and dm[1]=='ymm'); n=32 if wide else 16
    if not wide and op not in BROADCAST and op not in {'vpblendd','vgf2p8affineqb'}:return None
    used={int(x) for arg in args for x in re.findall(r'[xy]mm(\d+)',arg)}
    regs=[i for i in range(15,-1,-1) if i not in used][:3]
    if len(regs)<3:return None
    x,y,z=[f'xmm{i}' for i in regs]; X,Y,Z=[f'ymm{i}' for i in regs]
    gu={ROOT.get(t,t) for arg in args for t in re.findall(r'\b[a-z][a-z0-9]*\b',arg)}
    gp=[r for r in ['r11','r10','r9','r8','rax','rcx','rdx','rsi','rdi'] if r not in gu][:3]
    if len(gp)<3:return None
    g,h,k=gp; gd,hd,kd=[R32[R64.index(i)] for i in gp]
    # Fixed frame: no caller red-zone writes, no flags or scratch changes on return.
    delta=648
    pro=['lea rsp,[rsp-128]','pushfq','lea rsp,[rsp-512]',f'vmovdqu [rsp+0],{X}',f'vmovdqu [rsp+32],{Y}',f'vmovdqu [rsp+64],{Z}',f'mov [rsp+96],{g}',f'mov [rsp+104],{h}',f'mov [rsp+112],{k}']
    epi=[f'mov {g},[rsp+96]',f'mov {h},[rsp+104]',f'mov {k},[rsp+112]',f'vmovdqu {X},[rsp+0]',f'vmovdqu {Y},[rsp+32]',f'vmovdqu {Z},[rsp+64]','lea rsp,[rsp+512]','popfq','lea rsp,[rsp+128]']
    s=[]
    def mem(v):return addrstr(v,delta,target)
    def stage(v,slot,size):
        # Stage original sources before any destination update. Exact memory width.
        m=REG.fullmatch(v)
        if m:
            check(size<= (32 if m[1]=='ymm' else 16),'source width')
            if size==32:s.append(f'vmovdqu [rsp+{slot}],{v}')
            elif size==16:s.append(f'vmovdqu [rsp+{slot}],xmm{m[2]}')
            elif size<=8:s.append(f'vmovq QWORD PTR [rsp+{slot}],xmm{m[2]}')
            else:raise ValueError('source width')
        else:
            q=mem(v); w=WIDTH[q.split()[0]];check(w==size,'memory size mismatch')
            if size==32:s.extend([f'vmovdqu {X},{q}',f'vmovdqu [rsp+{slot}],{X}'])
            elif size==16:s.extend([f'vmovdqu {x},{q}',f'vmovdqu [rsp+{slot}],{x}'])
            elif size==8:s.extend([f'mov {g},{q}',f'mov [rsp+{slot}],{g}'])
            elif size==4:s.extend([f'mov {gd},{q}',f'mov DWORD PTR [rsp+{slot}],{gd}'])
            elif size in (1,2):s.extend([f'movzx {gd},{q}',f'mov DWORD PTR [rsp+{slot}],{gd}'])
            else:raise ValueError('bad size')
    def result(slot=192):s.append(f'vmovdqu {dest},[rsp+{slot}]')
    try:
        if op in LANE and wide and len(args)==3:
            stage(args[1],128,32);stage(args[2],160,32)
            for off in (0,16):s += [f'vmovdqu {x},[rsp+{128+off}]',f'{op} {x},{x},XMMWORD PTR [rsp+{160+off}]',f'vmovdqu [rsp+{192+off}],{x}']
            result()
        elif op in SHIFT and wide and len(args) in (3,4):
            # Lane-local immediate shifts/shuffle/blend. No vector-count forms.
            imm=int(args[-1],0);check(0<=imm<=255,'imm')
            stage(args[1],128,32)
            if len(args)==4:stage(args[2],160,32)
            for off in (0,16):
                s.append(f'vmovdqu {x},[rsp+{128+off}]')
                if len(args)==4:s.append(f'{op} {x},{x},XMMWORD PTR [rsp+{160+off}],{imm}')
                else:s.append(f'{op} {x},{x},{imm}')
                s.append(f'vmovdqu [rsp+{192+off}],{x}')
            result()
        elif op in BROADCAST and len(args)==2:
            size=BROADCAST[op];stage(args[1],128,size)
            if size==16:s.append(f'vmovdqu {x},[rsp+128]')
            elif size==8:s.extend([f'vmovq {x},QWORD PTR [rsp+128]',f'vpshufd {x},{x},0x44'])
            elif size==4:s.extend([f'vmovd {x},DWORD PTR [rsp+128]',f'vpshufd {x},{x},0'])
            elif size==2:s.extend([f'movzx {gd},WORD PTR [rsp+128]',f'vmovd {x},{gd}',f'vpshuflw {x},{x},0',f'vpshufd {x},{x},0'])
            else:s.extend([f'movzx {gd},BYTE PTR [rsp+128]',f'vmovd {x},{gd}',f'vpxor {y},{y},{y}',f'vpshufb {x},{x},{y}'])
            if wide:s.append(f'vinsertf128 {dest},{X},{x},1')
            else:s.append(f'vmovdqa {dest},{x}')
        elif op in {'vpblendd','vperm2i128'}:
            check(len(args)==4,'operand count');imm=int(args[-1],0);stage(args[1],128,n);stage(args[2],160,n)
            rr=X if wide else x;s += [f'vmovdqu {rr},[rsp+128]',f'{"vblendps" if op=="vpblendd" else "vperm2f128"} {dest},{rr},'+('YMMWORD' if wide else 'XMMWORD')+f' PTR [rsp+160],{imm}']
        elif op in {'vpermd','vpermps'} and wide and len(args)==3:
            stage(args[1],128,32);stage(args[2],160,32)
            for i in range(8):s += [f'mov {gd},[rsp+{128+4*i}]',f'and {gd},7',f'mov {hd},[rsp+{160}+{g}*4]',f'mov [rsp+{192+4*i}],{hd}']
            result()
        elif op in {'vpermq','vpermpd'} and wide and len(args)==3:
            stage(args[1],128,32);imm=int(args[2],0)
            for i in range(4):s += [f'mov {g},[rsp+{128+8*((imm>>(i*2))&3)}]',f'mov [rsp+{192+8*i}],{g}']
            result()
        elif EXTEND.fullmatch(op) and wide and len(args)==2:
            a1,a2=EXTEND.fullmatch(op).groups();sizes={'b':1,'w':2,'d':4,'q':8};w1,w2=sizes[a1],sizes[a2];size=32//w2*w1
            stage(args[1],128,size)
            if size==16:s.append(f'vmovdqu {y},[rsp+128]')
            elif size==8:s.append(f'vmovq {y},QWORD PTR [rsp+128]')
            elif size==4:s.append(f'vmovd {y},DWORD PTR [rsp+128]')
            else:raise ValueError('extend width')
            s += [f'{op} {x},{y}',f'vpsrldq {y},{y},{size//2}',f'{op} {y},{y}',f'vinsertf128 {dest},{X},{y},1']
        elif ismask:
            stage(args[1],128,32);s += [f'vmovdqu {x},[rsp+128]',f'vmovdqu {y},[rsp+144]',f'vpmovmskb {gd},{x}',f'vpmovmskb {hd},{y}',f'shl {hd},16',f'or {gd},{hd}',f'mov {dest},{gd}']
        elif op in {'vpsllvq','vpsllvd','vpsrlvd','vpsrlvq'} and wide and len(args)==3:
            stage(args[1],128,32);stage(args[2],160,32);w=8 if op.endswith('q') else 4; G=g if w==8 else gd; H=h if w==8 else hd
            # variable shifts zero on out-of-range counts, unlike scalar shifts.
            # RCX is not necessarily scratch, preserve separately in frame.
            s += ['mov [rsp+120],rcx']
            for i in range(32//w):
                s += [f'mov {G},[rsp+{128+i*w}]',f'mov {H},[rsp+{160+i*w}]',f'cmp {H},{w*8}',f'jae {label}_zero{i}',f'mov ecx,{hd}',f'{"shl" if "ll" in op else "shr"} {G},cl',f'jmp {label}_store{i}',f'{label}_zero{i}:',f'xor {G},{G}',f'{label}_store{i}:',f'mov [rsp+{192+i*w}],{G}']
            s += ['mov rcx,[rsp+120]'];result()
            # If scratch is RCX, it aliases the value/count: exclude this form.
            check('rcx' not in (g,h),'shift scratch alias')
        elif op=='vgf2p8affineqb' and len(args)==4:
            # Each byte's output bit i is parity(input & matrix byte 7-i) XOR immediate bit i.
            stage(args[1],128,n);stage(args[2],160,n);imm=int(args[3],0);check(0<=imm<=255,'imm')
            s += ['mov [rsp+120],rcx'];check('rcx' not in (g,h,k),'GFNI scratch alias')
            for i in range(n):
                s += [f'movzx {gd},BYTE PTR [rsp+{128+i}]',f'xor {kd},{kd}']
                for bit in range(8):
                    s += [f'movzx {hd},BYTE PTR [rsp+{160+(i//8)*8+7-bit}]',f'and {hd},{gd}',f'popcnt {hd},{hd}',f'and {hd},1',f'shl {hd},{bit}',f'or {kd},{hd}']
                s += [f'xor {kd},{imm}',f'mov {hd},{kd}',f'mov BYTE PTR [rsp+{192+i}],'+{'r11':'r11b','r10':'r10b','r9':'r9b','r8':'r8b','rax':'al','rcx':'cl','rdx':'dl','rsi':'sil','rdi':'dil'}[h]]
            s += ['mov rcx,[rsp+120]'];result()
        else:return None
    except (ValueError,KeyError,IndexError):return None
    return pro+s+epi

def memory_bmi(ins,label,j3):
    a,raw,op,args,target=ins
    if op not in j3['OPS']:return None
    indexes=[i for i,x in enumerate(args) if '[' in x]
    if len(indexes)!=1:return None
    i=indexes[0]; used={ROOT.get(t,t) for arg in args for t in re.findall(r'\b[a-z][a-z0-9]*\b',arg)}
    tmp=next((r for r in R64 if r not in used|{'rsp','rax','rdx','rcx'}),None)
    if tmp is None:return None
    w=32 if args[0] in R32 else 64; t=R32[R64.index(tmp)] if w==32 else tmp
    try:
        q=addrstr(args[i],136,target);check(WIDTH[q.split()[0]]==w//8,'width mismatch')
        new=args.copy();new[i]=t;body=j3['lower'](op,new,label)
        if body is None:return None
        return ['lea rsp,[rsp-136]',f'mov [rsp],{tmp}',f'mov {t},{q}']+body+[f'mov {tmp},[rsp]','lea rsp,[rsp+136]']
    except (ValueError,KeyError):return None

def direct(ins):
    a,raw,op,args,target=ins
    # VEX bitwise operations have identical AVX1 floating-point bitwise forms.
    # No floating-point arithmetic, flags or register changes are introduced.
    if not args or not args[0].startswith('ymm'):return None
    table={'vpand':(0xdb,0x54),'vpandn':(0xdf,0x55),'vpor':(0xeb,0x56),'vpxor':(0xef,0x57)}
    b=bytearray(raw)
    if op in table:
        if b[0]==0xc5:i=2
        elif b[0]==0xc4 and b[1]&31==1:i=3
        else:return None
        old,new=table[op]
        if len(b)<=i or b[i]!=old or b[i-1]&3!=1:return None
        b[i-1]&=0xfc;b[i]=new;return bytes(b)
    if op in {'vperm2i128','vpblendd','vbroadcasti128'} and b[0]==0xc4 and len(b)>=5:
        old,new,mp={'vperm2i128':(0x46,0x06,3),'vpblendd':(0x02,0x0c,3),'vbroadcasti128':(0x5a,0x1a,2)}[op]
        if b[1]&31==mp and b[3]==old and b[2]&3==1:b[3]=new;return bytes(b)
    return None

def relocatable(ins):
    a,raw,op,args,target=ins
    # Only ordinary position-independent instructions, no prefixes with hidden
    # relative targets, control flow or unsupported candidate instructions.
    if target is not None or any('rip' in x or 'eip' in x for x in args):return False
    if op in {'mov','movzx','movsx','movsxd','lea','add','sub','inc','dec','and','or','xor','test','cmp','shl','shr','sar','imul','nop','vmovdqa','vmovdqu','vmovq','vmovd','vzeroupper','vextractf128','vinsertf128','vxorps','vxorpd','vpxor'}:
        return not(op=='vpxor' and any('ymm' in x for x in args))
    return False

def candidate(i,j3):
    return vector(i,f'j5_{i[0]:x}') or memory_bmi(i,f'j5_{i[0]:x}',j3)

def patch(data,j2,j3,report):
    po=struct.unpack_from('<Q',data,32)[0]; es,num=struct.unpack_from('<HH',data,54);check(es==56 and num==11,'unexpected ELF layout')
    ph=[list(PH.unpack_from(data,po+i*es)) for i in range(num)];last=ph[-1];check(last[:2]==[1,5] and last[5]==last[6] and last[2]+last[5]==len(data),'unexpected final RX segment')
    def off(a,n):return j2['fileoff'](ph,a,n)
    # Verify the known J4 function replacement and the exact Scudo entry bytes.
    check(data[off(0x2e30c0,25):off(0x2e30c0,25)+25]==bytes.fromhex('31c048c1ef037410f3480fb81601d04883c60848ffcf75f0c3'),'J4 affinity fix missing')
    check(data[off(SCUDO,len(SCUDO_OLD)):off(SCUDO,len(SCUDO_OLD))+len(SCUDO_OLD)]==SCUDO_OLD,'Scudo path mismatch')
    b=bytearray(data)
    # Start directly at the original scalar loop setup: xor edx,edx; jmp scalar.
    b[off(SCUDO,6):off(SCUDO,6)+6]=b'\xe9'+struct.pack('<i',0x2d4d0a-SCUDO-5)+b'\x90'
    fo=(len(b)+15)&~15;va=last[3]+fo-last[2]
    with tempfile.TemporaryDirectory() as td:
        t=P(td);(t/'init').write_bytes(data)
        subprocess.run(['objcopy','--dump-section','.gnu_debugdata='+str(t/'sym.xz'),str(t/'init'),str(t/'copy')],check=True)
        import lzma
        (t/'sym').write_bytes(lzma.decompress((t/'sym.xz').read_bytes()))
        symbols=set()
        for line in run('nm','-n','-S',str(t/'sym')).splitlines():
            m=re.match(r'([0-9a-f]+) [0-9a-f]+ [tT] ',line)
            if m:symbols.add(int(m[1],16))
        seq=insns(run('objdump','-d','-w','-M','intel',str(t/'init')))
        targets=set(symbols)
        for a,raw,op,args,target in seq:
            if op.startswith(('j','call','loop')) and args and re.fullmatch(r'0x[0-9a-f]+',args[0]):targets.add(int(args[0],16))
        # Also protect text addresses referenced in RIP-relative LEAs (jump tables etc.).
        for a,raw,op,args,target in seq:
            if target is not None and op=='lea':targets.add(target)
        asm=['.intel_syntax noprefix','.text'];sites=[];counts=collections.Counter();direct_counts=collections.Counter();skipped=collections.Counter();i=0
        # No speculative rewrite of normal instructions. Combine only contiguous supported sites.
        while i<len(seq):
            ins=seq[i];a,raw,op,args,target=ins
            if SCUDO<=a<SCUDO_END:i+=1;continue
            replacement=direct(ins)
            if replacement is not None:
                o=off(a,len(raw));check(data[o:o+len(raw)]==raw,'direct opcode mismatch');b[o:o+len(raw)]=replacement;counts[op]+=1;direct_counts[op]+=1;i+=1;continue
            body=candidate(ins,j3)
            if body is None:
                if op in j3['OPS'] or op in BROADCAST or op in PERM or op in {'vpblendd','vperm2i128','vgf2p8affineqb','vpsllvq','vpsllvd','vpsrlvd','vpsrlvq'} or op.startswith(('vpgather','vpmaskmov')) or ((op in VECTOR or EXTEND.fullmatch(op)) and any('ymm' in x for x in args)):skipped[op]+=1
                i+=1;continue
            group=[(ins,body,True)];n=len(raw)
            while n<5 and i+len(group)<len(seq):
                nxt=seq[i+len(group)]
                if nxt[0]!=a+n or nxt[0] in targets or SCUDO<=nxt[0]<SCUDO_END:break
                nxtbody=candidate(nxt,j3);translated=True
                if nxtbody is None:
                    repl=direct(nxt)
                    if repl is not None:nxtbody=['.byte '+','.join(hex(x) for x in repl)]
                    elif relocatable(nxt):nxtbody=['.byte '+','.join(hex(x) for x in nxt[1])];translated=False
                    else:break
                group.append((nxt,nxtbody,translated));n+=len(nxt[1])
            if n<5:skipped[op+' short site']+=1;i+=1;continue
            label=f'entry_{a:x}';asm += [f'.global {label}',label+':']
            for gi,gb,translated in group:
                check(data[off(gi[0],len(gi[1])):off(gi[0],len(gi[1]))+len(gi[1])]==gi[1],'instruction bytes mismatch');asm += gb
                if translated:counts[gi[2]]+=1
            asm += [f'jmp {a+n:#x}'];sites.append((a,n,label));i+=len(group)
        (t/'stubs.s').write_text('\n'.join(asm)+'\n.section .note.GNU-stack,"",@progbits\n')
        subprocess.run(['as','--64','-o',str(t/'stubs.o'),str(t/'stubs.s')],check=True)
        subprocess.run(['ld','-Ttext',hex(va),'-e',hex(va),'-o',str(t/'code'),str(t/'stubs.o')],check=True)
        subprocess.run(['objcopy','-O','binary','--only-section=.text',str(t/'code'),str(t/'code.bin')],check=True)
        code=(t/'code.bin').read_bytes();sym={}
        for l in run('nm','-n',str(t/'code')).splitlines():
            m=re.match(r'([0-9a-f]+) [tT] (entry_\w+)$',l)
            if m:sym[m[2]]=int(m[1],16)
        for a,n,label in sites:
            check(va<=sym[label]<va+len(code),'bad target');o=off(a,n);b[o:o+n]=b'\xe9'+struct.pack('<i',sym[label]-a-5)+b'\x90'*(n-5)
        b.extend(bytes(fo-len(b)));b.extend(code);last[5]=last[6]=len(b)-last[2];PH.pack_into(b,po+(num-1)*es,*last)
        report.update({'lowered':dict(counts),'in_place':dict(direct_counts),'trampolines':len(sites),'skipped_candidates':dict(skipped),'rx_bytes_added':len(code),'scudo':'existing scalar loop selected','before_sha256':sha(data),'after_sha256':sha(b)})
    return bytes(b)

def cpio_entry(name,mode,data,ino):
    name=name.encode()+b'\0';fields=[ino,mode,0,0,1,0,len(data),0,0,0,0,len(name),0]
    a=b'070701'+b''.join(f'{x:08x}'.encode() for x in fields)+name
    return a+bytes(-len(a)%4)+data+bytes(-len(data)%4)

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--boot',required=True,type=P);p.add_argument('--out',required=True,type=P);p.add_argument('--j2-tool',type=P,default=P(__file__).with_name('gb01-jaguar-j2.py'));p.add_argument('--j3-tool',type=P,default=P(__file__).with_name('gb01-jaguar-j3.py'));a=p.parse_args()
    try:
        check(not a.out.exists() and not a.out.is_symlink(),'Use a new output directory');j2=runpy.run_path(str(a.j2_tool));j3=runpy.run_path(str(a.j3_tool));src=a.boot
        expected={n.strip():h for h,n in (l.split(maxsplit=1) for l in (src/'SHA256SUMS').read_text().splitlines())}
        for n in NAMES:check(expected.get(n)==sha((src/n).read_bytes()),'Checksum mismatch: '+n)
        check(sha((src/'bzImage').read_bytes())==j2['KERNEL_HASH'],'Wrong kernel')
        md=json.loads((src/'GB01.json').read_text());raw=gzip.decompress((src/'initramfs.cpio.gz').read_bytes());r=[x for x in j2['records'](raw) if x[0]=='init'];check(len(r)==1,'Expected one init')
        _,f,h,d=r[0];old=raw[d:d+f[6]];check(md['jaguar_j3']['before_sha256']==J2_SHA and md['jaguar_j4']['after_sha256']==sha(old),'J4 provenance mismatch')
        report={};new=patch(old,j2,j3,report);hdr=bytearray(raw[h:d]);hdr[54:62]=f'{len(new):08x}'.encode()
        if hdr[:6]==b'070702':hdr[102:110]=f'{sum(new)&0xffffffff:08x}'.encode()
        packed=raw[:h]+hdr+new+bytes(-len(new)%4)+raw[(d+len(old)+3)&~3:];r=[x for x in j2['records'](packed) if x[0]=='init'];check(len(r)==1 and r[0][1][6]==len(new),'CPIO validation failed')
        # Version-specific actual ramdisk entry (not merely a bootargs label).
        entries=[x for x in j2['records'](packed) if x[0]=='gb01-probe/entry'];check(len(entries)==1,'Missing original probe entry')
        _,ef,eh,ed=entries[0];entry=packed[ed:ed+ef[6]];check(entry.startswith(b'#!/gb01-probe/busybox sh\n') and b'exec /init' in entry,'Unexpected probe wrapper')
        entry=entry.replace(b'GB01 PROBE:',b'GB01 J5 PROBE:')
        packed+=bytes(-len(packed)%4)+cpio_entry('gb01-probe/entry-j5',ef[1],entry,995105)+cpio_entry('TRAILER!!!',0,b'',995106)
        check(sum(x[0]=='gb01-probe/entry-j5' for x in j2['records'](packed))==1,'J5 wrapper missing')
        report['rdinit']='/gb01-probe/entry-j5';md['jaguar_j5']=report;a.out.mkdir()
        for n in ('bzImage','vram.txt'):shutil.copyfile(src/n,a.out/n)
        cmd=[x for x in (src/'bootargs.txt').read_text().split() if not x.startswith(('rdinit=','gb01.build='))];cmd+=['rdinit=/gb01-probe/entry-j5','gb01.build=J5'];cmd=' '.join(cmd)
        check(len(cmd.encode())<struct.unpack_from('<I',(src/'bzImage').read_bytes(),0x238)[0],'Command line too long');(a.out/'bootargs.txt').write_text(cmd+'\n')
        (a.out/'initramfs.cpio.gz').write_bytes(gzip.compress(packed,mtime=0));(a.out/'GB01.json').write_text(json.dumps(md,indent=2)+'\n');(a.out/'J5-report.json').write_text(json.dumps(report,indent=2)+'\n');(a.out/'SHA256SUMS').write_text(''.join(f'{sha((a.out/n).read_bytes())}  {n}\n' for n in NAMES));print(json.dumps(report,indent=2));print('Boot set:',a.out)
    except (ValueError,OSError,KeyError,subprocess.CalledProcessError,struct.error) as e:p.error(str(e))
if __name__=='__main__':main()
