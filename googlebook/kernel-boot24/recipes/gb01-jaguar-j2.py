#!/usr/bin/env python3
"""GB01 J2: checked BMI2 MULX fallback for the observed Android init crash.
Leaves original boot set, kernel, and Android disk untouched.
"""
import argparse, gzip, hashlib, json, pathlib, shutil, stat, struct, subprocess, tempfile, re, collections
RIP=0x2e9ad4
INIT_SIZE=3137864
BEFORE=bytes.fromhex('f6 0f 1f 44 00 00 83 7c 32 04 0b 74 0e 48 83 c6 40 48 39 f1 75 f0 e9 44 02 00 00 48 8b 54 32 20 48 b9 ab aa aa aa aa aa aa aa')
OLD=bytes.fromhex('c4 62 93 f6 e9')
AFTER=bytes.fromhex('48 83 fa 18 0f 82 26 02 00 00 0f b7 48 38 48 85 c9')
# LEA below red zone; save flags, RAX and RDX; MUL RCX; move high half
# to R13 (identical MULX destinations select high half); restore; jump back.
STUB=bytes.fromhex('48 8d 64 24 80 9c 50 52 48 89 d0 48 f7 e1 49 89 d5 5a 58 9d 48 8d a4 24 80 00 00 00')
PH=struct.Struct('<IIQQQQQQ')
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


def align(n,a): return (n+a-1)//a*a

def jump(src,dest): return b'\xe9'+struct.pack('<i',dest-src-5)

def headers(data):
    require(data[:6]==b'\x7fELF\x02\x01' and struct.unpack_from('<HH',data,16)==(2,62),'Expected x86-64 ET_EXEC')
    off=struct.unpack_from('<Q',data,32)[0]; es,num=struct.unpack_from('<HH',data,54)
    require(es==56 and 0<num<128 and off+num*es<=len(data),'Unexpected ELF program header table')
    h=[list(PH.unpack_from(data,off+i*es)) for i in range(num)]
    return off,h

def fileoff(h,va,size):
    m=[x[2]+va-x[3] for x in h if x[0]==1 and x[1]&1 and x[3]<=va and va+size<=x[3]+x[5]]
    require(len(m)==1,'Address is not uniquely mapped to executable file bytes')
    return m[0]

def patch(data,strict=True):
    po,h=headers(data)
    off=fileoff(h,RIP,len(OLD)+len(AFTER)) if strict else 0
    if strict:
        require(len(data)==INIT_SIZE,'Unexpected J1 /init size')
        require(data[off-len(BEFORE):off+len(OLD)+len(AFTER)]==BEFORE+OLD+AFTER,'J2 crash signature mismatch')
        require(data.count(BEFORE+OLD+AFTER)==1,'Crash signature is not unique')
        require(data[fileoff(h,0x3139e6,10):fileoff(h,0x3139e6,10)+10]==bytes.fromhex('50 89 f0 48 89 d1 f3 aa 58 c3'),'J1 memset fix missing')
    # Relocate the PHDR table into a separate, appended RX PT_LOAD. Do not
    # overwrite existing segment contents, section tables, or PT_GNU_STACK.
    # Linux finds AT_PHDR from the PT_LOAD containing e_phoff.
    loads=[x for x in h if x[0]==1]
    require(loads and all(x[5]<=x[6] for x in loads),'Malformed load segments')
    a=max(4096,max(x[7] for x in loads));require(a<=2**21 and a&(a-1)==0,'Unexpected segment alignment')
    va=align(max(x[3]+x[6] for x in loads),a); fo=align(len(data),a)
    num=len(h)+1; table_size=num*56; codeoff=align(table_size,16); codeva=va+codeoff
    body=STUB+jump(codeva+len(STUB),RIP+5)
    size=codeoff+len(body)
    for x in h:
        if x[0]==6: x[:]=[6,4,fo,va,va,table_size,table_size,8]
    h.append([1,5,fo,va,va,size,size,a])
    b=bytearray(data)
    if strict: b[off:off+5]=jump(RIP,codeva)
    struct.pack_into('<Q',b,32,fo);struct.pack_into('<H',b,56,num)
    b.extend(bytes(fo-len(b)));b.extend(b''.join(PH.pack(*x) for x in h));b.extend(bytes(codeoff-table_size));b.extend(body)
    return bytes(b),off,codeva

def inventory(data):
    # Linear disassembly is an inventory, not proof of executed code or a
    # complete ISA classifier. Never rewrite an unconfirmed instruction.
    if not shutil.which('objdump'): return 'objdump missing; inventory skipped\n'
    with tempfile.TemporaryDirectory() as td:
        f=pathlib.Path(td)/'init';f.write_bytes(data)
        r=subprocess.run(['objdump','-d','-M','intel','--no-show-raw-insn',str(f)],capture_output=True,text=True)
    if r.returncode: return 'Disassembly unavailable: '+r.stderr
    hits=[];counts=collections.Counter()
    for l in r.stdout.splitlines():
        m=re.match(r'\s*([0-9a-f]+):\s+([a-z][a-z0-9]*)\s*(.*)',l)
        if not m: continue
        addr,op,args=m.groups()
        if op in {'mulx','pdep','pext','bzhi','shlx','shrx','sarx','rorx','andn','bextr','blsi','blsr','blsmsk','adcx','adox','movbe'} or op.startswith(('vgf2','vpdp','vpmadd52','vpbroadcast','vperm','vpgather','vpshufb','vpsllv','vpsrlv','vpsrav')) or 'zmm' in args or re.search(r'\bymm\d+\b',args) and op.startswith(('vp','vbroadcast')):
            counts[op]+=1;hits.append(f'{addr}: {op} {args}')
    return 'Candidate newer-ISA instructions (includes false positives, not exhaustive):\n'+str(dict(counts))+'\n'+'\n'.join(hits)+'\n'

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--boot',required=True,type=pathlib.Path);p.add_argument('--out',required=True,type=pathlib.Path)
    a=p.parse_args();src=a.boot;out=a.out
    try:
        require(not out.exists() and not out.is_symlink(),'Choose a new output directory')
        require(sha((src/'bzImage').read_bytes())==KERNEL_HASH,'Expected build #17')
        expected={n.strip():h for h,n in (line.split(maxsplit=1) for line in (src/'SHA256SUMS').read_text().splitlines())}
        for n in NAMES: require(expected.get(n)==sha((src/n).read_bytes()),'Source checksum mismatch: '+n)
        raw=gzip.decompress((src/'initramfs.cpio.gz').read_bytes());recs=list(records(raw));init=[r for r in recs if r[0]=='init']
        require(len(init)==1,'Expected exactly one /init record');_,f,h,d=init[0];require(stat.S_ISREG(f[1]) and f[4]==1,'Expected regular standalone /init')
        old=raw[d:d+f[6]];new,off,va=patch(old)
        # Preserve original newc header fields and rebuild file size/checksum.
        hdr=bytearray(raw[h:d]);hdr[54:62]=f'{len(new):08x}'.encode()
        if hdr[:6]==b'070702':hdr[102:110]=f'{sum(new)&0xffffffff:08x}'.encode()
        packed_raw=raw[:h]+hdr+new+bytes(-len(new)%4)+raw[align(d+len(old),4):]
        rr=[r for r in records(packed_raw) if r[0]=='init'];require(len(rr)==1 and rr[0][1][6]==len(new),'Repacked CPIO validation failed')
        packed=gzip.compress(packed_raw,mtime=0);require(len(packed)<=64*1024*1024,'Ramdisk too large')
        md=json.loads((src/'GB01.json').read_text());md['jaguar_j2']={'rip':hex(RIP),'elf_offset':hex(off),'trampoline_va':hex(va),'before_sha256':sha(old),'after_sha256':sha(new),'scope':'observed MULX only; J1 preserved'}
        out.mkdir()
        for n in ('bzImage','vram.txt','bootargs.txt'):shutil.copyfile(src/n,out/n)
        (out/'initramfs.cpio.gz').write_bytes(packed);(out/'GB01.json').write_text(json.dumps(md,indent=2)+'\n')
        (out/'ISA-inventory.txt').write_text(inventory(new))
        (out/'SHA256SUMS').write_text(''.join(f'{sha((out/n).read_bytes())}  {n}\n' for n in NAMES))
        print(f'J2 patched {RIP:#x}, trampoline {va:#x}, ELF {len(old)} -> {len(new)} bytes')
        print('Boot set:',out);print('ISA inventory:',out/'ISA-inventory.txt')
    except (ValueError,OSError,struct.error) as e:p.error(str(e))
if __name__=='__main__':main()
