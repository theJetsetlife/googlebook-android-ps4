#!/usr/bin/env python3
"""Add a PID1 handoff marker to GB01; use the static BusyBox from the known recovery."""
import argparse, gzip, hashlib, pathlib, shutil, stat, struct

def records(raw):
    i=0
    while i<len(raw):
        if raw[i]==0:
            i+=1; continue
        if raw[i:i+6] not in (b'070701',b'070702') or i%4:
            raise ValueError(f'Unexpected CPIO data at {i}')
        f=[int(raw[i+6+j*8:i+14+j*8],16) for j in range(13)]
        n=raw[i+110:i+110+f[11]-1].decode().removeprefix('./').lstrip('/')
        d=(i+110+f[11]+3)&~3; end=(d+f[6]+3)&~3
        if end>len(raw): raise ValueError('Truncated CPIO')
        yield n, f[1], raw[d:d+f[6]]
        i=end

def entry(name, mode, data, ino):
    n=name.encode()+b'\0'; v=[ino,mode,0,0,1,0,len(data),0,0,0,0,len(n),0]
    a=b'070701'+b''.join(f'{x:08x}'.encode() for x in v)+n
    return a+bytes(-len(a)%4)+data+bytes(-len(data)%4)

def sha(p):
    with p.open('rb') as f: return hashlib.file_digest(f,'sha256').hexdigest()

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--boot',type=pathlib.Path,required=True)
    inputs=p.add_mutually_exclusive_group(required=True)
    inputs.add_argument('--recovery',type=pathlib.Path)
    inputs.add_argument('--busybox',type=pathlib.Path,help='Known-working static BusyBox executable')
    p.add_argument('--out',type=pathlib.Path,required=True)
    a=p.parse_args(); src=a.boot; out=a.out
    if out.exists(): p.error('Choose a new output directory')
    for line in (src/'SHA256SUMS').read_text().splitlines():
        h,n=line.split(maxsplit=1)
        if sha(src/n)!=h: p.error('Source checksum mismatch: '+n)
    raw=gzip.decompress((src/'initramfs.cpio.gz').read_bytes())
    init=[(m,d) for n,m,d in records(raw) if n=='init']
    if not init: p.error('No /init in original Android ramdisk')
    mode,data=init[-1]; print('Original /init mode:',oct(mode),'bytes:',len(data),'prefix:',repr(data[:32]))
    if not (stat.S_ISREG(mode) or stat.S_ISLNK(mode)): p.error('Unexpected /init type')
    if a.busybox:
        b=a.busybox.read_bytes()
        if hashlib.sha256(b).hexdigest() != 'e75af5c054cc3c3f3ccb04dd9c513c98b7df706b78ffcf4f94b1c74304ff4291':
            p.error('BusyBox differs from the known-working recovery executable')
    else:
        rec=gzip.decompress(a.recovery.read_bytes())
        bb=[d for n,m,d in records(rec) if pathlib.PurePosixPath(n).name=='busybox' and stat.S_ISREG(m) and d.startswith(b'\x7fELF')]
        unique=list({hashlib.sha256(d).hexdigest():d for d in bb}.values())
        if len(unique)!=1: p.error('No unique ELF BusyBox; use --busybox with the supplied executable')
        b=unique[0]
    if len(b)<64 or b[:4]!=b'\x7fELF': p.error('Not an ELF executable')
    phoff=struct.unpack_from('<Q',b,32)[0]; es,num=struct.unpack_from('<HH',b,54)
    if es<56 or phoff+es*num>len(b): p.error('Malformed ELF program headers')
    if b[4:6]!=b'\x02\x01' or struct.unpack_from('<H',b,18)[0]!=62 or any(struct.unpack_from('<I',b,phoff+i*es)[0]==3 for i in range(num)):
        p.error('BusyBox must be static x86-64')
    script=b'''#!/gb01-probe/busybox sh
printf '\\nGB01 PROBE: kernel reached userspace (PID %s)\\n' "$$"
/gb01-probe/busybox ls -l /init
printf 'GB01 PROBE: executing original Android /init now\\n'
exec /init "$@"
'''
    extra=b''.join(entry(n,m,d,990100+i) for i,(n,m,d) in enumerate([
        ('gb01-probe',stat.S_IFDIR|0o755,b''),('gb01-probe/busybox',stat.S_IFREG|0o755,b),('gb01-probe/entry',stat.S_IFREG|0o755,script),('TRAILER!!!',0,b'')]))
    new=raw+bytes(-len(raw)%4)+extra
    assert any(n=='gb01-probe/entry' for n,m,d in records(new))
    cmd=(src/'bootargs.txt').read_text().split()
    cmd=[w for w in cmd if not w.startswith(('rdinit=','loglevel=')) and w!='initcall_debug']
    cmd+=['rdinit=/gb01-probe/entry','loglevel=8','initcall_debug']
    kernel=(src/'bzImage').read_bytes()
    if len(' '.join(cmd).encode())>=struct.unpack_from('<I',kernel,0x238)[0]: p.error('Command line too long')
    out.mkdir()
    for n in ('bzImage','vram.txt','GB01.json'): shutil.copyfile(src/n,out/n)
    (out/'initramfs.cpio.gz').write_bytes(gzip.compress(new,mtime=0))
    (out/'bootargs.txt').write_text(' '.join(cmd)+'\n')
    names=['bzImage','initramfs.cpio.gz','bootargs.txt','vram.txt','GB01.json']
    (out/'SHA256SUMS').write_text(''.join(f'{sha(out/n)}  {n}\n' for n in names))
    print('Staged diagnostic boot set:',out,'(original GB01 and disk unchanged)')
if __name__=='__main__': main()
