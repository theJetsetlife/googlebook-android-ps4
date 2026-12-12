#!/usr/bin/env python3
"""Stage a matched Mesa/minigbm candidate and gate ELF compatibility against the exact Ruby vendor."""
import argparse, hashlib, json, re, shutil, subprocess, tempfile, os
from pathlib import Path
def sha(p):
 with Path(p).open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def check(v,m):
 if not v:raise RuntimeError(m)
# Reviewed Ruby vendor build.prop files. 17068098 changes only the build identity and patch level; the
# graphics properties props() switches and the minigbm/GBM libraries in OLD are identical in both releases.
PROPS_BY_RELEASE={'16452207':'79d3f689f4df0deda4493f2be37436ea713b34dc14c36363e46c3de4968b96bd','17068098':'bf3ce593dac02b75169ca7ff58e217bd877f0fb837f967215678732fc921bc29'}
PROP_HASHES=set(PROPS_BY_RELEASE.values())
OLD={'lib64/libminigbm_gralloc.so':'d48536951fd0e9643e71a5c8843e90833ce3e212e182782185470e2fbbfad673','lib64/libgbm.so':'64a0f2537a5917822cb3f538dc74229e7ccf4ca45a30265bb97f742678ba294e'}
REQUIRED={'libEGL_mesa.so','libGLESv1_CM_mesa.so','libGLESv2_mesa.so','libgallium_dri.so','libgbm_mesa.so'}
PROPS={'ro.hardware.egl':('angle','mesa'),'ro.gfx.angle.supported':('true','false'),'ro.hwui.use_vulkan':('true','false'),'debug.renderengine.vulkan':('true','false'),'debug.renderengine.backend':('','skiaglthreaded'),'debug.renderengine.graphite_desktop_optin':('true','false'),'debug.sf.renderengine_gpu_stats':('true','false'),'vendor.hwc.drm.enable_color_pipeline':('true','false'),'vendor.hwc.drm.persistent_hdr':('true','false'),'vendor.hwc.use_log_gamma_lut':('true','false'),'ro.hardware.vulkan':('intel','radeon')}
ADD={'ro.vendor.hwc.use_overlay_planes':'false','debug.minigbm.amdgpu.linear_only':'true','ro.hardware.hwcomposer':'drm'}
CAM={'etc/init/android.hardware.camera.provider-usb-service.android-desktop.rc':'3cfc3394d1f75f4d265df6613c9a850354988b6f8fa57544f896f9842f92a67b','etc/init/android.hardware.camera.provider@2.7-service-legacy-wrapper.rc':'fb041317f51b974db84976c4adec9fd264063de6a097c386d80936bb75fd47f6'}
SYSTEM={'libc.so','libm.so','libdl.so','liblog.so','libc++.so','libandroid.so','libnativewindow.so','libsync.so','libz.so','libbinder_ndk.so','libvndksupport.so','libhardware.so','libbase.so','libutils.so','libui.so','libhidlbase.so','libcutils.so','libdmabufheap.so'}
def props(s,vulkan='radeon'):
 p=dict(PROPS);p['ro.hardware.vulkan']=('intel',vulkan)
 for k,(a,b) in p.items():
  pat=r'^'+re.escape(k)+r'=(.*)$';m=re.findall(pat,s,re.M);check(m==[a],f'Unexpected property {k}: {m}');s=re.sub(pat,lambda _:k+'='+b,s,flags=re.M)
 for k,v in ADD.items():check(not re.search(r'^'+re.escape(k)+'=',s,re.M),'Unexpected duplicate '+k);s+='\n'+k+'='+v
 # Remove forced HDR/color mode only when stock exact property present.
 s,n=re.subn(r'^vendor\.hwc\.drm\.force_color_mode=13\s*$', '# BOOT25: use display default color mode',s,flags=re.M);check(n==1,'Unexpected HWC force_color_mode')
 return s.rstrip()+'\n'
def camera(s):
 lines=s.splitlines(keepends=True);idx=[i for i,l in enumerate(lines) if l.startswith('service ')];check(len(idx)==1,'Expected one camera service');check(not any(l.strip()=='disabled' for l in lines),'Camera already disabled');lines.insert(idx[0]+1,'    disabled\n');return ''.join(lines)
def readelf(p,*args):return subprocess.check_output(['readelf',*args,str(p)],text=True,stderr=subprocess.DEVNULL)
def dyn(p):
 s=readelf(p,'-dW');return set(re.findall(r'\(NEEDED\).*?\[(.*?)\]',s)),re.findall(r'\(SONAME\).*?\[(.*?)\]',s)
def syms(p):
 ex=set();un=set()
 for l in readelf(p,'--dyn-syms','--wide').splitlines():
  a=l.split()
  if len(a)>=8 and a[0].endswith(':') and a[4] in ('GLOBAL','WEAK','UNIQUE') and a[5] in ('DEFAULT','PROTECTED'):
   name=a[7].split('@')[0];(un if a[6]=='UND' else ex).add(name)
 return ex,un
def validate_elf(p):
 h=readelf(p,'-h');d=readelf(p,'-dW');v=readelf(p,'-VW');check('ELF64' in h and 'Advanced Micro Devices X86-64' in h and 'DYN' in h,'Not x86-64 shared ELF: '+str(p));check('TEXTREL' not in d,'Text relocations: '+str(p));check(not re.search(r'GLIBC_[0-9]|GLIBCXX_|libc\.so\.6|libstdc\+\+\.so\.6|ld-linux-x86-64',d+v),'Host glibc ELF: '+str(p));deps,son=dyn(p);check('libc.so' in deps,'No Android libc NEEDED: '+str(p));return deps,son

def vendor_elfs(v):
 for root in ('bin','lib64'):
  for p in (v/root).rglob('*'):
   if p.is_symlink() or not p.is_file():continue
   with p.open('rb') as f:
    if f.read(4)==b'\x7fELF':yield p

def _stage_normalized(v,mini,mesa,out,backend,provenance):
 v=v.resolve();out=out.resolve();check(not out.exists(),'Candidate exists');check(not any(out.is_relative_to(p.resolve()) for p in (v,mini,mesa)),'Output inside input');check(sha(v/'build.prop') in PROP_HASHES,'Wrong Ruby build.prop');check(all(sha(v/n)==h for n,h in OLD.items()),'Wrong stock minigbm library')
 files={n:mini/Path(n).name for n in OLD}
 # Mesa Android install uses vendor/lib64/egl and hw; use exact actual paths, not desktop distro layouts.
 for p in sorted((mesa/'lib64').rglob('*')):
  if not p.is_file():continue
  n=p.name
  if n in REQUIRED or re.fullmatch(r'lib(?:EGL_mesa|GLESv1_CM_mesa|GLESv2_mesa|gallium_dri|gbm_mesa)\.so(?:\.\d+)+',n) or n in ('dri_gbm.so','vulkan.radeon.so','vulkan.radv.so') or re.fullmatch(r'vulkan\.(?:radeon|radv)\.so(?:\.\d+)+',n):
   files[str(p.relative_to(mesa))]=p
 names={Path(n).name for n in files};check(REQUIRED<=names,'Missing Mesa artifacts: '+str(REQUIRED-names));vk=[n for n in files if Path(n).name in ('vulkan.radeon.so','vulkan.radv.so')];check(len(vk)==1 and vk[0].startswith('lib64/hw/'),'Missing or ambiguous Android RADV HAL')
 vk_name=Path(vk[0]).name.split('.')[1]
 for n in ('libEGL_mesa.so','libGLESv1_CM_mesa.so','libGLESv2_mesa.so'):check('lib64/egl/'+n in files,'Wrong EGL path '+n)
 if (mesa/'etc/libdrm/amdgpu.ids').is_file():files['etc/libdrm/amdgpu.ids']=mesa/'etc/libdrm/amdgpu.ids'
 check(all(p.is_file() for p in files.values()),'Missing minigbm output')
 check(b'amdgpu\0' in files['lib64/libminigbm_gralloc.so'].read_bytes(),'AMDGPU backend absent')
 report={};available=SYSTEM|names|{p.name for p in (v/'lib64').rglob('*.so') if p.is_file()}
 for n,p in files.items():
  if n.startswith('lib64/'):
   deps,son=validate_elf(p);check(not deps-available,'Unknown dependencies for '+n+': '+str(deps-available));check(not deps&{'libdrm_amdgpu.so','libdrm_amdgpu.so.1','libelf.so','libelf.so.1','libstdc++.so'},'Unexpected non-private target dependency: '+n)
   if n in OLD:check(son==dyn(v/n)[1],'SONAME changed '+n)
   report[n]={'sha256':sha(p),'needed':sorted(deps),'soname':son}
  else:report[n]={'sha256':sha(p)}
 # Every vendor consumer, including camera/codecs; symbol-name check is not proof of C++ layout ABI.
 exports={n:syms(v/n)[0] for n in OLD};new={n:syms(files[n])[0] for n in OLD};used={n:set() for n in OLD};consumers={n:[] for n in OLD}
 for p in vendor_elfs(v):
  try:d,_=dyn(p)
  except subprocess.CalledProcessError:continue
  targets=[n for n in OLD if Path(n).name in d]
  if not targets:continue
  _,u=syms(p)
  for n in targets:used[n]|=exports[n]&u;consumers[n].append(str(p.relative_to(v)))
 for n in OLD:check(not used[n]-new[n],f'{n} missing stock consumer symbols: {sorted(used[n]-new[n])}')
 check(any('allocator-service.minigbm' in x for x in consumers['lib64/libminigbm_gralloc.so']),'Allocator consumer was not checked');check(any('mapper.minigbm.so' in x for x in consumers['lib64/libminigbm_gralloc.so']),'Mapper consumer was not checked')
 out.parent.mkdir(parents=True,exist_ok=True)
 with tempfile.TemporaryDirectory(prefix='.gb25-stage-',dir=out.parent) as t:
  stage=Path(t)/'candidate';stage.mkdir()
  for n,p in files.items():dest=stage/n;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(p,dest,follow_symlinks=True);dest.chmod(0o644)
  (stage/'build.prop').write_text(props((v/'build.prop').read_text(),vk_name));report['build.prop']={'sha256':sha(stage/'build.prop')}
  (stage/'manifest.json').write_text(json.dumps({'format':'GB01-BOOT25','backend':backend,'stock':OLD,'files':report,'consumer_counts':{n:len(consumers[n]) for n in OLD},'consumer_symbols':{n:len(used[n]) for n in OLD},'consumers':consumers,'provenance':provenance,'limitations':'ELF symbols/dependency names only; C++ layout, linker namespace, SELinux, GPU rendering and desktop not validated.'},indent=2)+'\n');stage.rename(out)
 print('GRAPHICS CANDIDATE:',out)
# Meson android-stub builds can install the Android implementations under ordinary
# Mesa library names. Normalize only the known paths, never the original install.
EGL_NAMES=('libEGL_mesa.so','libGLESv1_CM_mesa.so','libGLESv2_mesa.so')

def choose(root,paths):
 candidates=[root/n for n in paths if (root/n).is_file()]
 check(candidates,'Missing installed output: '+', '.join(paths))
 check(all(p.resolve().is_relative_to(root.resolve()) for p in candidates),'Library escapes install root')
 check(len(candidates)==1 or len({sha(p) for p in candidates})==1,'Ambiguous distinct installed libraries: '+str(candidates))
 return candidates[0]

def mesa_layout(mesa):
 mesa=mesa.resolve();mapping={}
 for n in EGL_NAMES:
  mapping['lib64/egl/'+n]=choose(mesa,['lib64/egl/'+n,'lib64/'+n])
 for n in ('libgallium_dri.so','libgbm_mesa.so'):
  mapping['lib64/'+n]=choose(mesa,['lib64/'+n,'lib64/egl/'+n])
 mapping['lib64/gbm/dri_gbm.so']=choose(mesa,['lib64/gbm/dri_gbm.so'])
 mapping['lib64/hw/vulkan.radeon.so']=choose(mesa,['lib64/hw/vulkan.radeon.so','lib64/hw/vulkan.radv.so','lib64/libvulkan_radeon.so'])
 ids=mesa/'etc/libdrm/amdgpu.ids'
 if ids.is_file():
  check(ids.resolve().is_relative_to(mesa),'amdgpu.ids escapes install root');mapping['etc/libdrm/amdgpu.ids']=ids
 return mapping

def check_hal(p):
 # hardware.h defines HAL_MODULE_INFO_SYM as HMI. Require a defined dynamic
 # object, not an undefined import or a desktop-only Vulkan ICD.
 for line in readelf(p,'--dyn-syms','--wide').splitlines():
  a=line.split()
  if len(a)>=8 and a[0].endswith(':') and a[3]=='OBJECT' and a[4] in ('GLOBAL','WEAK') and a[5] in ('DEFAULT','PROTECTED') and a[6] not in ('UND','ABS') and a[7].split('@')[0]=='HMI' and int(a[2])>0:return
 raise RuntimeError('RADV does not export Android HAL object HMI: '+str(p))

def normalize(mesa,dest):
 mapping=mesa_layout(mesa);report={}
 for n,src in mapping.items():
  dst=dest/n;dst.parent.mkdir(parents=True,exist_ok=True)
  if n.startswith('lib64/'):
   deps,son=validate_elf(src)
   if n.endswith('/vulkan.radeon.so'):check_hal(src)
   if n.startswith('lib64/egl/'):
    entry={'libEGL_mesa.so':'eglGetProcAddress','libGLESv1_CM_mesa.so':'glGetString','libGLESv2_mesa.so':'glGetString'}[dst.name]
    check(entry in syms(src)[0],'Missing EGL/GLES export '+entry+' in '+str(src))
  shutil.copy2(src,dst);dst.chmod(0o644)
  if n.endswith('/vulkan.radeon.so'):
   if son!=[dst.name]:
    check(shutil.which('patchelf'),'Install patchelf to normalize Android RADV SONAME')
    subprocess.run(['patchelf','--set-soname',dst.name,str(dst)],check=True)
   d2,s2=validate_elf(dst);check(s2==[dst.name] and d2==deps,'RADV SONAME/dependencies verification failed');check_hal(dst)
  report[n]={'source':str(src.relative_to(mesa.resolve())),'source_sha256':sha(src),'staged_sha256':sha(dst)}
  print('Normalized:',report[n]['source'],'->',n,flush=True)
 return report

def stage(v,mini,mesa,out,backend,provenance):
 v,mini,mesa,out=(Path(p).resolve() for p in (v,mini,mesa,out))
 check(backend in ('native','linear'),'Invalid backend')
 check(not out.exists(),'Candidate exists: '+str(out))
 check(not any(out.is_relative_to(p) or p.is_relative_to(out) for p in (v,mini,mesa)),'Output and inputs must be separate')
 check(sha(v/'build.prop') in PROP_HASHES,'Wrong Ruby build.prop')
 check(all(sha(v/n)==h for n,h in OLD.items()),'Wrong stock minigbm library')
 out.parent.mkdir(parents=True,exist_ok=True)
 with tempfile.TemporaryDirectory(prefix='.gb25-layout-',dir=out.parent) as td:
  normalized=Path(td)/'vendor';normalized.mkdir()
  report=normalize(mesa,normalized)
  _stage_normalized(v,mini,normalized,out,backend,{**provenance,'layout_fix':'android-hmi-soname-v1','mesa_layout':report})

def self_test():
 from unittest.mock import patch
 with tempfile.TemporaryDirectory() as td:
  root=Path(td);mesa=root/'mesa';dst=root/'normalized'
  names=[*EGL_NAMES,'libgallium_dri.so','libgbm_mesa.so','libvulkan_radeon.so','gbm/dri_gbm.so']
  for n in names:
   p=mesa/'lib64'/n;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(n.encode())
  m=mesa_layout(mesa);assert len(m)==7 and m['lib64/hw/vulkan.radeon.so'].name=='libvulkan_radeon.so';assert all('lib64/egl/'+n in m for n in EGL_NAMES)
  original={n:sha(p) for n,p in m.items()}
  # Test the actual layout logic; mock ELF tooling only (no Bionic driver here).
  def elf(p):return {'libc.so'},['vulkan.radeon.so' if p.name=='vulkan.radeon.so' else p.name]
  with patch(__name__+'.validate_elf',side_effect=elf),patch(__name__+'.syms',return_value=({'eglGetProcAddress','glGetString'},set())),patch(__name__+'.check_hal'),patch(__name__+'.shutil.which',return_value='/mock/patchelf'),patch(__name__+'.subprocess.run') as run:
   report=normalize(mesa,dst);assert len(report)==7;assert run.call_count==1;assert run.call_args.args[0][1:3]==['--set-soname','vulkan.radeon.so']
  assert all(sha(p)==original[n] for n,p in m.items());assert all((dst/n).is_file() for n in m)
  # Test HMI parser against defined and undefined dynamic symbol records.
  with patch(__name__+'.readelf',return_value='  123: 0000000000002000  248 OBJECT GLOBAL DEFAULT 21 HMI'):
   check_hal(Path('fixture'))
  with patch(__name__+'.readelf',return_value='  123: 0000000000000000  0 OBJECT GLOBAL DEFAULT UND HMI'):
   try:check_hal(Path('fixture'))
   except RuntimeError:pass
   else:raise AssertionError('Accepted undefined HMI')
  dup=mesa/'lib64/egl'/EGL_NAMES[0];dup.parent.mkdir();dup.write_bytes(b'different')
  try:mesa_layout(mesa)
  except RuntimeError:pass
  else:raise AssertionError('Accepted ambiguous EGL libraries')
  dup.unlink();(mesa/'lib64/libvulkan_radeon.so').unlink()
  try:mesa_layout(mesa)
  except RuntimeError:pass
  else:raise AssertionError('Accepted missing Vulkan library')
 print('PASS: seven-file layout, SONAME invocation, originals unchanged, HMI guard, ambiguity guard, missing-output guard (mock ELF tooling)')

if __name__=='__main__':
 p=argparse.ArgumentParser(description='Resume BOOT25 graphics staging without recompiling.')
 p.add_argument('--work',type=Path,help='Existing build workspace containing mesa-install and minigbm-build')
 p.add_argument('--vendor',type=Path);p.add_argument('--minigbm',type=Path);p.add_argument('--mesa',type=Path);p.add_argument('--out',type=Path)
 p.add_argument('--backend',choices=['native','linear'],default='native');p.add_argument('--self-test',action='store_true');a=p.parse_args()
 try:
  if a.self_test:self_test()
  else:
   check(os.geteuid()!=0,'Run as normal user, not sudo')
   check(a.vendor is not None,'--vendor is required')
   if a.work:
    a.minigbm=a.minigbm or a.work/'minigbm-build/out';a.mesa=a.mesa or a.work/'mesa-install/vendor';a.out=a.out or a.work/'candidate'
   check(all(x is not None for x in (a.minigbm,a.mesa,a.out)),'Supply --work or --minigbm, --mesa and --out')
   stage(a.vendor,a.minigbm,a.mesa,a.out,a.backend,{'external_outputs':True,'reused_completed_build':True,'runtime_verified':False})
 except (RuntimeError,OSError,ValueError,subprocess.CalledProcessError) as e:raise SystemExit('STAGING STOPPED: '+str(e))
