#!/usr/bin/env python3
"""J6: extend J5 with short-site lowering, remaining register BMI and TZCNT.
Uses original J4 and J5 manifests; no writes to input or disks.
"""
import argparse, collections, gzip, hashlib, json, lzma, pathlib, re, runpy, shutil, struct, subprocess, tempfile
P=pathlib.Path
NAMES=('bzImage','initramfs.cpio.gz','bootargs.txt','vram.txt','GB01.json')
PH=struct.Struct('<IIQQQQQQ')
FAULT=0x313e95

def check(v,m):
    if not v:raise ValueError(m)
def sha(b):return hashlib.sha256(b).hexdigest()
def run(*a):return subprocess.check_output(a,text=True)
def extract(src,j2):
    expected={n.strip():h for h,n in (l.split(maxsplit=1) for l in (src/'SHA256SUMS').read_text().splitlines())}
    for n in NAMES:check(expected.get(n)==sha((src/n).read_bytes()),'Checksum mismatch: '+str(src/n))
    check(sha((src/'bzImage').read_bytes())==j2['KERNEL_HASH'],'Wrong kernel')
    raw=gzip.decompress((src/'initramfs.cpio.gz').read_bytes()); rec=[x for x in j2['records'](raw) if x[0]=='init'];check(len(rec)==1,'Expected one init')
    _,f,h,d=rec[0];return raw,rec[0],raw[d:d+f[6]],json.loads((src/'GB01.json').read_text())
def tzcnt(ins,j5):
    a,raw,op,args,target=ins
    if op!='tzcnt' or len(args)!=2:return None
    d,s=args;R=j5['ROOT'];R32=j5['R32'];R64=j5['R64']
    if d not in R or R[d]=='rsp':return None
    w=32 if d in R32 else 64; used={R.get(x,x) for x in re.findall(r'\b[a-z][a-z0-9]*\b',','.join(args))}
    g=next((r for r in R64 if r not in used|{'rsp'}),None)
    if g is None:return None
    G=R32[R64.index(g)] if w==32 else g;label=f'j6_tz_{a:x}'
    if s in R and R[s]!='rsp' and (s in R32)==(w==32):load=f'mov {G},{s}'
    elif '[' in s:
        try:q=j5['addrstr'](s,136,target);check(j5['WIDTH'][q.split()[0]]==w//8,'width')
        except (ValueError,KeyError):return None
        load=f'mov {G},{q}'
    else:return None
    # TZCNT sets CF iff source=0 and ZF iff result=0. Other arithmetic flags undefined.
    return ['lea rsp,[rsp-128]',f'push {g}',load,f'test {G},{G}',f'jz {label}_zero',f'bsf {G},{G}',f'test {G},{G}','clc',f'jmp {label}_done',f'{label}_zero:',f'mov {G},{w}',f'test {G},{G}','stc',f'{label}_done:',f'mov {d},{G}',f'pop {g}','lea rsp,[rsp+128]']
def countshift(ins,j5):
    a,raw,op,args,target=ins
    if op not in {'vpslld','vpsllq','vpsllw','vpsrld','vpsrlq','vpsrlw','vpsrad'} or len(args)!=3:return None
    d,s,c=args
    if not(d.startswith('ymm') and s.startswith('ymm') and c.startswith('xmm')):return None
    used={int(x) for x in re.findall(r'[xy]mm(\d+)',','.join(args))};r=[i for i in range(15,-1,-1) if i not in used][:2]
    x,y=[f'xmm{i}' for i in r];X,Y=[f'ymm{i}' for i in r]
    return ['lea rsp,[rsp-224]',f'vmovdqu [rsp],{X}',f'vmovdqu [rsp+32],{Y}',f'vmovdqu [rsp+64],{s}',f'vmovdqu {x},[rsp+64]',f'vmovdqu {y},[rsp+80]',f'{op} {x},{x},{c}',f'{op} {y},{y},{c}',f'vinsertf128 {d},{X},{y},1',f'vmovdqu {X},[rsp]',f'vmovdqu {Y},[rsp+32]','lea rsp,[rsp+224]']
def body(i,j5,j3):
    a,raw,op,args,target=i
    x=tzcnt(i,j5) or countshift(i,j5) or j5['candidate'](i,j3)
    if x:return x
    if op in j3['OPS']:return j3['lower'](op,args,f'j6_bmi_{a:x}')
    return None
JCC=set('ja jae jb jbe jc je jg jge jl jle jna jnae jnb jnbe jnc jne jng jnge jnl jnle jno jnp jns jnz jo jp jpe jpo js jz'.split())
def branch(i):
    a,raw,op,args,target=i
    if (op=='jmp' or op in JCC) and len(args)==1 and re.fullmatch(r'0x[0-9a-f]+',args[0]):return int(args[0],16)
    return None

def patch(data,reference,j2,j3,j5,report):
    po,ph=j2['headers'](data);last=ph[-1];check(last[:2]==[1,5] and last[5]==last[6] and last[2]+last[5]==len(data),'Unexpected J5 RX layout')
    def off(a,n):return j2['fileoff'](ph,a,n)
    check(data[off(FAULT,4):off(FAULT,4)+4]==bytes.fromhex('c5fdd7c0'),'J5 fault signature missing')
    b=bytearray(data);fo=(len(b)+15)&~15;va=last[3]+fo-last[2]
    with tempfile.TemporaryDirectory() as td:
        t=P(td);(t/'init').write_bytes(data);(t/'ref').write_bytes(reference)
        subprocess.run(['objcopy','--dump-section','.gnu_debugdata='+str(t/'sym.xz'),str(t/'ref'),str(t/'copy')],check=True)
        (t/'sym').write_bytes(lzma.decompress((t/'sym.xz').read_bytes()))
        targets=set()
        for line in run('nm','-n','-S',str(t/'sym')).splitlines():
            m=re.match(r'([0-9a-f]+)(?: [0-9a-f]+)? [tT] ',line)
            if m:targets.add(int(m[1],16))
        seq=j5['insns'](run('objdump','-d','-w','-M','intel',str(t/'init')))
        ref=j5['insns'](run('objdump','-d','-w','-M','intel',str(t/'ref')))
        # Include return targets of previously generated J2-J5 stubs.
        start=(po+len(ph)*56+15)&~15;startva=last[3]+start-last[2]
        (t/'rx').write_bytes(data[start:]);rx=j5['insns'](run('objdump','-D','-b','binary','-m','i386:x86-64','-w','-M','intel','--adjust-vma='+hex(startva),str(t/'rx')))
        for a,raw,op,args,target in seq+ref+rx:
            if op.startswith(('j','call','loop')) and args and re.fullmatch(r'0x[0-9a-f]+',args[0]):targets.add(int(args[0],16))
            if op=='lea' and target is not None:targets.add(target)
        # Conservative jump-table protection: every plausible table run referenced
        # by a RIP LEA, with entries relative to its base, is protected.
        insaddrs={x[0] for x in ref}; ro=[x for x in ph if x[0]==1 and x[1]==4]
        for _,_,op,_,target in ref:
            if op!='lea' or target is None:continue
            for p in ro:
                if not p[3]<=target<=p[3]+p[5]-4:continue
                pos=p[2]+target-p[3]; stop=min(p[2]+p[5],pos+4096); hits=[]
                for q in range(pos,stop-3,4):
                    dest=target+struct.unpack_from('<i',data,q)[0]
                    if dest not in insaddrs:break
                    hits.append(dest)
                if len(hits)>=2:targets.update(hits)
        asm=['.intel_syntax noprefix','.text'];sites=[];counts=collections.Counter();unresolved=collections.Counter();groups=0;i=0
        while i<len(seq):
            x=seq[i];a,raw,op,args,target=x
            if j5['SCUDO']<=a<j5['SCUDO_END']:i+=1;continue
            try:bb=body(x,j5,j3)
            except (ValueError,KeyError,IndexError):bb=None
            if bb is None:
                if op in j3['OPS'] or op=='tzcnt' or op.startswith(('vpgather','vpmaskmov')) or ((op in j5['VECTOR'] or j5['EXTEND'].fullmatch(op)) and (op in j5['BROADCAST'] or op=='vgf2p8affineqb' or any('ymm' in k for k in args))):unresolved[op]+=1
                i+=1;continue
            group=[(x,bb,True)];n=len(raw);terminal=False
            while n<5 and i+len(group)<len(seq):
                nxt=seq[i+len(group)]
                if nxt[0]!=a+n or nxt[0] in targets or j5['SCUDO']<=nxt[0]<j5['SCUDO_END']:break
                try:nb=body(nxt,j5,j3)
                except (ValueError,KeyError,IndexError):nb=None
                translated=nb is not None
                if nb is None:
                    br=branch(nxt)
                    if br is not None:
                        # Re-encode branch at new location, rather than copying its displacement.
                        nb=[f'{nxt[2]} {br:#x}'];terminal=nxt[2]=='jmp'
                    elif nxt[2]=='ret' and nxt[1]==b'\xc3':nb=['ret'];terminal=True
                    elif j5['relocatable'](nxt):nb=['.byte '+','.join(hex(z) for z in nxt[1])]
                    else:break
                group.append((nxt,nb,translated));n+=len(nxt[1])
                if terminal:break
            if n<5:unresolved[op+' short site']+=1;i+=1;continue
            label=f'entry_{a:x}';asm += [f'.global {label}',label+':']
            for gi,gb,translated in group:
                o=off(gi[0],len(gi[1]));check(data[o:o+len(gi[1])]==gi[1],'Instruction bytes mismatch');asm+=gb
                if translated:counts[gi[2]]+=1
            if not terminal:asm += [f'jmp {a+n:#x}']
            sites.append((a,n,label));groups+=len(group)>1;i+=len(group)
        check(any(a<=FAULT<a+n for a,n,_ in sites),'Known J5 fault not lowered; refusing output')
        (t/'stubs.s').write_text('\n'.join(asm)+'\n.section .note.GNU-stack,"",@progbits\n')
        subprocess.run(['as','--64','-o',str(t/'stubs.o'),str(t/'stubs.s')],check=True)
        subprocess.run(['ld','-Ttext',hex(va),'-e',hex(va),'-o',str(t/'code'),str(t/'stubs.o')],check=True)
        subprocess.run(['objcopy','-O','binary','--only-section=.text',str(t/'code'),str(t/'code.bin')],check=True)
        code=(t/'code.bin').read_bytes();sym={m[2]:int(m[1],16) for l in run('nm','-n',str(t/'code')).splitlines() if (m:=re.match(r'([0-9a-f]+) [tT] (entry_\w+)$',l))}
        for a,n,label in sites:
            check(va<=sym[label]<va+len(code),'Bad trampoline target');o=off(a,n);b[o:o+n]=b'\xe9'+struct.pack('<i',sym[label]-a-5)+b'\x90'*(n-5)
        b.extend(bytes(fo-len(b)));b.extend(code);last[5]=last[6]=len(b)-last[2];PH.pack_into(b,po+(len(ph)-1)*56,*last)
        report.update({'lowered':dict(counts),'short_groups':groups,'trampolines':len(sites),'unresolved_candidates':dict(unresolved),'rx_bytes_added':len(code),'before_sha256':sha(data),'after_sha256':sha(b),'fault':hex(FAULT),'fault_lowered':True})
    return bytes(b)

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--boot',required=True,type=P);p.add_argument('--reference',required=True,type=P,help='Original J4 boot set used to build J5');p.add_argument('--out',required=True,type=P);p.add_argument('--tools',type=P,default=P(__file__).parent);a=p.parse_args()
    try:
        check(not a.out.exists() and not a.out.is_symlink(),'Use new output directory');j2,j3,j5=[runpy.run_path(str(a.tools/f'gb01-jaguar-j{i}.py')) for i in (2,3,5)]
        raw,r,old,md=extract(a.boot,j2);_,_,ref,refmd=extract(a.reference,j2);check(md['jaguar_j5']['before_sha256']==sha(ref) and md['jaguar_j5']['after_sha256']==sha(old),'J4/J5 provenance mismatch')
        report={};new=patch(old,ref,j2,j3,j5,report);_,f,h,d=r;hdr=bytearray(raw[h:d]);hdr[54:62]=f'{len(new):08x}'.encode()
        if hdr[:6]==b'070702':hdr[102:110]=f'{sum(new)&0xffffffff:08x}'.encode()
        packed=raw[:h]+hdr+new+bytes(-len(new)%4)+raw[(d+len(old)+3)&~3:]
        rec=[x for x in j2['records'](packed) if x[0]=='gb01-probe/entry-j5'];check(len(rec)==1,'Missing J5 entry');_,ef,eh,ed=rec[0];entry=packed[ed:ed+ef[6]].replace(b'GB01 J5 PROBE:',b'GB01 J6 PROBE:');check(b'exec /init' in entry,'Unexpected wrapper')
        packed+=bytes(-len(packed)%4)+j5['cpio_entry']('gb01-probe/entry-j6',ef[1],entry,995107)+j5['cpio_entry']('TRAILER!!!',0,b'',995108)
        rr=[x for x in j2['records'](packed) if x[0]=='init'];check(len(rr)==1 and sha(packed[rr[0][3]:rr[0][3]+rr[0][1][6]])==sha(new),'CPIO validation failed')
        check(sum(x[0]=='gb01-probe/entry-j6' for x in j2['records'](packed))==1,'J6 wrapper missing')
        report['rdinit']='/gb01-probe/entry-j6';md['jaguar_j6']=report
        cmd=' '.join([x for x in (a.boot/'bootargs.txt').read_text().split() if not x.startswith(('rdinit=','gb01.build='))]+['rdinit=/gb01-probe/entry-j6','gb01.build=J6']);check(len(cmd.encode())<struct.unpack_from('<I',(a.boot/'bzImage').read_bytes(),0x238)[0],'Command line too long')
        a.out.mkdir()
        for n in ('bzImage','vram.txt'):shutil.copyfile(a.boot/n,a.out/n)
        (a.out/'bootargs.txt').write_text(cmd+'\n');(a.out/'initramfs.cpio.gz').write_bytes(gzip.compress(packed,mtime=0));(a.out/'GB01.json').write_text(json.dumps(md,indent=2)+'\n');(a.out/'J6-report.json').write_text(json.dumps(report,indent=2)+'\n');(a.out/'SHA256SUMS').write_text(''.join(f'{sha((a.out/n).read_bytes())}  {n}\n' for n in NAMES));print(json.dumps(report,indent=2));print('Boot set:',a.out)
    except (OSError,ValueError,KeyError,IndexError,struct.error,subprocess.CalledProcessError) as e:p.error(str(e))
if __name__=='__main__':main()
