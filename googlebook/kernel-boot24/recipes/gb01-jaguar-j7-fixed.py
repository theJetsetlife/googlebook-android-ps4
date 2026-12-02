#!/usr/bin/env python3
"""GB01 J7: SHA backend redirect and batch remaining vector lowering.
Requires J2/J5/J6 scripts beside this file, Python 3 and GNU binutils.
Only operates on the exact J6 boot set; no block-device writes.
"""
import argparse, collections, gzip, hashlib, json, pathlib, re, runpy, shutil, struct, subprocess, tempfile
P=pathlib.Path
NAMES=('bzImage','initramfs.cpio.gz','bootargs.txt','vram.txt','GB01.json')
PH=struct.Struct('<IIQQQQQQ')
J6_SHA='e3400fabce10b5f4c38918b751df40141772fcfe986eac8b29609d8a695e6fc2'
SHA_HW=0x28e880; SHA_SW=0x28d700; FAULT=0x28e8eb

def check(x,msg):
    if not x: raise ValueError(msg)
def sha(b): return hashlib.sha256(b).hexdigest()
def run(*args): return subprocess.check_output(args,text=True)

def lower(ins,j5):
    a,raw,op,args,target=ins
    if op not in {'vpgatherqd','vpgatherqq','vpgatherdd','vpsllvd','vpsrlvd'}:return None
    label=f'j7_{a:x}'
    used={j5['ROOT'].get(x,x) for x in re.findall(r'\b[a-z][a-z0-9]*\b',','.join(args))}
    g,h= [x for x in ('r11','r10','r9','r8','rax','rdx','rsi','rdi') if x not in used][:2]
    gd,hd=[j5['R32'][j5['R64'].index(x)] for x in (g,h)]
    # Red zone untouched; preserve flags and all scratch GPRs. No SIMD scratch.
    delta=392
    pro=['lea rsp,[rsp-128]','pushfq','lea rsp,[rsp-256]',f'mov [rsp+128],{g}',f'mov [rsp+136],{h}','mov [rsp+144],rcx']
    epi=[f'mov {g},[rsp+128]',f'mov {h},[rsp+136]','mov rcx,[rsp+144]','lea rsp,[rsp+256]','popfq','lea rsp,[rsp+128]']
    s=[]
    if op in ('vpsllvd','vpsrlvd'):
        d,x,y=args
        check(all(re.fullmatch(r'xmm(?:[0-9]|1[0-5])',v) for v in (d,x)),'unsupported variable shift form')
        s += [f'vmovdqu [rsp],{x}']
        if re.fullmatch(r'xmm(?:[0-9]|1[0-5])',y):
            s += [f'vmovdqu [rsp+32],{y}']
        elif y.startswith('XMMWORD PTR ['):
            q=j5['addrstr'](y,delta,target)
            for lane in (0,8):
                operand=q.replace('XMMWORD','QWORD')[:-1]+f'+{lane}]'
                s += [f'mov {g},{operand}',f'mov [rsp+{32+lane}],{g}']
        else:raise ValueError('unsupported variable shift count')
        for i in range(4):
            s += [f'mov {gd},[rsp+{4*i}]',f'mov ecx,[rsp+{32+4*i}]','cmp ecx,32',f'jae {label}_zero{i}',f'{"shl" if op=="vpsllvd" else "shr"} {gd},cl',f'jmp {label}_store{i}',f'{label}_zero{i}:',f'xor {gd},{gd}',f'{label}_store{i}:',f'mov [rsp+{64+4*i}],{gd}']
        s += [f'vmovdqu {d},[rsp+64]']
    else:
        d,mem,m=args
        mm=re.fullmatch(r'(DWORD|QWORD) PTR \[(?:(r(?:ax|bx|cx|dx|si|di|bp|sp|[89]|1[0-5]))\+)?((?:xmm|ymm)(?:[0-9]|1[0-5]))\*([1248])([+-]0x[0-9a-f]+)?\]',mem)
        check(mm is not None,'unsupported gather address '+mem)
        width,base,index,scale,disp=mm.groups(); w=8 if width=='QWORD' else 4; iw=4 if op=='vpgatherdd' else 8
        n=4; check(d.startswith('ymm')==(w==8) and m.startswith('ymm')==(w==8) and index.startswith('ymm')==(iw==8),'unexpected gather widths')
        check(len({re.sub(r'^[xy]mm','',x) for x in (d,m,index)})==3,'overlapping gather registers')
        check(base!='rsp','stack-based gather not implemented')
        s += [f'vmovdqu [rsp],{d}',f'vmovdqu [rsp+32],{index}',f'vmovdqu [rsp+64],{m}']
        # Stage only original operands. Inactive lanes keep original destination;
        # active lanes read exactly 4 or 8 bytes. Mask is cleared on success.
        for i in range(n):
            s += [f'cmp {width} PTR [rsp+{64+i*w}],0',f'jns {label}_skip{i}',(f'movsxd {g},DWORD PTR [rsp+{32+i*iw}]' if iw==4 else f'mov {g},[rsp+{32+i*iw}]')]
            addr=(base+'+' if base else '')+g+'*'+scale+(disp or '')
            v=h if w==8 else hd
            s += [f'mov {v},{width} PTR [{addr}]',f'mov [rsp+{i*w}],{v}',f'{label}_skip{i}:']
        s += [f'vmovdqu {d},[rsp]',f'vxorps {m},{m},{m}']
    return pro+s+epi

def maskmove(ins):
    a,raw,op,args,target=ins
    if op!='vpmaskmovd':return None
    # VEX.66.0F38 W0 VPMASKMOVD and VMASKMOVPS have identical lane masks,
    # memory widths and data bits. Only opcode differs.
    b=bytearray(raw);check(len(b)>=5 and b[0]==0xc4 and b[1]&31==2 and b[2]&0x83==1 and b[3] in (0x8c,0x8e),'unexpected maskmove encoding')
    b[3]-=0x60;return bytes(b)

def patch(data,j2,j5,report):
    check(sha(data)==J6_SHA,'Unexpected J6 init hash; refusing mismatched executable')
    po,ph=j2['headers'](data);last=ph[-1];check(last[:2]==[1,5] and last[5]==last[6] and last[2]+last[5]==len(data),'unexpected RX layout')
    off=lambda a,n:j2['fileoff'](ph,a,n)
    check(data[off(FAULT,4):off(FAULT,4)+4]==bytes.fromhex('0f38cbd1'),'SHA fault signature missing')
    check(data[off(SHA_HW,7):off(SHA_HW,7)+7]==bytes.fromhex('488d0df9c5f8ff'),'SHA hardware entry mismatch')
    check(data[off(SHA_SW,7):off(SHA_SW,7)+7]==bytes.fromhex('4889e053554154'),'SHA software entry mismatch')
    b=bytearray(data);o=off(SHA_HW,7);b[o:o+7]=b'\xe9'+struct.pack('<i',SHA_SW-SHA_HW-5)+b'\x90\x90'
    fo=(len(b)+15)&~15;va=last[3]+fo-last[2]
    with tempfile.TemporaryDirectory() as td:
        t=P(td);(t/'init').write_bytes(data);seq=j5['insns'](run('objdump','-d','-w','-M','intel',str(t/'init')))
        asm=['.intel_syntax noprefix','.text'];sites=[];counts=collections.Counter();unresolved=[]
        for i in seq:
            a,raw,op,args,target=i
            if j5['SCUDO']<=a<j5['SCUDO_END']:continue
            if op=='vpmaskmovd':
                code=maskmove(i);o=off(a,len(raw));check(data[o:o+len(raw)]==raw,'maskmove mismatch');b[o:o+len(raw)]=code;counts[op]+=1;continue
            try:body=lower(i,j5)
            except (ValueError,IndexError,KeyError) as e:unresolved.append([hex(a),op,str(e)]);continue
            if body is None:continue
            if len(raw)<5:unresolved.append([hex(a),op,'short site']);continue
            label=f'entry_{a:x}';asm += [f'.global {label}',label+':']+body+[f'jmp {a+len(raw):#x}'];sites.append((a,raw,label));counts[op]+=1
        (t/'stubs.s').write_text('\n'.join(asm)+'\n.section .note.GNU-stack,"",@progbits\n')
        subprocess.run(['as','--64','-o',str(t/'stubs.o'),str(t/'stubs.s')],check=True);subprocess.run(['ld','-Ttext',hex(va),'-e',hex(va),'-o',str(t/'code'),str(t/'stubs.o')],check=True)
        subprocess.run(['objcopy','-O','binary','--only-section=.text',str(t/'code'),str(t/'code.bin')],check=True)
        code=(t/'code.bin').read_bytes();sym={m[2]:int(m[1],16) for l in run('nm','-n',str(t/'code')).splitlines() if (m:=re.match(r'([0-9a-f]+) [tT] (entry_\w+)$',l))}
        for a,raw,label in sites:
            check(va<=sym[label]<va+len(code),'bad stub target');o=off(a,len(raw));check(data[o:o+len(raw)]==raw,'site mismatch');b[o:o+len(raw)]=b'\xe9'+struct.pack('<i',sym[label]-a-5)+b'\x90'*(len(raw)-5)
        b.extend(bytes(fo-len(b)));b.extend(code);last[5]=last[6]=len(b)-last[2];PH.pack_into(b,po+(len(ph)-1)*56,*last)
    report.update({'sha256_redirect':{'hardware':hex(SHA_HW),'software':hex(SHA_SW),'bypassed_sha_instructions':56},'lowered':dict(counts),'unresolved_new_pass':unresolved,'rx_bytes_added':len(code),'before_sha256':sha(data),'after_sha256':sha(b),'gather_limitation':'Valid memory execution only: partial architectural state on a fault is not reproduced.'})
    return bytes(b)

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--boot',required=True,type=P);p.add_argument('--out',required=True,type=P);p.add_argument('--tools',type=P,default=P(__file__).parent);a=p.parse_args()
    try:
        check(not a.out.exists() and not a.out.is_symlink(),'Use a new output directory');j2,j5,j6=[runpy.run_path(str(a.tools/f'gb01-jaguar-j{i}.py')) for i in (2,5,6)]
        raw,r,old,md=j6['extract'](a.boot,j2);check(md['jaguar_j6']['after_sha256']==sha(old),'J6 provenance mismatch')
        report={};new=patch(old,j2,j5,report);_,f,h,d=r;hdr=bytearray(raw[h:d]);hdr[54:62]=f'{len(new):08x}'.encode()
        if hdr[:6]==b'070702':hdr[102:110]=f'{sum(new)&0xffffffff:08x}'.encode()
        packed=raw[:h]+hdr+new+bytes(-len(new)%4)+raw[(d+len(old)+3)&~3:]
        rec=[x for x in j2['records'](packed) if x[0]=='gb01-probe/entry-j6'];check(len(rec)==1,'missing J6 wrapper');_,ef,eh,ed=rec[0];entry=packed[ed:ed+ef[6]].replace(b'GB01 J6 PROBE:',b'GB01 J7 PROBE:');check(b'exec /init' in entry,'unexpected wrapper')
        packed+=bytes(-len(packed)%4)+j5['cpio_entry']('gb01-probe/entry-j7',ef[1],entry,995109)+j5['cpio_entry']('TRAILER!!!',0,b'',995110)
        rr=[x for x in j2['records'](packed) if x[0]=='init'];check(len(rr)==1 and sha(packed[rr[0][3]:rr[0][3]+rr[0][1][6]])==sha(new),'CPIO validation failed');check(sum(x[0]=='gb01-probe/entry-j7' for x in j2['records'](packed))==1,'J7 wrapper missing')
        report['rdinit']='/gb01-probe/entry-j7';md['jaguar_j7']=report;cmd=' '.join([x for x in (a.boot/'bootargs.txt').read_text().split() if not x.startswith(('rdinit=','gb01.build='))]+['rdinit=/gb01-probe/entry-j7','gb01.build=J7']);check(len(cmd.encode())<struct.unpack_from('<I',(a.boot/'bzImage').read_bytes(),0x238)[0],'command line too long')
        a.out.mkdir()
        for n in ('bzImage','vram.txt'):shutil.copyfile(a.boot/n,a.out/n)
        (a.out/'bootargs.txt').write_text(cmd+'\n');(a.out/'initramfs.cpio.gz').write_bytes(gzip.compress(packed,mtime=0));(a.out/'GB01.json').write_text(json.dumps(md,indent=2)+'\n');(a.out/'J7-report.json').write_text(json.dumps(report,indent=2)+'\n');(a.out/'SHA256SUMS').write_text(''.join(f'{sha((a.out/n).read_bytes())}  {n}\n' for n in NAMES));print(json.dumps(report,indent=2));print('Boot set:',a.out)
    except (OSError,ValueError,KeyError,IndexError,struct.error,subprocess.CalledProcessError) as e:p.error(str(e))
if __name__=='__main__':main()
