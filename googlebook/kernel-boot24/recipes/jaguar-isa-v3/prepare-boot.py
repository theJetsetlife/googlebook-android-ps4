#!/usr/bin/env python3
"""Create a separate J7 + Jaguar ISA v3 boot set; leave input untouched."""
import argparse, hashlib, json, pathlib, shutil, struct, tempfile
P=pathlib.Path
NAMES=('bzImage','initramfs.cpio.gz','bootargs.txt','vram.txt','GB01.json')
BASE='0887369d9e7c76ac22a8237fee0f5784f6f5a316c3928c7b1c440999a4e9de9c'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def check(v,m):
    if not v:raise ValueError(m)
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--boot',type=P,required=True);p.add_argument('--kernel',type=P,required=True);p.add_argument('--out',type=P,required=True);a=p.parse_args();a.out=a.out.resolve()
    check(not a.out.exists(),'Choose a new output directory')
    expected={n.strip():h for h,n in (l.split(maxsplit=1) for l in (a.boot/'SHA256SUMS').read_text().splitlines())}
    for n in NAMES:check(expected.get(n)==sha(a.boot/n),'Checksum mismatch: '+n)
    check(sha(a.boot/'bzImage')==BASE,'Expected original #17 kernel in source boot set')
    k=a.kernel.read_bytes();newhash=hashlib.sha256(k).hexdigest();check(newhash!=BASE,'New kernel must differ from #17')
    check(len(k)>=0x264 and k[0x1fe:0x200]==b'\x55\xaa' and k[0x202:0x206]==b'HdrS' and k[0x236]&1,'Expected x86-64 Linux bzImage')
    check(len(k)<=128*1024*1024,'Kernel exceeds loader limit')
    args=(a.boot/'bootargs.txt').read_text().split();check('rdinit=/gb01-probe/entry-j7' in args and 'gb01.build=J7' in args,'Expected J7 boot args')
    cmd=' '.join([x for x in args if not x.startswith(('gb01.build=','jaguar_isa='))]+['gb01.build=J7-ISA3','jaguar_isa=1'])
    check(len(cmd.encode())<min(4096,struct.unpack_from('<I',k,0x238)[0]),'Kernel command line too long')
    md=json.loads((a.boot/'GB01.json').read_text());md['jaguar_isa_v3']={'kernel_sha256':newhash,'base_kernel_sha256':BASE,'enabled':True,'upstream':'59c7c309ed28dd03a4a1aa3947645f4ef2891cb7'}
    a.out.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.isa3-',dir=a.out.parent) as temp:
        t=P(temp)/'boot';t.mkdir();(t/'bzImage').write_bytes(k);(t/'bootargs.txt').write_text(cmd+'\n');(t/'GB01.json').write_text(json.dumps(md,indent=2)+'\n')
        for n in ('initramfs.cpio.gz','vram.txt'):shutil.copy2(a.boot/n,t/n)
        (t/'SHA256SUMS').write_text(''.join(f'{sha(t/n)}  {n}\n' for n in NAMES));t.rename(a.out)
    print('Boot set:',a.out);print('Kernel SHA256:',newhash)
if __name__=='__main__':
    try:main()
    except (OSError,ValueError) as e:raise SystemExit('ERROR: '+str(e))
