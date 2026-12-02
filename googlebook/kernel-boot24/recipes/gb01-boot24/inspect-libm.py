#!/usr/bin/env python3
"""Resolve BOOT21's reported ELF file offset through the executable PT_LOAD."""
import argparse, hashlib, struct, subprocess
from pathlib import Path
p=argparse.ArgumentParser(description=__doc__);p.add_argument('libm',type=Path);p.add_argument('--offset',type=lambda x:int(x,0),default=0x3a545);a=p.parse_args();b=a.libm.read_bytes();assert b[:6]==b'\x7fELF\x02\x01' and struct.unpack_from('<H',b,18)[0]==62,'Expected little-endian x86-64 ELF'
phoff=struct.unpack_from('<Q',b,32)[0];entsize,n=struct.unpack_from('<HH',b,54);assert entsize>=56 and phoff+n*entsize<=len(b)
for i in range(n):
    typ,flags,off,va,pa,filesz,memsz,align=struct.unpack_from('<IIQQQQQQ',b,phoff+i*entsize)
    if typ==1 and flags&1 and off<=a.offset<off+filesz:
        addr=va+a.offset-off;print('SHA256:',hashlib.sha256(b).hexdigest());print(f'file offset {a.offset:#x}, virtual address {addr:#x}, bytes {b[a.offset:a.offset+15].hex()}',flush=True)
        subprocess.run(['objdump','-d','-Mintel',f'--start-address={addr:#x}',f'--stop-address={addr+48:#x}',str(a.libm)],check=True);break
else:raise SystemExit('Reported offset is not in an executable PT_LOAD; check ELF identity and mapping')
