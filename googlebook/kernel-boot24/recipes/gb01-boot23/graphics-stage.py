#!/usr/bin/env python3
"""Stage a candidate graphics replacement set, NOT a boot image or flash operation."""
import argparse, hashlib, re, shutil, subprocess, tempfile, json
from pathlib import Path
ROOT=Path(__file__).resolve().parent
PROP_HASH='79d3f689f4df0deda4493f2be37436ea713b34dc14c36363e46c3de4968b96bd'
HAL=['lib64/libminigbm_gralloc.so','lib64/libminigbm_gralloc4_utils.so','lib64/hw/gralloc.minigbm.so','lib64/hw/mapper.minigbm.so','bin/hw/android.hardware.graphics.allocator-service.minigbm']
MESA=['lib64/egl/libEGL_mesa.so','lib64/egl/libGLESv1_CM_mesa.so','lib64/egl/libGLESv2_mesa.so','lib64/libgallium_dri.so','lib64/libgbm_mesa.so','lib64/gbm/dri_gbm.so','lib64/libdrm_amdgpu_mesa.so']
OPTIONAL=['lib64/libelf_mesa.so','etc/libdrm/amdgpu.ids']
CONSUMERS=HAL+['bin/hw/android.hardware.composer.hwc3-service.drm']
def req(v,m):
 if not v:raise RuntimeError(m)
def readelf(p,*flags):return subprocess.check_output(['readelf',*flags,str(p)],text=True)
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def dyn(p):
 s=readelf(p,'-d');return set(re.findall(r'\(NEEDED\).*?\[(.*?)\]',s)),re.findall(r'\(SONAME\).*?\[(.*?)\]',s)
def symbols(p):
 out=set();und=set()
 for l in readelf(p,'--dyn-syms','--wide').splitlines():
  a=l.split()
  if len(a)>=8 and a[0].endswith(':') and a[4] in ('GLOBAL','WEAK','UNIQUE') and a[5] in ('DEFAULT','PROTECTED'):
   name=a[7].replace('@@','@');(und if a[6]=='UND' else out).add(name)
 return out,und
def elf(p):
 h=readelf(p,'-h');v=readelf(p,'-V');d=readelf(p,'-d')
 req('ELF64' in h and 'Advanced Micro Devices X86-64' in h and ('DYN (Shared object file)' in h or 'DYN (Position-Independent Executable file)' in h),'Wrong ELF class/machine/type: '+str(p))
 req(not re.search(r'GLIBC_[0-9]|GLIBCXX_|libc\.so\.6|libstdc\+\+\.so\.6|ld-linux-x86-64',v+d),'Host glibc artifact: '+str(p))
 req('libc.so' in dyn(p)[0],'No direct Android libc dependency: '+str(p))
 return dyn(p)
def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--vendor',type=Path,required=True,help='Original extracted Ruby vendor directory');p.add_argument('--hal-vendor',type=Path,required=True,help='Vendor output from Android 17 AOSP build, patched minigbm');p.add_argument('--mesa-vendor',type=Path,required=True,help='Android Mesa vendor output');p.add_argument('--out',type=Path,required=True);a=p.parse_args();base=a.vendor.resolve();out=a.out.resolve();req(not out.exists(),'Output exists');req(sha(base/'build.prop')==PROP_HASH,'Unexpected vendor build.prop');req(all(not out.is_relative_to(x.resolve()) for x in (base,a.hal_vendor,a.mesa_vendor)),'Output must be separate from input trees')
 files={n:a.hal_vendor/n for n in HAL};files.update({n:a.mesa_vendor/n for n in MESA});files.update({n:a.mesa_vendor/n for n in OPTIONAL if (a.mesa_vendor/n).is_file()});req(all(x.is_file() for x in files.values()),'Missing artifacts: '+str([str(x) for x in files.values() if not x.is_file()]))
 # A coarse ABI gate: compare symbols imported by the retained HWC and rebuilt
 # consumers that previously resolved against the stock minigbm shared library.
 oldlib=base/HAL[0];newlib=files[HAL[0]];olddefs,_=symbols(oldlib);newdefs,_=symbols(newlib)
 def aliases(s):return s|{x.split('@')[0] for x in s}
 needed=set()
 for n in CONSUMERS[1:]:
  if (base/n).is_file():needed|=symbols(base/n)[1]&aliases(olddefs)
 req(not needed-aliases(newdefs),'Missing stock consumer exports: '+str(sorted(needed-aliases(newdefs))))
 available={x.name for x in (base/'lib64').rglob('*.so') if x.is_file()}|{Path(n).name for n in files}|{'libc.so','libm.so','libdl.so','liblog.so','libc++.so','libandroid.so','libnativewindow.so','libsync.so','libz.so','libbinder_ndk.so','libvndksupport.so'}
 report={}
 for n,f in files.items():
  if f.suffix=='.so' or n.startswith('bin/'):
   deps,son=elf(f);req(not deps-available,'Unresolved candidate dependency names for '+n+': '+str(sorted(deps-available)))
   if (base/n).is_file() and f.suffix=='.so':req(dyn(base/n)[1]==son,'SONAME mismatch: '+n)
   report[n]={'sha256':sha(f),'needed':sorted(deps),'soname':son}
  else:report[n]={'sha256':sha(f)}
 req(b'amdgpu\x00' in newlib.read_bytes(),'No exact amdgpu backend name in candidate minigbm')
 out.parent.mkdir(parents=True,exist_ok=True)
 with tempfile.TemporaryDirectory(prefix='.graphics23-',dir=out.parent) as t:
  stage=Path(t)/'candidate';stage.mkdir();shutil.copy2(base/'build.prop',stage/'build.prop');subprocess.run(['git','apply','--check',str(ROOT/'graphics-properties.patch')],cwd=stage,check=True);subprocess.run(['git','apply',str(ROOT/'graphics-properties.patch')],cwd=stage,check=True)
  for n,f in files.items():dest=stage/n;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(f,dest)
  report['build.prop']={'sha256':sha(stage/'build.prop')};(stage/'report.json').write_text(json.dumps({'files':report,'stock_consumer_exports_checked':len(needed),'limitations':'Name-level ELF checks only; no linker namespace, SELinux, VINTF, ISA or hardware validation. Intel Vulkan remains; do not use as final graphics image.'},indent=2)+'\n');stage.rename(out)
 print('GRAPHICS CANDIDATE ONLY:',out)
if __name__=='__main__':
 try:main()
 except (RuntimeError,OSError,subprocess.CalledProcessError) as e:raise SystemExit('ERROR: '+str(e))
