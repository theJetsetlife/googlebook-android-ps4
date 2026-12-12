#!/usr/bin/env python3
"""Portable GB01 PS4 Android graphics builder: Mesa 26.3.1 + AMD minigbm.
Linux x86-64 host, Python 3.11+, Ruby 16452207 vendor. No device writes.
"""
import argparse, concurrent.futures, difflib, hashlib, json, os, re, shutil, subprocess, tarfile, zipfile
from pathlib import Path
import contextlib, fcntl, platform, shlex, sys, tempfile, time

def sha(p):
 with Path(p).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def check(v,m):
 if not v:raise RuntimeError(m)

CHURRO='2bdc5371fe59f23338045805b1e02a90b1a19054'
OPENBOOK='6ad829d3f22616458fcc50a6a90b315ba2a01c36'
PS4='f9af7205f06e012e7fec5daa0d4b82469850b7e6'
ELF='219c3a368b121307f2e05593cee89b8591cc40b9'
MESA_SHA='4e4e438eac7b840a9383988cbb7c08dad8041da544b9319fc26d319fa7348961'
FLAGS='-march=btver2 -mno-avx2 -mno-fma -mno-bmi -mno-bmi2 -mno-adx -mno-sha'
DEFAULT_API=35
API37_NDK_REVISION='30.0.16248370'
PROP_SHA='79d3f689f4df0deda4493f2be37436ea713b34dc14c36363e46c3de4968b96bd'
PATCH='aosp/patches/external/minigbm/0001-ANYBOOK-amdgpu-allocate-through-Mesa-s-GBM-linear-on.patch'

def run(*args,cwd=None,env=None):
 print('+',shlex.join(list(map(str,args))),flush=True);subprocess.run(list(map(str,args)),cwd=cwd,env=env,check=True)
def output(*args):return subprocess.check_output(list(map(str,args)),text=True).strip()
def clone(url,commit,dest):
 if dest.exists():
  probe=subprocess.run(['git','-C',str(dest),'rev-parse','HEAD'],capture_output=True,text=True)
  if probe.returncode:
   quarantine(dest)
  else:
   check(Path(output('git','-C',dest,'rev-parse','--show-toplevel')).resolve()==dest.resolve(),'Cached path is not its own Git checkout: '+str(dest))
   check(probe.stdout.strip()==commit,'Wrong cached checkout: '+str(dest))
   check(not output('git','-C',dest,'status','--porcelain','--untracked-files=all'),'Modified pinned checkout: '+str(dest))
   return dest
 with tempfile.TemporaryDirectory(prefix='.checkout-',dir=dest.parent) as td:
  tmp=Path(td)/'repo';tmp.mkdir()
  run('git','init','-q',tmp);run('git','-C',tmp,'remote','add','origin',url)
  run('git','-C',tmp,'fetch','--depth=1','origin',commit)
  run('git','-C',tmp,'checkout','--detach','FETCH_HEAD')
  check(output('git','-C',tmp,'rev-parse','HEAD')==commit,'Wrong fetched commit')
  tmp.rename(dest)
 return dest

def blob(repo,ref,name,expected=None):
 b=subprocess.check_output(['git','-C',str(repo),'show',f'{ref}:{name}']);h=hashlib.sha1(f'blob {len(b)}\0'.encode()+b).hexdigest();check(not expected or h==expected,'Unexpected blob '+name);return b

def mesa_patch_bytes(name, data):
 # Git parses all hunks even with --exclude; the pinned CLC hunk is malformed.
 # The original blob is verified before filtering. Retain all GPU hunks verbatim.
 if name != 'ps4-mesa.patch':
  return data
 marker=b'diff --git a/src/compiler/clc/clc_helpers.cpp b/src/compiler/clc/clc_helpers.cpp\n'
 check(data.count(marker)==1,'Expected exactly one CLC patch section')
 start=data.index(marker)
 check(start>0 and data[start-1:start]==b'\n','Invalid CLC section boundary')
 end=data.find(b'\ndiff --git ',start+len(marker))
 return data[:start]+(data[end+1:] if end>=0 else b'')

# Mesa 26.3.1 moved GPU compiler flags out of ac_cu_info.  Rebase only
# the five affected sections; preserve the other three upstream patch sections.
# The archive and original Git blob are checked before this function is called.
VERTEX_REBASE = {
 'src/amd/common/ac_gpu_info.c': [
  ('   out->has_vtx_format_alpha_adjust_bug = info->gfx_level <= GFX8 && info->family != CHIP_STONEY;\n',
   '   out->has_vtx_format_alpha_adjust_bug = info->gfx_level <= GFX8 && info->family != CHIP_STONEY;\n'
   '   out->has_unaligned_vtx_fetch_bug = info->family == CHIP_LIVERPOOL || info->family == CHIP_GLADIUS;\n'),
  ('   fprintf(f, "    has_vtx_format_alpha_adjust_bug = %i\\n", info->compiler_info.has_vtx_format_alpha_adjust_bug);\n',
   '   fprintf(f, "    has_vtx_format_alpha_adjust_bug = %i\\n", info->compiler_info.has_vtx_format_alpha_adjust_bug);\n'
   '   fprintf(f, "    has_unaligned_vtx_fetch_bug = %i\\n", info->compiler_info.has_unaligned_vtx_fetch_bug);\n'),
 ],
 'src/amd/common/ac_gpu_info.h': [
  # Use one existing reserved bit, keeping shader-cache keys at 60 bytes and
  # preserving the positions of every other bitfield.
  ('   uint32_t has_desc_resource_level : 1;\n\n   uint32_t reserved : 2;\n',
   '   uint32_t has_desc_resource_level : 1;\n   uint32_t has_unaligned_vtx_fetch_bug : 1;\n\n   uint32_t reserved : 1;\n'),
 ],
 'src/amd/compiler/aco_ir.cpp': [
  ('   program->dev.has_point_sample_accel = options->compiler_info->has_point_sample_accel;\n',
   '   program->dev.has_point_sample_accel = options->compiler_info->has_point_sample_accel;\n'
   '   program->dev.unaligned_vtx_fetch_bug = options->compiler_info->has_unaligned_vtx_fetch_bug;\n'),
 ],
 'src/amd/compiler/aco_ir.h': [
  ('   bool has_point_sample_accel = false;\n   bool has_gfx6_mrt_export_bug = false;\n',
   '   bool has_point_sample_accel = false;\n   bool unaligned_vtx_fetch_bug = false;\n   bool has_gfx6_mrt_export_bug = false;\n'),
 ],
 'src/amd/llvm/ac_llvm_build.c': [
  ('         ac_get_safe_fetch_size(ctx->gfx_level, vtx_info, fetch_const_offset,\n',
   '         ac_get_safe_fetch_size(ctx->gfx_level, ctx->info->has_unaligned_vtx_fetch_bug, vtx_info,\n'
   '                                fetch_const_offset,\n'),
 ],
}
VERTEX_UNCHANGED = {
 'src/amd/common/ac_shader_util.c', 'src/amd/common/ac_shader_util.h',
 'src/amd/compiler/instruction_selection/aco_select_nir_intrinsics.cpp',
}

def rebase_vertex_patch(mesa, data):
 check((mesa/'VERSION').read_text().strip()=='26.3.1','Vertex rebase requires Mesa 26.3.1')
 check('STATIC_ASSERT(sizeof(struct ac_compiler_info) == 60);' in (mesa/'src/amd/common/ac_gpu_info.c').read_text(), 'Compiler cache-key layout changed')
 sections=re.split(rb'(?m)(?=^diff --git )',data)
 check(sections[0]==b'', 'Unexpected vertex patch preamble')
 result=[];seen=set()
 for section in sections[1:]:
  match=re.match(rb'diff --git a/(\S+) b/(\S+)\n',section)
  check(match is not None and match[1]==match[2], 'Unexpected vertex patch section')
  name=match[1].decode('ascii')
  check(name not in seen and name in (set(VERTEX_REBASE)|VERTEX_UNCHANGED), 'Unexpected vertex patch path: '+name)
  seen.add(name)
  if name in VERTEX_UNCHANGED:
   result.append(section);continue
  before=(mesa/name).read_text();after=before
  check('has_unaligned_vtx_fetch_bug' not in before and 'unaligned_vtx_fetch_bug' not in before,'Already modified: '+name)
  for old,new in VERTEX_REBASE[name]:
   check(after.count(old)==1,'Mesa 26.3.1 rebase anchor mismatch: '+name+' '+old.strip())
   after=after.replace(old,new,1)
  diff=''.join(difflib.unified_diff(before.splitlines(keepends=True),after.splitlines(keepends=True),fromfile='a/'+name,tofile='b/'+name))
  check(bool(diff),'Empty rebase: '+name)
  result.append(('diff --git a/'+name+' b/'+name+'\n'+diff).encode())
 check(seen==set(VERTEX_REBASE)|VERTEX_UNCHANGED,'Missing vertex patch sections')
 return b''.join(result)

def download(url,p,expected=None):
 if not p.exists():
  tmp=p.with_suffix(p.suffix+'.part');run('curl','--fail','--location','--retry','5','--retry-all-errors','--connect-timeout','30','--output',tmp,url);tmp.rename(p)
 if expected:check(sha(p)==expected,'Checksum mismatch: '+str(p))
 return p

def once(s,a,b):
 check(s.count(a)==1,'Source transform anchor changed: '+a[:100]);return s.replace(a,b,1)

def adapt_minigbm(s,mode):
 # Pinned Churro script already checks the stock C++ consumer ABI and links stock libc++.
 # Apply only the selected AMD patch, not its Intel/other-GPU patch series.
 s=once(s,'for p in "$MP"/*.patch; do patch -d "$B/minigbm" -p1 -s < "$p"; done',
        'git -C "$B/minigbm" apply --check --exclude=Android.bp "$GB01_AMD_PATCH"\ngit -C "$B/minigbm" apply --exclude=Android.bp "$GB01_AMD_PATCH"')
 s=once(s,'CFL="-O2 -fPIC','CFL="'+FLAGS+' -O2 -fPIC')
 s=once(s,'-I$SYS/include -I$SYS/include/libdrm','-I$SYS/include -I$SYS/include/libdrm -I$SYS/include/amdgpu')
 if mode=='native':
  s=once(s,'DEF="-DDRV_I915 -DDRV_XE','DEF="-DDRV_AMDGPU')
  s=once(s,'CORE="amdgpu backend_mock','CORE="amdgpu dri_gbm backend_mock')
 else:
  s=once(s,'DEF="-DDRV_I915 -DDRV_XE','DEF="')
 # A local link-time stub is used upstream only for the platform symbol sync_wait.
 # Never stage B/link, only the two resulting libraries. Fail on unresolved strong symbols.
 s=once(s,'-Wl,-soname,$so -Wl,--as-needed','-Wl,-soname,$so -Wl,--as-needed -Wl,--no-undefined')
 s=once(s,'ld libgbm.so $core "$B/gbm.o" "$B/gbm_helpers.o" "$B/minigbm_helpers.o"','ld libgbm.so $core "$B/gbm.o" "$B/gbm_helpers.o" "$B/minigbm_helpers.o" -ldmabufheap -lsync -lnativewindow')
 return s

def meson_build(meson,src,build,cross,opts,dest,jobs,env):
 if not (build/'build.ninja').exists():
  if build.exists():quarantine(build)
  run(meson,'setup',build,src,'--cross-file',cross,*opts,env=env)
 run('ninja','-C',build,'-j',jobs,env=env);run(meson,'install','-C',build,'--no-rebuild',env={**env,'DESTDIR':str(dest)})


# Reviewed Ruby vendor build.prop files. 17068098 changes only the build identity and patch level; the
# graphics properties props() switches and the minigbm/GBM libraries in OLD are identical in both releases.
PROPS_BY_RELEASE={'16452207':'79d3f689f4df0deda4493f2be37436ea713b34dc14c36363e46c3de4968b96bd','17068098':'bf3ce593dac02b75169ca7ff58e217bd877f0fb837f967215678732fc921bc29'}
PROP_HASHES=set(PROPS_BY_RELEASE.values())
OLD={'lib64/libminigbm_gralloc.so':'d48536951fd0e9643e71a5c8843e90833ce3e212e182782185470e2fbbfad673','lib64/libgbm.so':'64a0f2537a5917822cb3f538dc74229e7ccf4ca45a30265bb97f742678ba294e'}
# virgl is for QEMU virtio-gpu-gl diagnostics only; PS4 images use GALLIUM.
GALLIUM='radeonsi,softpipe'
GALLIUM_QEMU='radeonsi,softpipe,virgl'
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

def stage(v,mini,mesa,out,backend,provenance):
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


# Portable orchestration. All paths are resolved from CLI arguments; neither the
# kernel source nor the original BOOT25 package is required.
VERSION='portable-1.1'
PS4_REPO='https://github.com/theJetsetlife/googlebook-android-ps4.git'
PS4_PATCHES={'ps4-mesa.patch':'896e5203d77865e09ef8724af1cc1158096fd219',
             'ps4-vertex-fetch.patch':'9eb5e26199c368b4b3e6a6f906d67eb46f19cb5e'}
PYTHON_PACKAGES={'meson':'1.12.1','mako':'1.4.3','pyyaml':'6.0.4','ply':'3.11','packaging':'26.4','markupsafe':'3.0.4'}
TOOLS=('git','curl','ninja','pkg-config','readelf','nm','patch','unzip','tar','xz','flex','bison','gcc','g++','bash','sed','awk','grep','sort','comm','find','md5sum','cut','tail','patchelf')

def write_if_changed(path,data):
 path=Path(path)
 if path.is_file() and path.read_bytes()==data:return
 path.parent.mkdir(parents=True,exist_ok=True)
 with tempfile.NamedTemporaryFile(prefix='.'+path.name+'.',dir=path.parent,delete=False) as f:
  temp=Path(f.name);f.write(data);f.flush();os.fsync(f.fileno())
 try:temp.replace(path)
 finally:temp.unlink(missing_ok=True)

def write_json(p,data):write_if_changed(p,(json.dumps(data,sort_keys=True,indent=2)+'\n').encode())

def quarantine(p):
 check(not p.is_symlink(),'Refusing to move symlink: '+str(p))
 if p.exists():
  dst=p.with_name(p.name+'.incomplete-'+str(time.time_ns()));p.rename(dst)
  print('Preserved incomplete output:',dst,flush=True)

def output_hashes(b,paths):
 result={}
 for p in paths:
  check(p.is_file() and p.stat().st_size>0,'Missing/empty output: '+str(p))
  result[str(p.relative_to(b))]=sha(p)
 check(result,'No stage outputs')
 return result

def completed(b,name,paths):
 mark=b/(name+'.done.json')
 if not mark.is_file():return False
 check(json.loads(mark.read_text())==output_hashes(b,paths),'Cached '+name+' output changed; use a fresh work directory or move the portable build directory aside')
 print('REUSE:',name,flush=True);return True

def finish(b,name,paths):
 write_json(b/(name+'.done.json'),output_hashes(b,paths));print('DONE:',name,flush=True)

@contextlib.contextmanager
def workspace_lock(w):
 w.mkdir(parents=True,exist_ok=True)
 with (w/'.graphics-portable.lock').open('a') as lock:
  try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
  except BlockingIOError:raise RuntimeError('Another portable build is using this workspace') from None
  yield

def extract_source(archive,root,name):
 root.mkdir(parents=True,exist_ok=True);dest=root/name
 marker=dest/'.portable-source.json';digest=sha(archive)
 if marker.is_file():
  check(json.loads(marker.read_text())=={'archive':digest,'name':name},'Source archive changed: '+name)
  check((dest/'meson.build').is_file(),'Incomplete source: '+name);return dest
 if dest.exists():quarantine(dest)
 with tempfile.TemporaryDirectory(prefix='.extract-',dir=root) as td:
  t=Path(td);run('tar','-xJf',archive,'-C',t);p=t/name
  check(p.is_dir() and (p/'meson.build').is_file(),'Unexpected archive layout: '+name)
  write_json(p/'.portable-source.json',{'archive':digest,'name':name});p.rename(dest)
 return dest

def prepare_mesa(root,archive,patchdir,patches):
 check(sha(archive)==MESA_SHA,'Mesa archive checksum mismatch')
 root.mkdir(parents=True,exist_ok=True);patchdir.mkdir(parents=True,exist_ok=True);dest=root/'mesa-26.3.1';marker=dest/'.portable-patched.json'
 inputs={'archive':MESA_SHA,'ps4_commit':PS4,'patches':{n:hashlib.sha256(data).hexdigest() for n,data in patches.items()},'rebase':'26.3.1-compiler-info-v1'}
 if marker.is_file():
  m=json.loads(marker.read_text());check(m['inputs']==inputs,'Cached Mesa patch inputs changed')
  check(m['files']==output_hashes(dest,[dest/n for n in m['files']]),'Patched Mesa files changed')
  check((dest/'VERSION').read_text().strip()=='26.3.1','Wrong cached Mesa version')
  print('REUSE: patched Mesa 26.3.1',flush=True);return dest
 if dest.exists():quarantine(dest)
 with tempfile.TemporaryDirectory(prefix='.mesa-prep-',dir=root) as td:
  t=Path(td);run('tar','-xJf',archive,'-C',t);mesa=t/'mesa-26.3.1'
  check((mesa/'VERSION').read_text().strip()=='26.3.1','Wrong Mesa version')
  touched=set()
  for n in PS4_PATCHES:
   raw=patches[n];write_if_changed(patchdir/n,raw)
   data=mesa_patch_bytes(n,raw) if n=='ps4-mesa.patch' else rebase_vertex_patch(mesa,raw)
   apply_file=patchdir/(n+'.portable');write_if_changed(apply_file,data)
   run('git','apply','--check',apply_file,cwd=mesa);run('git','apply',apply_file,cwd=mesa)
   touched.update(x.decode() for x in re.findall(rb'(?m)^diff --git a/\S+ b/(\S+)\n',data))
  check(touched,'No Mesa files patched')
  write_json(mesa/'.portable-patched.json',{'inputs':inputs,'files':output_hashes(mesa,[mesa/n for n in sorted(touched)])});mesa.rename(dest)
 print('DONE: all PS4 Mesa patches applied',flush=True);return dest

def validate_vendor(v):
 check(v.is_dir(),'Vendor directory not found: '+str(v))
 try:
  check(sha(v/'build.prop') in PROP_HASHES,'Expected an unmodified, reviewed Ruby vendor build.prop')
  check(all(sha(v/n)==h for n,h in OLD.items()),'Expected original Ruby minigbm and GBM libraries')
  check((v/'bin').is_dir() and (v/'lib64').is_dir(),'Incomplete vendor tree')
  result={n:sha(v/n) for n in ['build.prop',*OLD,'lib64/libc++.so','lib64/libcutils.so','lib64/libdmabufheap.so']}
  # Check the readable consumer files now, rather than after a long build.
  for p in vendor_elfs(v):pass
  return result
 except PermissionError as e:
  raise RuntimeError(f'Vendor not readable as normal user: {e.filename}. Use a separate user-owned build copy; do not chmod/chown vendor-stock.') from e

def ndk_ready(p,api_level=DEFAULT_API):
 tc=p/'toolchains/llvm/prebuilt/linux-x86_64/bin'
 props=p/'source.properties'
 if not props.is_file():return False
 revision=re.search(r'^Pkg\.Revision\s*=\s*(\S+)\s*$',props.read_text(),re.M)
 if api_level==37 and (not revision or revision[1]!=API37_NDK_REVISION):return False
 sysroot=p/'toolchains/llvm/prebuilt/linux-x86_64/sysroot/usr/lib/x86_64-linux-android'/str(api_level)
 if not sysroot.is_dir():return False
 if api_level==37:
  meta=p/'meta/platforms.json'
  try:
   if int(json.loads(meta.read_text()).get('max',0))<api_level:return False
  except (OSError,ValueError,TypeError):return False
 names=(f'x86_64-linux-android{api_level}-clang',f'x86_64-linux-android{api_level}-clang++','llvm-ar','llvm-objcopy','llvm-strip')
 return all(os.access(tc/n,os.X_OK) for n in names)

def get_ndk(w,cache,explicit,api_level=DEFAULT_API):
 if api_level==37:check(explicit is not None,'API 37 requires an explicitly supplied, verified NDK r30 path')
 ndk=explicit.resolve() if explicit else w/'android-ndk-r28c'
 if ndk_ready(ndk,api_level):return ndk
 if api_level==37:check(False,f'Supplied NDK must be r30 {API37_NDK_REVISION} and include the API 37 x86-64 wrapper and sysroot')
 check(not explicit,'Supplied NDK does not contain the Linux API35 x86-64 toolchain')
 if ndk.exists():quarantine(ndk)
 z=download('https://dl.google.com/android/repository/android-ndk-r28c-linux.zip',cache/'android-ndk-r28c-linux.zip')
 with tempfile.TemporaryDirectory(prefix='.ndk-',dir=w) as td:
  t=Path(td);run('unzip','-q',z,'-d',t);p=t/'android-ndk-r28c';check(ndk_ready(p,api_level),'Incomplete NDK download');p.rename(ndk)
 return ndk

def get_venv(w):
 v=w/'venv';python=v/'bin/python3'
 if not python.is_file():
  if v.exists():quarantine(v)
  run(sys.executable,'-m','venv',v)
 probe='import importlib.metadata as m, json; print(json.dumps({d.metadata["Name"].lower():d.version for d in m.distributions()}))'
 installed=json.loads(output(python,'-c',probe))
 if any(installed.get(n)!=ver for n,ver in PYTHON_PACKAGES.items()):
  run(python,'-m','pip','install','--disable-pip-version-check',*[f'{n}=={ver}' for n,ver in PYTHON_PACKAGES.items()])
 check((v/'bin/meson').is_file(),'Meson missing from Python environment')
 check(output(v/'bin/meson','--version')==PYTHON_PACKAGES['meson'],'Meson environment is stale or relocated; recreate the venv');return v

def verify_candidate(out,key):
 m=json.loads((out/'manifest.json').read_text())
 check(m.get('format')=='GB01-BOOT25' and m.get('stock')==OLD and m.get('provenance',{}).get('portable_key')==key,'Existing candidate belongs to different build; use --out with a new directory')
 files=m.get('files',{});check({'build.prop',*OLD}<=set(files),'Candidate manifest incomplete')
 for n,h in files.items():
  p=out/n;check(p.resolve().is_relative_to(out) and p.is_file() and sha(p)==h['sha256'],'Candidate file changed: '+n)
 print('GRAPHICS CANDIDATE (verified existing):',out,flush=True)

def main():
 p=argparse.ArgumentParser(description=__doc__)
 p.add_argument('--work',type=Path,default=Path.home()/'GB01/graphics-build',help='Download cache and build workspace; existing BOOT25 build directory supported')
 p.add_argument('--vendor',type=Path,help='Readable, original Ruby vendor tree (a release in PROPS_BY_RELEASE) (required for build)')
 p.add_argument('--out',type=Path,help='Candidate directory; default WORK/candidate')
 p.add_argument('--api-level',type=int,choices=(35,37),default=DEFAULT_API,help='Android platform API; default 35 preserves the historical build profile; API 37 requires explicit NDK r30')
 p.add_argument('--ndk',type=Path,help='Existing NDK supporting the selected API; API 37 requires r30 30.0.16248370')
 p.add_argument('--ps4-repo',type=Path,help='Optional existing PS4 Git repo containing pinned commit; otherwise fetch automatically')
 p.add_argument('--jobs',type=int,default=2)
 p.add_argument('--backend',choices=['native','linear'],default='native',help='Native AMDGPU/GBM is default; linear alternative remains experimental')
 p.add_argument('--qemu-virgl',action='store_true',help='QEMU-only variant: also build the Gallium virgl driver for virtio-gpu-gl test runs; never install on PS4')
 p.add_argument('--prepare-only',action='store_true',help='Fetch pinned sources and apply both Mesa patches, no compiler build')
 p.add_argument('--self-test',action='store_true',help='Run local regression fixtures, no downloads')
 a=p.parse_args()
 if a.self_test:self_test();return
 check(sys.version_info>=(3,11),'Python 3.11+ required')
 check(platform.system()=='Linux' and platform.machine() in ('x86_64','amd64'),'Linux x86-64 host required by pinned Android NDK and AIDL tools')
 check(os.geteuid()!=0,'Run as normal user, not sudo')
 check(1<=a.jobs<=64,'Jobs must be between 1 and 64')
 w=a.work.expanduser().resolve()
 out=a.out.expanduser().resolve() if a.out else w/('candidate' if a.api_level==DEFAULT_API else f'candidate-api{a.api_level}')
 if a.api_level==37:
  check(a.ndk is not None,'API 37 requires --ndk pointing to the verified r30 installation')
  check(ndk_ready(a.ndk.expanduser().resolve(),37),'API 37 requires NDK r30 30.0.16248370 with API 37 x86-64 wrapper and sysroot')
 check(a.vendor is not None or a.prepare_only,'--vendor is required for a complete build')
 v=a.vendor.expanduser().resolve() if a.vendor else None
 if v:
  check(not w.is_relative_to(v) and not v.is_relative_to(w),'Workspace and vendor must be separate directories')
  check(not out.is_relative_to(v) and not v.is_relative_to(out),'Candidate and vendor must be separate directories')
  validate_vendor(v)
 check(not w.is_relative_to(out),'Candidate cannot contain workspace')
 check(not any(c.isspace() or c in "'\"\\" for x in (w,v,a.ndk,out) if x is not None for c in str(x)), 'Upstream minigbm requires paths without whitespace, quotes or backslashes')
 missing=[t for t in (('git','curl','tar','xz') if a.prepare_only else TOOLS) if not shutil.which(t)]
 check(not missing,'Missing host tools: '+', '.join(missing))
 with workspace_lock(w):build(a,w,v,out)

def build(a,w,v,out):
 cache=w/'downloads';cache.mkdir(exist_ok=True);src=w/'sources';src.mkdir(exist_ok=True)
 profile='portable-v1' if a.api_level==DEFAULT_API else f'portable-v1-api{a.api_level}'
 if a.qemu_virgl:profile+='-qemu-virgl'
 b=w/profile/a.backend;b.mkdir(parents=True,exist_ok=True)
 # Resolve and verify both PS4 patches before any expensive compilation.
 repo=a.ps4_repo.expanduser().resolve() if a.ps4_repo else clone(PS4_REPO,PS4,src/'ps4-patches')
 patches={n:blob(repo,PS4,'mesa/experimental/'+n,h) for n,h in PS4_PATCHES.items()}
 ma=download('https://archive.mesa3d.org/mesa-26.3.1.tar.xz',cache/'mesa-26.3.1.tar.xz',MESA_SHA)
 mesa=prepare_mesa(b/'sources',ma,b/'patches',patches)
 if a.prepare_only:
  print('PREPARED:',mesa,flush=True);return
 vendor_hashes=validate_vendor(v)
 churro=clone('https://github.com/alesimula/project-churro.git',CHURRO,src/'churro');ob=clone('https://github.com/Mhsbrian/OpenBook.git',OPENBOOK,src/'openbook')
 elf=clone('https://android.googlesource.com/platform/external/elfutils',ELF,src/'elfutils')
 script=adapt_minigbm(blob(churro,CHURRO,'gfx/build-minigbm.sh','b990121643f7665cf64aa2198d94760ce5a4248f').decode(),a.backend)
 amd_patch=blob(ob,OPENBOOK,PATCH) if a.backend=='native' else blob(churro,CHURRO,'gfx/minigbm-patches/api37/amdgpu-linear.patch','b70f948d3060ae655287c5307e1ed59d13da4b19')
 ndk=get_ndk(w,cache,a.ndk.expanduser() if a.ndk else None,a.api_level)
 tc=ndk/'toolchains/llvm/prebuilt/linux-x86_64/bin';cc=tc/f'x86_64-linux-android{a.api_level}-clang';cxx=tc/f'x86_64-linux-android{a.api_level}-clang++'
 venv=get_venv(w);meson=venv/'bin/meson'
 arc=download('https://dri.freedesktop.org/libdrm/libdrm-2.4.133.tar.xz',cache/'libdrm-2.4.133.tar.xz')
 cfg={'builder':VERSION,'script_sha256':sha(Path(__file__).resolve()),'staging_sha256':sha(Path(__file__).with_name('stage_graphics.py')),'work':str(b),'vendor':str(v),'vendor_hashes':vendor_hashes,'ndk':str(ndk),'ndk_properties':(ndk/'source.properties').read_text(),'compiler':output(cc,'--version'),'mesa':MESA_SHA,'libdrm':sha(arc),'ps4':PS4,'churro':CHURRO,'openbook':OPENBOOK,'elfutils':ELF,'backend':a.backend,'flags':FLAGS,'python_packages':PYTHON_PACKAGES,'amd_patch':hashlib.sha256(amd_patch).hexdigest()}
 if a.api_level!=DEFAULT_API:cfg['api_level']=a.api_level
 if a.qemu_virgl:cfg['gallium_drivers']=GALLIUM_QEMU
 key=hashlib.sha256(json.dumps(cfg,sort_keys=True).encode()).hexdigest()
 state=b/'build-inputs.json'
 if state.is_file():check(json.loads(state.read_text())==cfg,'Build inputs changed. Move '+str(b)+' aside or use a new workspace; download caches can remain.')
 else:write_json(state,cfg)
 if out.exists():verify_candidate(out,key);return
 check(not out.is_relative_to(b) and not out.is_relative_to(src) and not out.is_relative_to(cache),'Candidate cannot be inside internal build/source/cache directories')
 env={**os.environ,'PATH':str(venv/'bin')+':'+os.environ['PATH'],'PKG_CONFIG_PATH':'','CFLAGS':'','CXXFLAGS':'','LDFLAGS':'','LC_ALL':'C'}
 for k in ('CC','CXX','CPP','AR','LD','C_INCLUDE_PATH','CPLUS_INCLUDE_PATH','CPATH','LIBRARY_PATH','PKG_CONFIG_SYSROOT_DIR'):
  env.pop(k,None)
 # Build against Bionic, not the host libraries. Keep all outputs in b.
 sys=b/'sysroot';pc=sys/'lib64/pkgconfig';pc.mkdir(parents=True,exist_ok=True);env['PKG_CONFIG_LIBDIR']=str(pc)
 cross=b/'android-cross.ini';pc_exe=shutil.which('pkg-config');check(pc_exe,'pkg-config missing')
 cross_text=f'''[binaries]
ar = '{tc}/llvm-ar'
c = '{cc}'
cpp = ['{cxx}', '-static-libstdc++', '-fno-exceptions']
c_ld = 'lld'
cpp_ld = 'lld'
strip = '{tc}/llvm-strip'
pkg-config = ['env', 'PKG_CONFIG_LIBDIR={pc}', '{pc_exe}']
[host_machine]
system = 'android'
cpu_family = 'x86_64'
cpu = 'btver2'
endian = 'little'
[built-in options]
c_args = {FLAGS.split()!r}
cpp_args = {FLAGS.split()!r}
'''
 write_if_changed(cross,cross_text.encode())
 drm_outputs=[sys/'lib64/libdrm.a',sys/'lib64/libdrm_amdgpu.a',pc/'libdrm.pc',pc/'libdrm_amdgpu.pc',sys/'include/xf86drm.h',sys/'include/libdrm/amdgpu.h',sys/'include/libdrm/amdgpu_drm.h']
 elf_outputs=[sys/'lib64/libelf.a',pc/'libelf.pc',*[sys/'include'/n for n in ('libelf.h','gelf.h','nlist.h','elf.h')]]
 # Static libdrm avoids dependence on private vendor libraries in SP-HAL namespaces.
 drm=extract_source(arc,b/'sources','libdrm-2.4.133')
 if not completed(b,'libdrm',drm_outputs):
  meson_build(meson,drm,b/'drm-build',cross,['--prefix=/','--libdir=lib64','--buildtype=release','-Ddefault_library=static','-Db_staticpic=true','-Damdgpu=enabled','-Dintel=disabled','-Dradeon=disabled','-Dnouveau=disabled','-Dvmwgfx=disabled','-Dcairo-tests=disabled','-Dman-pages=disabled','-Dvalgrind=disabled','-Dtests=false','-Dudev=false'],sys,a.jobs,env)
  for f in pc.glob('*.pc'):f.write_text(re.sub(r'^prefix=.*$',f'prefix={sys}',f.read_text(),flags=re.M))
  # Mesa and libdrm_amdgpu define identical private handle-table names.
  run(tc/'llvm-objcopy',*[f'--redefine-sym=handle_table_{n}=drm_amdgpu_handle_table_{n}' for n in ('insert','remove','lookup','fini')],sys/'lib64/libdrm_amdgpu.a')
  finish(b,'libdrm',drm_outputs)
 check((sys/'lib64/libdrm_amdgpu.a').exists(),'Missing AMD libdrm')
 # AOSP elfutils (pinned OpenBook recipe), static PIC, no host libelf dependency.
 eb=b/'elf-build';eb.mkdir(exist_ok=True);obj=eb/'obj';obj.mkdir(exist_ok=True);(eb/'config.h').write_text('\n'.join(l for l in (elf/'config.h').read_text().splitlines() if 'USE_ZSTD' not in l)+'\n')
 if not completed(b,'elfutils',elf_outputs):
  fs=sorted((elf/'libelf').glob('*.c'))+[elf/'lib'/f'{n}.c' for n in ('crc32_file','error','eu-search','next_prime','xasprintf','xmalloc','xstrdup','xstrndup')]
  names=[obj/f'{i}-{f.stem}.o' for i,f in enumerate(fs)]
  def compile_one(pair):
   f,o=pair;run(cc,*FLAGS.split(),'-O2','-fPIC','-DHAVE_CONFIG_H','-D_GNU_SOURCE','-DNMNES=1000','-std=gnu99','-D_FILE_OFFSET_BITS=64','-Wno-pointer-arith','-Wno-typedef-redefinition','-include','AndroidFixup.h',*[f'-I{x}' for x in (eb,elf,elf/'include',elf/'lib',elf/'bionic-fixup',elf/'libelf')],'-c',f,'-o',o)
  with concurrent.futures.ThreadPoolExecutor(max_workers=a.jobs) as pool:list(pool.map(compile_one,zip(fs,names)))
  tmp=sys/'lib64/libelf.a.tmp';tmp.unlink(missing_ok=True)
  run(tc/'llvm-ar','rcs',tmp,*names);tmp.replace(sys/'lib64/libelf.a')
  for n in ('libelf.h','gelf.h','nlist.h','elf.h'):shutil.copy2(elf/'libelf'/n,sys/'include'/n)
  (pc/'libelf.pc').write_text(f'prefix={sys}\nName: libelf\nDescription: AOSP elfutils static\nVersion: 0.193\nLibs: -L${{prefix}}/lib64 -lelf -lz\nCflags: -I${{prefix}}/include\n')
  finish(b,'elfutils',elf_outputs)
 # Reuse reviewed Android 17 drop-in build rather than full AOSP. Replace only patch selection and compile flags.
 adapter=b/'minigbm-adapter';adapter.mkdir(exist_ok=True);(adapter/'gfx').mkdir(exist_ok=True)
 for n in ('versions.env','lib','versions','gfx/minigbm-patches'):
  d=adapter/n;s=churro/n
  if not d.exists():shutil.copytree(s,d) if s.is_dir() else shutil.copy2(s,d)
 sp=adapter/'gfx/build-minigbm.sh';write_if_changed(sp,script.encode())
 patch=b/'minigbm-amd.patch';write_if_changed(patch,amd_patch)
 # Churro's version_env accepts env overrides. Require the exact base revision observed in API37 pins.
 me={**env,'CHURRO_API':'37','CHURRO_IMAGE_BUILD':'16452207','CHURRO_NDK':str(ndk),'CHURRO_MESA_SYSROOT':str(sys),'MINIGBM_REV':'ce79bbee67b3e2ea7abb110e1415e9ceceaa6471','GB01_AMD_PATCH':str(patch)}
 mini=b/'minigbm-build';mini.mkdir(exist_ok=True)
 mini_outputs=[mini/'out'/Path(n).name for n in OLD]
 if not completed(b,'minigbm',mini_outputs):
  # Reuse only upstream download caches from legacy BOOT25, not compiled libraries.
  legacy=w/'minigbm-build'
  if legacy.is_dir():
   for src_cache in sorted(legacy.iterdir()):
    if (re.fullmatch(r'src-[0-9a-f]{8}',src_cache.name) or src_cache.name=='bt') and src_cache.is_dir() and not src_cache.is_symlink() and not (mini/src_cache.name).exists():
     print('Reusing legacy download cache:',src_cache,flush=True)
     with tempfile.TemporaryDirectory(prefix='.mini-cache-',dir=mini) as td:
      d=Path(td)/src_cache.name;shutil.copytree(src_cache,d,symlinks=True);d.rename(mini/src_cache.name)
  if (mini/'out').exists():quarantine(mini/'out')
  run('bash',sp,mini,v,env=me)
  for f in mini_outputs:validate_elf(f)
  finish(b,'minigbm',mini_outputs)

 dest=b/'mesa-install';opts=['--prefix=/vendor','--libdir=lib64','--datadir=etc','--buildtype=release','-Db_ndebug=true','-Dplatforms=android',f'-Dplatform-sdk-version={a.api_level}','-Dandroid-stub=true','-Dandroid-libbacktrace=disabled','-Dandroid-strict=true','-Dgallium-drivers='+(GALLIUM_QEMU if a.qemu_virgl else GALLIUM),'-Dvulkan-drivers=amd','-Dllvm=disabled','-Damd-use-llvm=false','-Degl=enabled','-Dgles1=enabled','-Dgles2=enabled','-Degl-lib-suffix=_mesa','-Dgles-lib-suffix=_mesa','-Dgbm=enabled','-Dglx=disabled','-Dgallium-va=disabled','-Dvideo-codecs=','-Dxmlconfig=disabled','-Dexpat=disabled','-Dzstd=disabled','-Dvalgrind=disabled','-Dlibunwind=disabled','-Dlmsensors=disabled','-Dbuild-tests=false','-Dtools=']
 # Ninja retains successful objects if a build is interrupted. An unfinished install
 # is never treated as a completed build.
 mesa_stamp=b/'mesa-install.done.json'
 if mesa_stamp.is_file():
  installed=[b/n for n in json.loads(mesa_stamp.read_text())]
  completed(b,'mesa-install',installed)
 else:
  if dest.exists():quarantine(dest)
  meson_build(meson,mesa,b/'mesa-build',cross,opts,dest,a.jobs,env)
  installed=[p for p in sorted(dest.rglob('*')) if p.is_file()]
  check(installed,'Mesa install produced no files');finish(b,'mesa-install',installed)

 from stage_graphics import stage as stage_android
 stage_android(v,mini/'out',dest/'vendor',out,a.backend,{'portable_key':key,'builder':VERSION,'inputs':cfg,'mesa_archive':MESA_SHA,'libdrm_archive':sha(arc),'ndk':(ndk/'source.properties').read_text(),'churro':CHURRO,'openbook':OPENBOOK,'ps4':PS4,'elfutils':ELF,'backend':a.backend})
 verify_candidate(out,key)
 print('Build only: no block device, bootloader, kernel, or vendor source modified.',flush=True)


def self_test():
 # No real external sources or hardware required; exercises orchestration and the
 # exact patch anchors. Full Android compilation and PS4 testing are separate.
 tests=0
 def passed(s):
  nonlocal tests;tests+=1;print('PASS:',s)
 def rejects(fn):
  try:fn()
  except RuntimeError:return
  raise AssertionError('Expected rejection')
 with tempfile.TemporaryDirectory(prefix='gb01-test-') as td:
  root=Path(td);f=root/'data';f.write_bytes(b'abc');assert sha(f)==hashlib.sha256(b'abc').hexdigest();passed('SHA256 helper')
  write_json(root/'test.json',{'a':1});assert json.loads((root/'test.json').read_text())=={'a':1};passed('Atomic JSON')
  assert not completed(root,'test',[f]);finish(root,'test',[f]);assert completed(root,'test',[f]);passed('Resume completed stage')
  f.write_bytes(b'different');rejects(lambda:completed(root,'test',[f]));passed('Reject changed output')
  f.unlink();rejects(lambda:completed(root,'test',[f]));passed('Reject missing output')
  d=root/'partial';d.mkdir();(d/'marker').write_text('retain');quarantine(d);assert not d.exists() and len(list(root.glob('partial.incomplete-*')))==1;passed('Preserve incomplete directory')
  with workspace_lock(root):
   rejects(lambda:try_lock(root))
  passed('Concurrent run rejected')
  # Local fixtures exercise the actual fetch/extract implementation, with no network.
  upstream=root/'local-upstream';upstream.mkdir();run('git','init','-q',upstream)
  (upstream/'source.txt').write_text('pinned content');run('git','-C',upstream,'add','source.txt')
  run('git','-C',upstream,'-c','user.name=Regression','-c','user.email=regression@example.invalid','commit','-qm','fixture')
  commit=output('git','-C',upstream,'rev-parse','HEAD');checkout=root/'checkout'
  assert clone(str(upstream),commit,checkout)==checkout and clone(str(upstream),commit,checkout)==checkout
  assert blob(checkout,commit,'source.txt')==b'pinned content';passed('Pinned Git fetch and cached checkout')
  (checkout/'source.txt').write_text('modified');rejects(lambda:clone(str(upstream),commit,checkout));passed('Reject modified Git checkout')
  tarroot=root/'archive-input';(tarroot/'example-1').mkdir(parents=True);(tarroot/'example-1/meson.build').write_text('project(\'fixture\')')
  archive=root/'example.tar.xz';run('tar','-cJf',archive,'-C',tarroot,'example-1')
  extraction=root/'extracted';(extraction/'example-1').mkdir(parents=True);(extraction/'example-1/partial').write_text('partial')
  extracted=extract_source(archive,extraction,'example-1');assert (extracted/'meson.build').is_file() and len(list(extraction.glob('example-1.incomplete-*')))==1
  assert extract_source(archive,extraction,'example-1')==extracted;passed('Transactional extraction, interrupted directory retained and resume')
  mesa=root/'fixture';mesa.mkdir();(mesa/'VERSION').write_text('26.3.1\n');sections=[];orig={}
  for n,changes in VERTEX_REBASE.items():
   path=mesa/n;path.parent.mkdir(parents=True,exist_ok=True);before='/* fixture */\n'+''.join(a+'\n/* gap */\n' for a,b in changes)
   if n.endswith('ac_gpu_info.c'):before+='   STATIC_ASSERT(sizeof(struct ac_compiler_info) == 60);\n'
   path.write_text(before);orig[n]=before
   sections.append(f'diff --git a/{n} b/{n}\n--- a/{n}\n+++ b/{n}\n@@ -1 +1 @@\n-old\n+legacy\n'.encode())
  preserved=[]
  for n in sorted(VERTEX_UNCHANGED):
   path=mesa/n;path.parent.mkdir(parents=True,exist_ok=True);path.write_text('old\n');part=f'diff --git a/{n} b/{n}\n--- a/{n}\n+++ b/{n}\n@@ -1 +1 @@\n-old\n+new\n'.encode();sections.append(part);preserved.append(part)
  data=b''.join(sections);rebased=rebase_vertex_patch(mesa,data);assert all(x in rebased for x in preserved);passed('Three original vertex patch sections preserved')
  patch=root/'rebased.patch';patch.write_bytes(rebased);run('git','apply','--check',patch,cwd=mesa);run('git','apply',patch,cwd=mesa);passed('Eight-file rebase strict apply')
  for n,changes in VERTEX_REBASE.items():
   expected=orig[n]
   for a,b in changes:expected=expected.replace(a,b,1)
   assert (mesa/n).read_text()==expected
  passed('All six exact source replacements')
  rejects(lambda:rebase_vertex_patch(mesa,data));passed('Repeated patch rejected')
  for n,t in orig.items():(mesa/n).write_text(t)
  rejects(lambda:rebase_vertex_patch(mesa,b''.join(sections[:-1])));passed('Incomplete patch rejected')
  rejects(lambda:rebase_vertex_patch(mesa,data+sections[0]));passed('Duplicate section rejected')
  n=next(iter(VERTEX_REBASE));(mesa/n).write_text(orig[n].replace(VERTEX_REBASE[n][0][0],'changed\n'));rejects(lambda:rebase_vertex_patch(mesa,data));passed('Source drift rejected')
  # Real upstream CLC patch is malformed; only its section should be removed.
  gpu=b'diff --git a/gpu b/gpu\nGPU\n';clc=b'diff --git a/src/compiler/clc/clc_helpers.cpp b/src/compiler/clc/clc_helpers.cpp\nBROKEN\n';tail=b'diff --git a/other b/other\nOTHER\n';assert mesa_patch_bytes('ps4-mesa.patch',gpu+clc+tail)==gpu+tail;passed('CLC filtering leaves GPU sections unchanged')
  # A staged candidate is only reusable if both provenance and output bytes agree.
  candidate=root/'candidate';candidate.mkdir();entries={}
  for n in ('build.prop',*OLD):
   p=candidate/n;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b'fixture');entries[n]={'sha256':sha(p)}
  write_json(candidate/'manifest.json',{'format':'GB01-BOOT25','stock':OLD,'provenance':{'portable_key':'test'},'files':entries});verify_candidate(candidate,'test');rejects(lambda:verify_candidate(candidate,'other'));(candidate/'build.prop').write_text('changed');rejects(lambda:verify_candidate(candidate,'test'));passed('Candidate provenance and integrity gate')
 print(f'{tests} portable regression checks passed (synthetic, not Android runtime).')

def try_lock(root):
 with workspace_lock(root):pass

if __name__=='__main__':
 try:main()
 except KeyboardInterrupt:raise SystemExit('Interrupted. Repeat the same command to resume.')
 except (OSError,RuntimeError,ValueError,subprocess.CalledProcessError) as e:raise SystemExit('BUILD STOPPED: '+str(e))
