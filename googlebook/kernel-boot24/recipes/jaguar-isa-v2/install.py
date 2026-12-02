#!/usr/bin/env python3
"""Upgrade the installed Jaguar ISA v1 headers without touching other kernel code."""
import argparse, hashlib, pathlib, sys, shutil, tempfile
P=pathlib.Path
ROOT=P(__file__).resolve().parent
EXPECTED={'jaguar_ext.h':'fbdc458682e295bd772ace8cc36f247e66b6774b8b810a578874ac2ab1e1a00d','jaguar_ops.h':'917f482ce5258c8d6d518bf8942eb1411fe7d8f42222017e01119806b75aed9a'}
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def require(v,m):
    if not v:raise ValueError(m)
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--kernel',required=True,type=P);p.add_argument('--check-only',action='store_true');a=p.parse_args();k=a.kernel.resolve();f=k/'arch/x86/kernel/fpu';backup=k/'.jaguar-isa-v2-backup'
    require((k/'.jaguar-isa-v1-backup/manifest.json').is_file(),'Expected installed v1; do not apply this to pristine ACK')
    require('jaguar_vector(&insn, regs)' in (f/'isa_emu.c').read_text(),'Missing v1 handler')
    if all(sha(f/n)==sha(ROOT/n) for n in EXPECTED):print('Jaguar ISA v2 already installed');return
    for n,h in EXPECTED.items():require(sha(f/n)==h,'Unexpected v1 source hash: '+n)
    require(not backup.exists(),'Existing v2 backup; review before retrying')
    if a.check_only:print('Verified exact installed v1 headers');return
    backup.mkdir();written=[]
    try:
        for n in EXPECTED:shutil.copy2(f/n,backup/n)
        for n in EXPECTED:
            with tempfile.NamedTemporaryFile(dir=f,delete=False) as t:t.write((ROOT/n).read_bytes());tmp=P(t.name)
            try:shutil.copymode(f/n,tmp);tmp.replace(f/n);written.append(n)
            finally:tmp.unlink(missing_ok=True)
    except BaseException:
        for n in written:shutil.copy2(backup/n,f/n)
        raise
    print('Jaguar ISA v2 installed; build #19. Backup:',backup)
if __name__=='__main__':
    try:main()
    except (OSError,ValueError) as e:sys.exit('ERROR: '+str(e))
