#!/usr/bin/env python3
"""Transactional upgrade from hardware-tested Jaguar ISA v2 (kernel #19)."""
import argparse, hashlib, json, pathlib, shutil, sys, tempfile, subprocess
P=pathlib.Path
ROOT=P(__file__).resolve().parent
EXPECTED={'jaguar_ext.h':'db01c9b3d8a534e81124f0ce3c0d1b70d149b071723d41356c26eb0735b1f042','jaguar_ops.h':'a94c8d4f5530429594748326324dfeeb55fb0c0535a790783a67aaac3354a3ad'}
FILES=(*EXPECTED,'jaguar_more.h')
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def require(v,m):
    if not v:raise ValueError(m)
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--kernel',required=True,type=P);p.add_argument('--check-only',action='store_true');p.add_argument('--hardware-hardening',action='store_true',help='Also apply separate, experimental TSC/MT7668 defensive fixes');a=p.parse_args();k=a.kernel.resolve();f=k/'arch/x86/kernel/fpu';backup=k/'.jaguar-isa-v3-backup'
    require((k/'.jaguar-isa-v2-backup').is_dir(),'Expected installed v2; do not apply to pristine ACK')
    require('jaguar_vector(&insn, regs)' in (f/'isa_emu.c').read_text(),'Missing v1/v2 handler')
    manifest=json.loads((ROOT/'hardware-hashes.json').read_text()) if a.hardware_hardening else {}
    if all((f/n).is_file() and sha(f/n)==sha(ROOT/n) for n in FILES):
        require(all(sha(k/n)==v['after'] for n,v in manifest.items()),'v3 ISA already installed; hardware hardening not applied. Use separate hardware-hardening.patch after reviewing source hashes.')
        print('Jaguar ISA v3 already installed');return
    for n,h in EXPECTED.items():require(sha(f/n)==h,'Unexpected v2 source hash: '+n)
    require(not (f/'jaguar_more.h').exists(),'Unexpected existing jaguar_more.h')
    require(not backup.exists(),'Existing v3 backup; review before retrying')
    for n,v in manifest.items():require(sha(k/n)==v['before'],'Hardware source differs: '+n)
    if manifest:
        subprocess.run(['patch','--dry-run','--batch','--forward','-p1','-i',str(ROOT/'hardware-hardening.patch')],cwd=k,check=True)
    if a.check_only:print('Verified exact v2 headers and requested hardware inputs');return
    originals=[str((f/n).relative_to(k)) for n in EXPECTED]+list(manifest)
    added=str((f/'jaguar_more.h').relative_to(k))
    backup.mkdir();written=[]
    try:
        for n in originals:
            dest=backup/n;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(k/n,dest)
        for n in FILES:
            with tempfile.NamedTemporaryFile(dir=f,delete=False) as t:t.write((ROOT/n).read_bytes());tmp=P(t.name)
            try:tmp.chmod(0o644);tmp.replace(f/n);written.append(str((f/n).relative_to(k)))
            finally:tmp.unlink(missing_ok=True)
        if manifest:
            written.extend(manifest)
            subprocess.run(['patch','--batch','--forward','-p1','-i',str(ROOT/'hardware-hardening.patch')],cwd=k,check=True)
            for n,v in manifest.items():require(sha(k/n)==v['after'],'Unexpected patched hardware file: '+n)
        (backup/'manifest.json').write_text(json.dumps({'originals':originals,'added':[added],'hardware_hardening':bool(manifest)},indent=2)+'\n')
    except BaseException:
        for n in written:
            if n in originals:shutil.copy2(backup/n,k/n)
            else:(k/n).unlink(missing_ok=True)
        raise
    print('Jaguar ISA v3 installed; build #20. Backup:',backup)
    if manifest:print('Experimental hardware counter guards and TSC fix installed.')
if __name__=='__main__':
    try:main()
    except (OSError,ValueError,subprocess.CalledProcessError) as e:sys.exit('ERROR: '+str(e))
