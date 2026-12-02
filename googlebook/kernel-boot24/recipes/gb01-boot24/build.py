#!/usr/bin/env python3
"""Build BOOT24 against the exact BOOT23 configuration; no device writes."""
import argparse, hashlib, json, os, re, shutil, struct, subprocess, tempfile, time
from pathlib import Path
from boot21_reference import REQUIRED, FILES, config, sha, check
ROOT=Path(__file__).resolve().parent
FPU=Path('arch/x86/kernel/fpu')
import boot23_reference as old
BASE={**old.BASE, **{n:sha(ROOT/n) for n in old.NEW}}
NEW=('jaguar_boot24.h',)
OPTIMIZED=('jaguar_ext.h','jaguar_more.h')
def vector_transform(name,s):
    pairs={'jaguar_ext.h':[('jag_binary(d,a,b,32,op)){kind=6','jag_binary(d,a,b,0,op)){kind=6'),('jag_map2(d,a,b,32,op)){kind=7','jag_map2(d,a,b,0,op)){kind=7')], 'jaguar_more.h':[('jag_shift_group(d,b,len,op,group,0)){kind=20','jag_shift_group(d,b,0,op,group,0)){kind=20'),('jag_binary3(d,a,b,len,op)){kind=22','jag_binary3(d,a,b,0,op)){kind=22'),('jag_map23(d,a,b,len,op)&&','jag_map23(d,a,b,0,op)&&')]}
    for a,b in pairs[name]:s=old.old.once(s,a,b)
    return s

MARK='/* GB01 BOOT24 register integer fast path */'
def transform(s):
    check(old.MARK in s and MARK not in s and 'jaguar_boot24.h' not in s,'Expected unmodified BOOT23 source')
    s=old.old.once(s,'#include "jaguar_boot23.h"','#include "jaguar_boot23.h"\n#include "jaguar_boot24.h"\n'+MARK)
    s=old.old.once(s,'\tnbuf = insn_fetch_from_user(regs, buf);','\tnbuf = insn_fetch_from_user(regs, buf);\n\tkind = jaguar_fast_integer(buf, nbuf, regs);\n\tif (kind) { count_hit(ip, kind); return true; }')
    s=old.old.once(s,'jaguar_isa: total=%ld kind=%d comm=%s ip=%#lx\\n",n,kind,current->comm,ip);','jaguar_isa: total=%ld kind=%d comm=%s pid=%d tgid=%d ip=%#lx\\n",n,kind,current->comm,task_pid_nr(current),task_tgid_nr(current),ip);')
    return s
def read_boot(src):
    manifest={n.strip():h for h,n in (x.split(maxsplit=1) for x in (src/'SHA256SUMS').read_text().splitlines())}
    for n in FILES:check(manifest.get(n)==sha(src/n),'BOOT23 checksum mismatch: '+n)
    args=(src/'bootargs.txt').read_text().split();check('gb01.build=J7-ISA3-BOOT23' in args and 'jaguar_isa=1' in args,'Expected BOOT23 boot set')
    return args

def embedded(root,kernel,where):
    where.write_bytes(subprocess.check_output([root/'scripts/extract-ikconfig',kernel],cwd=root));return config(where)
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--kernel',type=Path,required=True);p.add_argument('--boot',type=Path,required=True);p.add_argument('--out',type=Path,required=True);p.add_argument('--jobs',type=int,default=min(3,os.cpu_count() or 1));p.add_argument('--check-only',action='store_true');a=p.parse_args()
    k=a.kernel.resolve();src=a.boot.resolve();out=a.out.resolve();args=read_boot(src);check(a.jobs>0 and not out.exists(),'Choose new output and positive job count')
    for n,h in BASE.items():check(sha(k/FPU/n)==h,'ISA3 header changed: '+n)
    isa=k/FPU/'isa_emu.c';original=isa.read_text();changed=transform(original);check(all(not (k/FPU/n).exists() for n in NEW),'Existing BOOT24 headers; restore backup before retry')
    cfg=k/'.config';orig=config(cfg);binary=k/'arch/x86/boot/bzImage'
    vector_changes={n:vector_transform(n,(k/FPU/n).read_text()) for n in OPTIMIZED}
    with tempfile.TemporaryDirectory() as t:
        check(embedded(k,src/'bzImage',Path(t)/'config')==orig,'Local .config differs from BOOT23 embedded config')
    mandatory=set(REQUIRED)|{'PS4_CPUFREQ','SND_HDA_CORE','CDROM','BLK_DEV_SR','DRM_FBDEV_EMULATION'}
    check(all(orig.get(s)=='y' for s in mandatory),'Missing required built-in: '+str(sorted(s for s in mandatory if orig.get(s)!='y')))
    check([x for x in args if x.startswith('module_blacklist=')]==['module_blacklist=acpi_cpufreq,snd_hda_core,cdrom'],'Unexpected module blacklist; preserve the tested baseline')
    if a.check_only:print('BOOT23 hashes, config and source anchors verified; no changes');return
    backup=k/('.gb01-boot24-backup-'+str(time.time_ns()));backup.mkdir();shutil.copy2(isa,backup/'isa_emu.c');shutil.copy2(cfg,backup/'config')
    for n in OPTIMIZED:shutil.copy2(k/FPU/n,backup/n)
    if binary.is_file():shutil.copy2(binary,backup/'bzImage')
    print('Backup:',backup,flush=True)
    try:
        for n in NEW:shutil.copy2(ROOT/n,k/FPU/n)
        isa.write_text(changed)
        for n,v in vector_changes.items():(k/FPU/n).write_text(v)
        subprocess.run(['make','LLVM=1',f'-j{a.jobs}','KBUILD_BUILD_VERSION=24','bzImage'],cwd=k,check=True)
        check(embedded(k,binary,backup/'built.config')==orig,'Unexpected kernel config regression')
        check(sha(binary)!=sha(src/'bzImage'),'Kernel unchanged')
        raw=binary.read_bytes();check(0x264<=len(raw)<=128*1024*1024 and raw[0x1fe:0x200]==b'\x55\xaa' and raw[0x202:0x206]==b'HdrS' and raw[0x236]&1,'Invalid bzImage')
        # Preserve BOOT23 blacklist; it did not eliminate module ABI rejections.
        cmd=' '.join([x for x in args if not x.startswith('gb01.build=')]+['gb01.build=J7-ISA3-BOOT24'])
        check(len(cmd.encode())<min(4096,struct.unpack_from('<I',raw,0x238)[0]),'Command line too long')
        out.parent.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(prefix='.boot24-',dir=out.parent) as t:
            stage=Path(t)/'boot';stage.mkdir();shutil.copy2(binary,stage/'bzImage')
            for n in ('initramfs.cpio.gz','vram.txt'):shutil.copy2(src/n,stage/n)
            (stage/'bootargs.txt').write_text(cmd+'\n');md=json.loads((src/'GB01.json').read_text());md['boot24']={'build':24,'kernel_sha256':sha(binary),'baseline_sha256':sha(src/'bzImage'),'config_sha256':sha(cfg),'isa':'register ADX/MULX fast path; zero-work vector classification; BOOT23 coverage retained; PID/TGID samples','graphics':'not deployed','module_blacklist':['acpi_cpufreq','snd_hda_core','cdrom']};(stage/'GB01.json').write_text(json.dumps(md,indent=2)+'\n');(stage/'SHA256SUMS').write_text(''.join(f'{sha(stage/n)}  {n}\n' for n in FILES));stage.rename(out)
        print('BOOT24 READY:',out,flush=True)
    except BaseException:
        shutil.copy2(backup/'isa_emu.c',isa);shutil.copy2(backup/'config',cfg)
        for n in NEW:(k/FPU/n).unlink(missing_ok=True)
        for n in OPTIMIZED:shutil.copy2(backup/n,k/FPU/n)
        if (backup/'bzImage').exists():shutil.copy2(backup/'bzImage',binary)
        print('Restored source, config and prior bzImage. Build intermediates may remain.',flush=True);raise
if __name__=='__main__':
    try:main()
    except (OSError,ValueError,RuntimeError,subprocess.CalledProcessError) as e:raise SystemExit('ERROR: '+str(e))
