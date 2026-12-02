#!/usr/bin/env python3
"""GB01-J4: replace the verified Bionic affinity popcount routine in J3.
No modifications to input boot set, kernel, or disks. Requires J2 helper.
"""
import argparse, gzip, hashlib, json, pathlib, runpy, shutil, struct
P=pathlib.Path
NAMES=('bzImage','initramfs.cpio.gz','bootargs.txt','vram.txt','GB01.json')
ENTRY=0x2e30c0
SIZE=0x211
BEFORE='8860ea5d3f23387f171356c93a914617dc780455f26a838648f77be41654ff45'
J2_SHA='2e541e6e15e419023166ee4cd58415d406e01e7b5a4d0870195d35bd8888dad7'
CODE=bytes.fromhex('31c048c1ef037410f3480fb81601d04883c60848ffcf75f0c3')
def sha(b):return hashlib.sha256(b).hexdigest()
def check(v,m):
    if not v:raise ValueError(m)
def patch(b,j2):
    _,h=j2['headers'](b)
    off=j2['fileoff'](h,ENTRY,SIZE)
    check(sha(b[off:off+SIZE])==BEFORE,'Unexpected __sched_cpucount function bytes')
    check(b[off+0x4a:off+0x53]==bytes.fromhex('c4e27d580d9dc0f3ff'),'Crash opcode mismatch')
    # Retain original routine's size and all unrelated bytes.
    return b[:off]+CODE+b'\xcc'*(SIZE-len(CODE))+b[off+SIZE:]
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--boot',type=P,required=True);p.add_argument('--out',type=P,required=True)
    p.add_argument('--j2-tool',type=P,default=P(__file__).with_name('gb01-jaguar-j2.py'));a=p.parse_args()
    try:
        check(not a.out.exists() and not a.out.is_symlink(),'Use a new output directory')
        j2=runpy.run_path(str(a.j2_tool));src=a.boot
        expected={n.strip():h for h,n in (l.split(maxsplit=1) for l in (src/'SHA256SUMS').read_text().splitlines())}
        for n in NAMES:check(expected.get(n)==sha((src/n).read_bytes()),'Checksum mismatch: '+n)
        check(sha((src/'bzImage').read_bytes())==j2['KERNEL_HASH'],'Wrong kernel')
        md=json.loads((src/'GB01.json').read_text());j3=md['jaguar_j3']
        raw=gzip.decompress((src/'initramfs.cpio.gz').read_bytes());r=[x for x in j2['records'](raw) if x[0]=='init'];check(len(r)==1,'Expected one init')
        _,f,h,d=r[0];old=raw[d:d+f[6]]
        check(j3['before_sha256']==J2_SHA and j3['after_sha256']==sha(old),'J3 provenance mismatch')
        new=patch(old,j2);check(len(new)==len(old),'Unexpected size change')
        hdr=bytearray(raw[h:d]);
        if hdr[:6]==b'070702':hdr[102:110]=f'{sum(new)&0xffffffff:08x}'.encode()
        packed=raw[:h]+hdr+new+raw[d+len(old):]
        check(len(packed)==len(raw),'CPIO length changed')
        report={'function':'__sched_cpucount','entry':hex(ENTRY),'fault':hex(ENTRY+0x4a),'before_sha256':sha(old),'after_sha256':sha(new),'implementation':'POPCNT over complete 64-bit affinity words; no AVX2/GFNI; ignores partial final word like original.'}
        md['jaguar_j4']=report;a.out.mkdir()
        for n in ('bzImage','vram.txt','bootargs.txt'):shutil.copyfile(src/n,a.out/n)
        (a.out/'initramfs.cpio.gz').write_bytes(gzip.compress(packed,mtime=0));(a.out/'GB01.json').write_text(json.dumps(md,indent=2)+'\n');(a.out/'J4-report.json').write_text(json.dumps(report,indent=2)+'\n');(a.out/'SHA256SUMS').write_text(''.join(f'{sha((a.out/n).read_bytes())}  {n}\n' for n in NAMES));print(json.dumps(report,indent=2));print('Boot set:',a.out)
    except (ValueError,OSError,KeyError,struct.error) as e:p.error(str(e))
if __name__=='__main__':main()
