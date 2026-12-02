#!/usr/bin/env python3
"""GB01 Jaguar first-init experiment: replace the confirmed large memset path.
Only a new boot directory is written; no disk, kernel or verified partition edits.
"""
import argparse, gzip, hashlib, json, pathlib, shutil, stat, struct

RIP=0x3139e6
INIT_SIZE=3137864
BEFORE=bytes.fromhex('40 0f 86 e3 00 00 00 f3 0f 7f 47 20 f3 0f 7f 47 30 f3 0f 7f 44 17 c0 f3 0f 7f 44 17 d0 48 81 fa 80 00 00 00 0f 86 c0 00 00 00')
OLD=bytes.fromhex('c4 e2 7d 78 c0 c5 fe 7f 47 40')
AFTER=bytes.fromhex('c5 fe 7f 47 60 c5 fe 7f 44 17 80 c5')
# At this site RAX = original destination, RDI = destination, RSI = fill byte,
# RDX = length. SysV ABI has DF clear. Previous stores used legacy SSE only.
# push rax; mov eax,esi; mov rcx,rdx; rep stosb; pop rax; ret.
NEW=bytes.fromhex('50 89 f0 48 89 d1 f3 aa 58 c3')
KERNEL_HASH='0887369d9e7c76ac22a8237fee0f5784f6f5a316c3928c7b1c440999a4e9de9c'
NAMES=('bzImage','initramfs.cpio.gz','bootargs.txt','vram.txt','GB01.json')

def require(ok,msg):
    if not ok: raise ValueError(msg)

def sha(data): return hashlib.sha256(data).hexdigest()

def records(raw):
    i=0
    while i<len(raw):
        if raw[i]==0: i+=1; continue
        require(i%4==0 and raw[i:i+6] in (b'070701',b'070702') and i+110<=len(raw),f'Bad CPIO header at {i}')
        f=[int(raw[i+6+j*8:i+14+j*8],16) for j in range(13)]
        n=raw[i+110:i+110+f[11]]
        require(f[11]>0 and n.endswith(b'\0'),'Bad CPIO name')
        name=n[:-1].decode().removeprefix('./').lstrip('/')
        d=(i+110+f[11]+3)&~3; end=(d+f[6]+3)&~3
        require(end<=len(raw),'Truncated CPIO')
        yield name, f, i, d
        i=end

def patch_init(data):
    require(len(data)==INIT_SIZE and data[:6]==b'\x7fELF\x02\x01','Unexpected /init ELF size or format')
    require(struct.unpack_from('<HH',data,16)==(2,62),'Expected x86-64 ET_EXEC')
    ph=struct.unpack_from('<Q',data,32)[0]; es,num=struct.unpack_from('<HH',data,54)
    require(es>=56 and ph+es*num<=len(data),'Invalid ELF program headers')
    matches=[]
    for i in range(num):
        typ,flags,off,va,pa,filesz,memsz,align=struct.unpack_from('<IIQQQQQQ',data,ph+i*es)
        if typ==1 and flags&1 and va<=RIP and RIP+len(OLD)+len(AFTER)<=va+filesz:
            matches.append(off+RIP-va)
    require(len(matches)==1,'Fault address does not map uniquely to executable PT_LOAD')
    off=matches[0]
    require(off>=len(BEFORE) and off+len(OLD)+len(AFTER)<=len(data),'Invalid fault offset')
    require(data[off-len(BEFORE):off+len(OLD)+len(AFTER)]==BEFORE+OLD+AFTER,'Crash signature mismatch: refusing to modify a different executable')
    require(data.count(BEFORE+OLD+AFTER)==1,'Fault signature not unique')
    return data[:off]+NEW+data[off+len(OLD):],off

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--boot',required=True,type=pathlib.Path,help='Existing boot-probe-v2 directory')
    p.add_argument('--out',required=True,type=pathlib.Path)
    p.add_argument('--netconsole',required=True,help='Exact previously working netconsole value, without netconsole= prefix')
    a=p.parse_args(); src=a.boot; out=a.out
    try:
        require(not out.exists() and not out.is_symlink(),'Choose a new output directory')
        require(sha((src/'bzImage').read_bytes())==KERNEL_HASH,'Unexpected kernel: expected build #17')
        expected={n.strip():h for h,n in (line.split(maxsplit=1) for line in (src/'SHA256SUMS').read_text().splitlines())}
        for n in NAMES: require(expected.get(n)==sha((src/n).read_bytes()),'Source checksum mismatch: '+n)
        raw=bytearray(gzip.decompress((src/'initramfs.cpio.gz').read_bytes()))
        recs=list(records(raw)); init=[r for r in recs if r[0]=='init']
        require(len(init)==1,'Expected exactly one /init record')
        require(any(r[0]=='gb01-probe/entry' for r in recs),'Missing v2 probe')
        _,f,h,d=init[0]; require(stat.S_ISREG(f[1]) and f[4]==1,'Expected standalone regular /init')
        old=bytes(raw[d:d+f[6]]); new,off=patch_init(old)
        raw[d:d+f[6]]=new
        if raw[h:h+6]==b'070702': raw[h+102:h+110]=f'{sum(new)&0xffffffff:08x}'.encode()
        require(len(new)==len(old),'Unexpected ELF size change')
        require(a.netconsole and all(32<ord(c)<127 for c in a.netconsole),'Invalid netconsole value')
        words=(src/'bootargs.txt').read_text().split()
        require('rdinit=/gb01-probe/entry' in words,'Unexpected probe boot arguments')
        words=[w for w in words if w!='initcall_debug' and not w.startswith('netconsole=')]
        words.append('netconsole='+a.netconsole)
        cmd=' '.join(words)+'\n'
        require(len(cmd.encode())<struct.unpack_from('<I',(src/'bzImage').read_bytes(),0x238)[0],'Command line too long')
        packed=gzip.compress(raw,mtime=0)
        require(len(packed)<=64*1024*1024,'Ramdisk too large for loader')
        out.mkdir()
        for n in ('bzImage','vram.txt'): shutil.copyfile(src/n,out/n)
        (out/'initramfs.cpio.gz').write_bytes(packed); (out/'bootargs.txt').write_text(cmd)
        md=json.loads((src/'GB01.json').read_text()); md['jaguar_init_patch']={'rip':hex(RIP),'elf_offset':hex(off),'before':OLD.hex(),'after':NEW.hex(),'init_sha256_before':sha(old),'init_sha256_after':sha(new),'scope':'large memset fallback only; other unsupported instructions unresolved'}
        (out/'GB01.json').write_text(json.dumps(md,indent=2)+'\n')
        (out/'SHA256SUMS').write_text(''.join(f'{sha((out/n).read_bytes())}  {n}\n' for n in NAMES))
        print(f'Patched /init at virtual {RIP:#x}, file offset {off:#x}; preserved ELF size and CPIO metadata.')
        print('New boot set:',out)
    except (ValueError,OSError,struct.error) as e: p.error(str(e))
if __name__=='__main__': main()
