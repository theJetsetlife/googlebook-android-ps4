#!/usr/bin/env python3
"""Jaguar ISA compatibility v1: opt-in, user-mode only #UD emulation for ACK x86_64.
Downloads six upstream GPL-2.0 files at a pinned commit, verifies Git blob SHA1,
then integrates the reviewed interface plus local BMI and AVX2 extensions.
No firmware, disk image, bootloader or PS4 storage writes. Use a separate kernel build.
"""
import argparse, hashlib, pathlib, re, shutil, subprocess, sys, urllib.request, tempfile, json
ROOT=pathlib.Path(__file__).resolve().parent
COMMIT='59c7c309ed28dd03a4a1aa3947645f4ef2891cb7'
BASE=f'https://raw.githubusercontent.com/linuxkid473/gbos-x86/{COMMIT}/kernel/isa_emu_patch/'
BLOBS={'isa_emu.c':'21c9d17243a19d4c9637e9369dd0f00c69f35641','isa_emu.h':'9ce97e944aa932aa76fc3f9601c1447bf44f85d6','isa_emu_core.c':'ce7a867aa532231bc89dcef1a05d82c7617c2662','isa_emu_core.h':'536119642bdc348278560ffa176628ef1fdb8eb6','core_tail.c':'c699b73cfcbb68bc7a6a3e0a2f2f9ea43983bd23','xstate_tail.c':'7a278adef5e9badc20a7a9f978c0c0e181471777'}
def require(v,m):
    if not v: raise ValueError(m)
def once(s,a,b):
    require(s.count(a)==1,'Expected one source anchor: '+a[:150]); return s.replace(a,b,1)
def download(name,cache):
    p=cache/name
    if not p.is_file():
        with urllib.request.urlopen(BASE+name,timeout=30) as r: data=r.read(1024*1024)
        require(hashlib.sha1(f'blob {len(data)}\0'.encode()+data).hexdigest()==BLOBS[name],f'Upstream blob mismatch: {name}')
        p.write_bytes(data)
    data=p.read_bytes();require(hashlib.sha1(f'blob {len(data)}\0'.encode()+data).hexdigest()==BLOBS[name],f'Cached blob mismatch: {name}')
    return data.decode()
def main():
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--kernel',required=True,type=pathlib.Path);ap.add_argument('--cache',type=pathlib.Path,default=ROOT/'upstream');ap.add_argument('--check-only',action='store_true');a=ap.parse_args();k=a.kernel.resolve();f='arch/x86/kernel/fpu/';trap='arch/x86/kernel/traps.c'
    originals={p:(k/p).read_text() for p in (trap,f+'Makefile',f+'core.c',f+'xstate.c')}
    require('VERSION = 6\n' in (k/'Makefile').read_text() and 'PATCHLEVEL = 18\n' in (k/'Makefile').read_text(),'Expected ACK 6.18 source')
    config=k/'.config';require(config.is_file() and 'CONFIG_X86_64=y' in config.read_text(),'Expected configured x86_64 kernel source')
    require(all('isa_emu_handle_ud' not in x and 'fpu_emu_begin' not in x and 'isa_emu.o' not in x and 'xstate_addr_for_write' not in x for x in originals.values()),'Existing emulator integration detected; use pristine #17 sources or review manually')
    a.cache.mkdir(parents=True,exist_ok=True);up={n:download(n,a.cache) for n in BLOBS}
    s=up['isa_emu.c']
    s=once(s,'#include <asm/ptrace.h>','#include <asm/ptrace.h>\n#include <asm/processor.h>\n#include <asm/cpufeature.h>')
    s=once(s,'static bool isa_emu_enabled __ro_after_init = true;','static bool isa_emu_enabled __ro_after_init;')
    s=once(s,'isa_emu_enabled = false;','isa_emu_enabled = s && !strcmp(s, "1");')
    s=once(s,'__setup("noisaemu", isa_emu_setup);','__setup("jaguar_isa=", isa_emu_setup);')
    s=once(s,'\tisa_emu_core_init();','\tif (isa_emu_enabled) {\n\t\tisa_emu_core_init();\n\t\tpr_info("jaguar_isa: v1 requested (AMD family 16h, userspace only)\\n");\n\t}')
    s=once(s,'/* ---- profile: which (file, offset) traps most ---- */','#include "jaguar_ext.h"\n\n/* ---- profile: which (file, offset) traps most ---- */')
    # Avoid per-fault pathname lookups and global profiling spinlocks.
    lo=s.index('/* ---- profile: which (file, offset) traps most ---- */');hi=s.index('bool isa_emu_handle_ud(',lo)
    s=s[:lo]+'''/* Keep statistics bounded, with no mmap_lock or allocation on the hot path. */
static void count_hit(unsigned long ip, int kind)
{
 static atomic64_t total;
 long n=atomic64_inc_return(&total);
 if(n<=8 || !(n & 0xfffff))
  pr_info("jaguar_isa: total=%ld kind=%d comm=%s ip=%#lx\\n",n,kind,current->comm,ip);
}

'''+s[hi:]
    s=once(s,'if (!isa_emu_enabled || !user_mode(regs))','if (!isa_emu_enabled || !user_64bit_mode(regs) ||\n\t    boot_cpu_data.x86_vendor != X86_VENDOR_AMD || boot_cpu_data.x86 != 0x16 ||\n\t    !boot_cpu_has(X86_FEATURE_AVX) || !boot_cpu_has(X86_FEATURE_XSAVE))')
    s=once(s,'\tkind = try_adx(&insn, regs);','\tif (!insn.length || insn.length > nbuf || insn.modrm.nbytes != 1)\n\t\treturn false;\n\tif (jaguar_bmi(&insn, regs)) { count_hit(ip, 100); return true; }\n\tif (jaguar_vector(&insn, regs)) { count_hit(ip, 101); return true; }\n\tkind = try_adx(&insn, regs);')
    # Conservative fallback: no unexpected prefixes for VEX, SHA mandatory-prefix checks.
    s=once(s,'if (vp[0] != 0xc4 && vp[0] != 0xc5)','if (insn->prefixes.nbytes || (vp[0] != 0xc4 && vp[0] != 0xc5))')
    s=once(s,'w = !!X86_VEX_W(vp[2]);\n\t\tl = !!X86_VEX_L(vp[2]);\n\t\tvv = (~X86_VEX_V(vp[2])) & 0xf;','w = insn->vex_prefix.nbytes == 3 && !!X86_VEX_W(vp[2]);\n\t\tl = !!X86_VEX_L(vp[insn->vex_prefix.nbytes - 1]);\n\t\tvv = (~X86_VEX_V(vp[insn->vex_prefix.nbytes - 1])) & 0xf;')
    s=once(s,'\t\tswitch (opc) {\n\t\tcase 0xc8:', '\t\tif (opc >= 0xc8 && opc <= 0xcd && pp != 0) return false;\n\t\tswitch (opc) {\n\t\tcase 0xc8:')
    # Reject ambiguous/unimplemented legacy prefixes rather than emulate illegal instructions.
    changes={f+'isa_emu.c':s,f+'isa_emu.h':up['isa_emu.h'],f+'isa_emu_core.c':up['isa_emu_core.c'],f+'isa_emu_core.h':up['isa_emu_core.h'],f+'jaguar_ext.h':(ROOT/'jaguar_ext.h').read_text(),f+'jaguar_ops.h':(ROOT/'jaguar_ops.h').read_text(),f+'core.c':originals[f+'core.c']+'\n'+up['core_tail.c'],f+'xstate.c':originals[f+'xstate.c']+'\n'+up['xstate_tail.c']}
    # kbuild conditional: x86-64 only.
    changes[f+'Makefile']=originals[f+'Makefile']+'\nobj-$(CONFIG_X86_64) += isa_emu.o isa_emu_core.o\n'
    t=originals[trap];anchor='\tdo_error_trap(regs, 0, "invalid opcode", X86_TRAP_UD, SIGILL,'
    require(t.count(anchor)==1,'ACK invalid-opcode handler differs; refusing to guess')
    t=once(t,anchor,'''#ifdef CONFIG_X86_64
\tif (user_mode(regs)) {
\t\tbool handled;
\t\tlocal_irq_enable();
\t\thandled = isa_emu_handle_ud(regs);
\t\tlocal_irq_disable();
\t\tif (handled)
\t\t\treturn;
\t}
#endif
'''+anchor)
    t=once(t,'DEFINE_IDTENTRY(exc_overflow)','''#ifdef CONFIG_X86_64
bool isa_emu_handle_ud(struct pt_regs *regs);
#endif

DEFINE_IDTENTRY(exc_overflow)''')
    # Declaration must precede use (some kernel revisions order handlers differently).
    require(t.index('bool isa_emu_handle_ud(struct pt_regs *regs);')<t.index('handled = isa_emu_handle_ud(regs);'),'Declaration order mismatch')
    changes[trap]=t
    for p in changes:
        require((k/p).parent.is_dir(),'Missing kernel source directory: '+p)
        if p not in originals:require(not (k/p).exists(),'Refusing to overwrite: '+p)
    if a.check_only:print('Source anchors and pinned blobs verified; no source files changed.');return
    backup=k/'.jaguar-isa-v1-backup';require(not backup.exists(),'Existing backup found; refusing to overwrite')
    backup.mkdir();written=[]
    try:
        for p in originals:
            dest=backup/p;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(k/p,dest)
        for p,body in changes.items():
            dest=k/p;tmp=dest.with_name(dest.name+'.jaguar-tmp');require(not tmp.exists(),'Temporary file already exists: '+str(tmp));tmp.write_text(body);tmp.replace(dest);written.append(p)
        (backup/'manifest.json').write_text(json.dumps({'upstream':COMMIT,'original_files':list(originals),'added_files':[x for x in changes if x not in originals]},indent=2)+'\n')
    except BaseException:
        for p in written:
            if p in originals:shutil.copy2(backup/p,k/p)
            else:(k/p).unlink()
        raise
    print('Integrated Jaguar ISA v1 into',k);print('Original sources backed up to',backup);print('Enable with jaguar_isa=1; build separately from kernel #17.')
if __name__=='__main__':
    try:main()
    except (OSError,ValueError,KeyError) as e:sys.exit('ERROR: '+str(e))
