#!/usr/bin/env python3
"""Build BOOT23 against the exact BOOT22 configuration; no device writes."""
import argparse, hashlib, json, os, re, shutil, struct, subprocess, tempfile, time
from pathlib import Path
from boot21_reference import REQUIRED, FILES, config, sha, check
ROOT=Path(__file__).resolve().parent
FPU=Path('arch/x86/kernel/fpu')
import boot22_reference as old
BASE={**old.BASE, **{n:sha(ROOT/n) for n in old.NEW}}
NEW=('jaguar_boot23.h',)
MARK='/* GB01 BOOT23 FP lane movement and prefixed MULX */'
def transform(s):
    check(old.MARK in s and MARK not in s and 'jaguar_boot23.h' not in s,'Expected unmodified BOOT22 source')
    s=old.once(s,'#include "jaguar_fma_dispatch.h"','#include "jaguar_fma_dispatch.h"\n#include "jaguar_boot23.h"\n'+MARK)
    s=old.once(s,'\tnbuf = insn_fetch_from_user(regs, buf);','\tnbuf = insn_fetch_from_user(regs, buf);\n\tif (nbuf > 0 && nbuf <= MAX_INSN_SIZE && jaguar_prefixed_mulx(buf, nbuf, regs)) { count_hit(ip, 103); return true; }')
    s=old.once(s,'\tif (jaguar_fma(&insn, regs)) { count_hit(ip, 102); return true; }','\tif (jaguar_fp_moves(&insn, regs)) { count_hit(ip, 104); return true; }\n\tif (jaguar_fma(&insn, regs)) { count_hit(ip, 102); return true; }')
    return s
def read_boot(src):
    manifest={n.strip():h for h,n in (x.split(maxsplit=1) for x in (src/'SHA256SUMS').read_text().splitlines())}
    for n in FILES:check(manifest.get(n)==sha(src/n),'BOOT22 checksum mismatch: '+n)
    args=(src/'bootargs.txt').read_text().split();check('gb01.build=J7-ISA3-BOOT22' in args and 'jaguar_isa=1' in args,'Expected BOOT22 boot set')
    return args

def embedded(root,kernel,where):
    where.write_bytes(subprocess.check_output([root/'scripts/extract-ikconfig',kernel],cwd=root));return config(where)
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--kernel',type=Path,required=True);p.add_argument('--boot',type=Path,required=True);p.add_argument('--out',type=Path,required=True);p.add_argument('--jobs',type=int,default=os.cpu_count() or 1);p.add_argument('--check-only',action='store_true');a=p.parse_args()
    k=a.kernel.resolve();src=a.boot.resolve();out=a.out.resolve();args=read_boot(src);check(a.jobs>0 and not out.exists(),'Choose new output and positive job count')
    for n,h in BASE.items():check(sha(k/FPU/n)==h,'ISA3 header changed: '+n)
    isa=k/FPU/'isa_emu.c';original=isa.read_text();changed=transform(original);check(all(not (k/FPU/n).exists() for n in NEW),'Existing BOOT23 headers; restore backup before retry')
    cfg=k/'.config';orig=config(cfg);binary=k/'arch/x86/boot/bzImage'
    with tempfile.TemporaryDirectory() as t:
        check(embedded(k,src/'bzImage',Path(t)/'config')==orig,'Local .config differs from BOOT22 embedded config')
    mandatory=set(REQUIRED)|{'PS4_CPUFREQ','SND_HDA_CORE','CDROM','BLK_DEV_SR','DRM_FBDEV_EMULATION'}
    check(all(orig.get(s)=='y' for s in mandatory),'Missing required built-in: '+str(sorted(s for s in mandatory if orig.get(s)!='y')))
    check([x for x in args if x.startswith('module_blacklist=')]==['module_blacklist=acpi_cpufreq,snd_hda_core,cdrom'],'Unexpected module blacklist; preserve the tested baseline')
    if a.check_only:print('BOOT22 hashes, config and source anchors verified; no changes');return
    backup=k/('.gb01-boot23-backup-'+str(time.time_ns()));backup.mkdir();shutil.copy2(isa,backup/'isa_emu.c');shutil.copy2(cfg,backup/'config')
    if binary.is_file():shutil.copy2(binary,backup/'bzImage')
    print('Backup:',backup,flush=True)
    try:
        for n in NEW:shutil.copy2(ROOT/n,k/FPU/n)
        isa.write_text(changed)
        subprocess.run(['make','LLVM=1',f'-j{a.jobs}','KBUILD_BUILD_VERSION=23','bzImage'],cwd=k,check=True)
        check(embedded(k,binary,backup/'built.config')==orig,'Unexpected kernel config regression')
        check(sha(binary)!=sha(src/'bzImage'),'Kernel unchanged')
        raw=binary.read_bytes();check(0x264<=len(raw)<=128*1024*1024 and raw[0x1fe:0x200]==b'\x55\xaa' and raw[0x202:0x206]==b'HdrS' and raw[0x236]&1,'Invalid bzImage')
        # Preserve BOOT22 blacklist; it did not eliminate module ABI rejections.
        cmd=' '.join([x for x in args if not x.startswith('gb01.build=')]+['gb01.build=J7-ISA3-BOOT23'])
        check(len(cmd.encode())<min(4096,struct.unpack_from('<I',raw,0x238)[0]),'Command line too long')
        out.parent.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(prefix='.boot23-',dir=out.parent) as t:
            stage=Path(t)/'boot';stage.mkdir();shutil.copy2(binary,stage/'bzImage')
            for n in ('initramfs.cpio.gz','vram.txt'):shutil.copy2(src/n,stage/n)
            (stage/'bootargs.txt').write_text(cmd+'\n');md=json.loads((src/'GB01.json').read_text());md['boot23']={'build':23,'kernel_sha256':sha(binary),'baseline_sha256':sha(src/'bzImage'),'config_sha256':sha(cfg),'isa':'FP lane movement + prefixed register MULX; prior FMA retained','graphics':'not deployed','module_blacklist':['acpi_cpufreq','snd_hda_core','cdrom']};(stage/'GB01.json').write_text(json.dumps(md,indent=2)+'\n');(stage/'SHA256SUMS').write_text(''.join(f'{sha(stage/n)}  {n}\n' for n in FILES));stage.rename(out)
        print('BOOT23 READY:',out,flush=True)
    except BaseException:
        shutil.copy2(backup/'isa_emu.c',isa);shutil.copy2(backup/'config',cfg)
        for n in NEW:(k/FPU/n).unlink(missing_ok=True)
        if (backup/'bzImage').exists():shutil.copy2(backup/'bzImage',binary)
        print('Restored source, config and prior bzImage. Build intermediates may remain.',flush=True);raise
if __name__=='__main__':
    try:main()
    except (OSError,ValueError,RuntimeError,subprocess.CalledProcessError) as e:raise SystemExit('ERROR: '+str(e))
