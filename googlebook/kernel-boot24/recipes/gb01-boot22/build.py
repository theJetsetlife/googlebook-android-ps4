#!/usr/bin/env python3
"""Build BOOT22 against the exact BOOT21 configuration; no device writes."""
import argparse, hashlib, json, os, re, shutil, struct, subprocess, tempfile, time
from pathlib import Path
from boot21_reference import REQUIRED, FILES, config, sha, check
ROOT=Path(__file__).resolve().parent
FPU=Path('arch/x86/kernel/fpu')
BASE={'jaguar_ext.h':'c2eef1e93c7e7fccfd408d896fccb4ecebc037dc51ce0b13fb22143450859943','jaguar_more.h':'e731838db4dd27f0994e68fbf09f860bbc574cd0aadfe5e1e888aaa1e460264b','jaguar_ops.h':'c474a8527a60990d55d6dcd3ebc41761d6e2d7376b4f88ab29f9460a86b57a95'}
NEW=('jaguar_fma.h','jaguar_fma_dispatch.h')
MARK='/* GB01 BOOT22 FMA and unhandled opcode reporting */'
def once(s,a,b):
    check(s.count(a)==1,'Unexpected source anchor: '+a);return s.replace(a,b,1)
def transform(s):
    check(MARK not in s and "jaguar_fma_dispatch.h" not in s, "BOOT22 source already patched")
    s=once(s,'#include "jaguar_ext.h"','#include "jaguar_ext.h"\n#include "jaguar_fma_dispatch.h"\n'+MARK)
    s=once(s,'\tif (jaguar_vector(&insn, regs)) { count_hit(ip, 101); return true; }','\tif (jaguar_fma(&insn, regs)) { count_hit(ip, 102); return true; }\n\tif (jaguar_vector(&insn, regs)) { count_hit(ip, 101); return true; }')
    s=once(s,'bool isa_emu_handle_ud(struct pt_regs *regs)\n{','static bool jaguar_handle_ud_inner(struct pt_regs *regs)\n{')
    return s+'''
/* Report only declined user-mode instructions; retain normal SIGILL handling. */
bool isa_emu_handle_ud(struct pt_regs *regs)
{
 unsigned char raw[MAX_INSN_SIZE];
 int n;
 if (jaguar_handle_ud_inner(regs)) return true;
 if (!isa_emu_enabled || !user_64bit_mode(regs) ||
     boot_cpu_data.x86_vendor != X86_VENDOR_AMD || boot_cpu_data.x86 != 0x16)
  return false;
 n = insn_fetch_from_user(regs, raw);
 if (n > 0 && n <= MAX_INSN_SIZE)
  pr_warn_ratelimited("jaguar_isa: unhandled comm=%s pid=%d ip=%#lx bytes=%*phN\\n",
                      current->comm, current->pid, regs->ip, n, raw);
 return false;
}
'''
def read_boot(src):
    manifest={n.strip():h for h,n in (x.split(maxsplit=1) for x in (src/'SHA256SUMS').read_text().splitlines())}
    for n in FILES:check(manifest.get(n)==sha(src/n),'BOOT21 checksum mismatch: '+n)
    args=(src/'bootargs.txt').read_text().split();check('gb01.build=J7-ISA3-BOOT21' in args and 'jaguar_isa=1' in args,'Expected BOOT21 boot set')
    return args

def embedded(root,kernel,where):
    where.write_bytes(subprocess.check_output([root/'scripts/extract-ikconfig',kernel],cwd=root));return config(where)
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--kernel',type=Path,required=True);p.add_argument('--boot',type=Path,required=True);p.add_argument('--out',type=Path,required=True);p.add_argument('--jobs',type=int,default=os.cpu_count() or 1);p.add_argument('--check-only',action='store_true');a=p.parse_args()
    k=a.kernel.resolve();src=a.boot.resolve();out=a.out.resolve();args=read_boot(src);check(a.jobs>0 and not out.exists(),'Choose new output and positive job count')
    for n,h in BASE.items():check(sha(k/FPU/n)==h,'ISA3 header changed: '+n)
    isa=k/FPU/'isa_emu.c';original=isa.read_text();changed=transform(original);check(all(not (k/FPU/n).exists() for n in NEW),'Existing BOOT22 headers; restore backup before retry')
    cfg=k/'.config';orig=config(cfg);binary=k/'arch/x86/boot/bzImage'
    with tempfile.TemporaryDirectory() as t:
        check(embedded(k,src/'bzImage',Path(t)/'config')==orig,'Local .config differs from BOOT21 embedded config')
    mandatory=set(REQUIRED)|{'PS4_CPUFREQ','SND_HDA_CORE','CDROM','BLK_DEV_SR','DRM_FBDEV_EMULATION'}
    check(all(orig.get(s)=='y' for s in mandatory),'Missing required built-in: '+str(sorted(s for s in mandatory if orig.get(s)!='y')))
    check(not any(x.startswith('module_blacklist=') for x in args),'Existing blacklist needs manual review')
    if a.check_only:print('BOOT21 hashes, config and source anchors verified; no changes');return
    backup=k/('.gb01-boot22-backup-'+str(time.time_ns()));backup.mkdir();shutil.copy2(isa,backup/'isa_emu.c');shutil.copy2(cfg,backup/'config')
    if binary.is_file():shutil.copy2(binary,backup/'bzImage')
    print('Backup:',backup,flush=True)
    try:
        for n in NEW:shutil.copy2(ROOT/n,k/FPU/n)
        isa.write_text(changed)
        subprocess.run(['make','LLVM=1',f'-j{a.jobs}','KBUILD_BUILD_VERSION=22','bzImage'],cwd=k,check=True)
        check(embedded(k,binary,backup/'built.config')==orig,'Unexpected kernel config regression')
        check(sha(binary)!=sha(src/'bzImage'),'Kernel unchanged')
        raw=binary.read_bytes();check(0x264<=len(raw)<=128*1024*1024 and raw[0x1fe:0x200]==b'\x55\xaa' and raw[0x202:0x206]==b'HdrS' and raw[0x236]&1,'Invalid bzImage')
        # Explicitly reject only the observed incompatible vendor modules with built-in equivalents.
        cmd=' '.join([x for x in args if not x.startswith('gb01.build=')]+['gb01.build=J7-ISA3-BOOT22','module_blacklist=acpi_cpufreq,snd_hda_core,cdrom'])
        check(len(cmd.encode())<min(4096,struct.unpack_from('<I',raw,0x238)[0]),'Command line too long')
        out.parent.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(prefix='.boot22-',dir=out.parent) as t:
            stage=Path(t)/'boot';stage.mkdir();shutil.copy2(binary,stage/'bzImage')
            for n in ('initramfs.cpio.gz','vram.txt'):shutil.copy2(src/n,stage/n)
            (stage/'bootargs.txt').write_text(cmd+'\n');md=json.loads((src/'GB01.json').read_text());md['boot22']={'build':22,'kernel_sha256':sha(binary),'baseline_sha256':sha(src/'bzImage'),'config_sha256':sha(cfg),'fma':'finite normal/zero subset','graphics':'not deployed','module_blacklist':['acpi_cpufreq','snd_hda_core','cdrom']};(stage/'GB01.json').write_text(json.dumps(md,indent=2)+'\n');(stage/'SHA256SUMS').write_text(''.join(f'{sha(stage/n)}  {n}\n' for n in FILES));stage.rename(out)
        print('BOOT22 READY:',out,flush=True)
    except BaseException:
        shutil.copy2(backup/'isa_emu.c',isa);shutil.copy2(backup/'config',cfg)
        for n in NEW:(k/FPU/n).unlink(missing_ok=True)
        if (backup/'bzImage').exists():shutil.copy2(backup/'bzImage',binary)
        print('Restored source, config and prior bzImage. Build intermediates may remain.',flush=True);raise
if __name__=='__main__':
    try:main()
    except (OSError,ValueError,RuntimeError,subprocess.CalledProcessError) as e:raise SystemExit('ERROR: '+str(e))
