#!/usr/bin/env python3
"""Build Android/Bionic PS4 graphics candidates locally; no disk writes or AOSP checkout."""
import argparse, concurrent.futures, difflib, hashlib, json, os, re, shutil, subprocess, tarfile, zipfile
from pathlib import Path
from boot21_reference import sha,check
CHURRO='2bdc5371fe59f23338045805b1e02a90b1a19054'
OPENBOOK='6ad829d3f22616458fcc50a6a90b315ba2a01c36'
PS4='f9af7205f06e012e7fec5daa0d4b82469850b7e6'
ELF='219c3a368b121307f2e05593cee89b8591cc40b9'
MESA_SHA='4e4e438eac7b840a9383988cbb7c08dad8041da544b9319fc26d319fa7348961'
FLAGS='-march=btver2 -mno-avx2 -mno-fma -mno-bmi -mno-bmi2 -mno-adx -mno-sha'
PROP_SHA='79d3f689f4df0deda4493f2be37436ea713b34dc14c36363e46c3de4968b96bd'
PATCH='aosp/patches/external/minigbm/0001-ANYBOOK-amdgpu-allocate-through-Mesa-s-GBM-linear-on.patch'

def run(*args,cwd=None,env=None):
 print('+',' '.join(map(str,args)),flush=True);subprocess.run(list(map(str,args)),cwd=cwd,env=env,check=True)
def output(*args):return subprocess.check_output(list(map(str,args)),text=True).strip()
def clone(url,commit,dest):
 if not dest.exists():
  dest.mkdir();run('git','init','-q',dest);run('git','-C',dest,'remote','add','origin',url);run('git','-C',dest,'fetch','--depth=1','origin',commit);run('git','-C',dest,'checkout','--detach','FETCH_HEAD')
 check(output('git','-C',dest,'rev-parse','HEAD')==commit,'Wrong checkout: '+str(dest))
 check(not output('git','-C',dest,'status','--porcelain','--untracked-files=no'),'Modified pinned checkout: '+str(dest))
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
  tmp=p.with_suffix(p.suffix+'.part');run('curl','--fail','--location','--retry','3','--output',tmp,url);tmp.rename(p)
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
 if not (build/'build.ninja').exists():run(meson,'setup',build,src,'--cross-file',cross,*opts,env=env)
 run('ninja','-C',build,'-j',jobs,env=env);run(meson,'install','-C',build,'--no-rebuild',env={**env,'DESTDIR':str(dest)})

def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--work',type=Path,required=True);p.add_argument('--vendor',type=Path,required=True);p.add_argument('--ndk',type=Path,help='Existing NDK r28c (or API-35-compatible newer NDK); otherwise download r28c');p.add_argument('--ps4-repo',type=Path,required=True);p.add_argument('--jobs',type=int,default=2);p.add_argument('--backend',choices=['native','linear'],default='native',help='native uses upstream amdgpu + OpenBook GBM bridge; linear is explicit Churro alternative (GFX7 layout unverified)');a=p.parse_args()
 check(os.geteuid()!=0,'Run build as your normal user');check(a.jobs in range(1,33),'Invalid jobs');w=a.work.resolve();v=a.vendor.resolve();w.mkdir(parents=True,exist_ok=True);check(sha(v/'build.prop')==PROP_SHA,'Not Ruby build 16452207');check(not w.is_relative_to(v),'Work directory inside vendor');check(not any(c.isspace() for c in str(w)+str(v)),'Upstream NDK script requires paths without whitespace');check(not (w/'candidate').exists(),'Candidate already exists; choose new work dir or use existing output')
 for t in ('git','curl','ninja','pkg-config','readelf','nm','patch','unzip','flex','bison','python3','gcc','g++'):check(shutil.which(t),'Missing host tool: '+t)
 src=w/'sources';src.mkdir(exist_ok=True);cache=w/'downloads';cache.mkdir(exist_ok=True)
 churro=clone('https://github.com/alesimula/project-churro.git',CHURRO,src/'churro');ob=clone('https://github.com/Mhsbrian/OpenBook.git',OPENBOOK,src/'openbook')
 ndk=a.ndk.resolve() if a.ndk else w/'android-ndk-r28c'
 if not ndk.exists():
  check(not a.ndk,'Supplied NDK path missing');z=download('https://dl.google.com/android/repository/android-ndk-r28c-linux.zip',cache/'android-ndk-r28c-linux.zip');run('unzip','-q',z,'-d',w)
 tc=ndk/'toolchains/llvm/prebuilt/linux-x86_64/bin';cc=tc/'x86_64-linux-android35-clang';cxx=tc/'x86_64-linux-android35-clang++';check(cc.is_file() and cxx.is_file(),'NDK API35 compiler absent')
 venv=w/'venv';meson=venv/'bin/meson'
 if not meson.exists():run('python3','-m','venv',venv);run(venv/'bin/pip','install','meson>=1.4','mako','pyyaml','ply','packaging')
 env={**os.environ,'PATH':str(venv/'bin')+':'+os.environ['PATH'],'PKG_CONFIG_PATH':'','CFLAGS':'','CXXFLAGS':'','LDFLAGS':''}
 sys=w/'sysroot';pc=sys/'lib64/pkgconfig';pc.mkdir(parents=True,exist_ok=True);env['PKG_CONFIG_LIBDIR']=str(pc)
 cross=w/'android-cross.ini';check("'" not in str(w)+str(tc),'Paths containing quotes unsupported');cross.write_text(f'''[binaries]\nar = '{tc}/llvm-ar'\nc = '{cc}'\ncpp = ['{cxx}', '-static-libstdc++', '-fno-exceptions']\nc_ld = 'lld'\ncpp_ld = 'lld'\nstrip = '{tc}/llvm-strip'\npkg-config = ['env', 'PKG_CONFIG_LIBDIR={pc}', '/usr/bin/pkg-config']\n[host_machine]\nsystem = 'android'\ncpu_family = 'x86_64'\ncpu = 'btver2'\nendian = 'little'\n[built-in options]\nc_args = {FLAGS.split()!r}\ncpp_args = {FLAGS.split()!r}\n''')
 # Static libdrm avoids dependence on private vendor libraries in SP-HAL namespaces.
 drm=src/'libdrm-2.4.133';arc=download('https://dri.freedesktop.org/libdrm/libdrm-2.4.133.tar.xz',cache/'libdrm-2.4.133.tar.xz')
 if not drm.exists():run('tar','-xJf',arc,'-C',src)
 if not (sys/'lib64/libdrm.a').exists():
  meson_build(meson,drm,w/'drm-build',cross,['--prefix=/','--libdir=lib64','--buildtype=release','-Ddefault_library=static','-Db_staticpic=true','-Damdgpu=enabled','-Dintel=disabled','-Dradeon=disabled','-Dnouveau=disabled','-Dvmwgfx=disabled','-Dcairo-tests=disabled','-Dman-pages=disabled','-Dvalgrind=disabled','-Dtests=false','-Dudev=false'],sys,a.jobs,env)
  for f in pc.glob('*.pc'):f.write_text(re.sub(r'^prefix=.*$',f'prefix={sys}',f.read_text(),flags=re.M))
  # Mesa and libdrm_amdgpu define identical private handle-table names.
  run(tc/'llvm-objcopy',*[f'--redefine-sym=handle_table_{n}=drm_amdgpu_handle_table_{n}' for n in ('insert','remove','lookup','fini')],sys/'lib64/libdrm_amdgpu.a')
 check((sys/'lib64/libdrm_amdgpu.a').exists(),'Missing AMD libdrm')
 # AOSP elfutils (pinned OpenBook recipe), static PIC, no host libelf dependency.
 elf=clone('https://android.googlesource.com/platform/external/elfutils',ELF,src/'elfutils');eb=w/'elf-build';eb.mkdir(exist_ok=True);obj=eb/'obj';obj.mkdir(exist_ok=True);(eb/'config.h').write_text('\n'.join(l for l in (elf/'config.h').read_text().splitlines() if 'USE_ZSTD' not in l)+'\n')
 if not (sys/'lib64/libelf.a').exists():
  fs=sorted((elf/'libelf').glob('*.c'))+[elf/'lib'/f'{n}.c' for n in ('crc32_file','error','eu-search','next_prime','xasprintf','xmalloc','xstrdup','xstrndup')]
  names=[obj/f'{i}-{f.stem}.o' for i,f in enumerate(fs)]
  def compile_one(pair):
   f,o=pair;run(cc,*FLAGS.split(),'-O2','-fPIC','-DHAVE_CONFIG_H','-D_GNU_SOURCE','-DNMNES=1000','-std=gnu99','-D_FILE_OFFSET_BITS=64','-Wno-pointer-arith','-Wno-typedef-redefinition','-include','AndroidFixup.h',*[f'-I{x}' for x in (eb,elf,elf/'include',elf/'lib',elf/'bionic-fixup',elf/'libelf')],'-c',f,'-o',o)
  with concurrent.futures.ThreadPoolExecutor(max_workers=a.jobs) as pool:list(pool.map(compile_one,zip(fs,names)))
  run(tc/'llvm-ar','rcs',sys/'lib64/libelf.a',*names)
  for n in ('libelf.h','gelf.h','nlist.h','elf.h'):shutil.copy2(elf/'libelf'/n,sys/'include'/n)
  (pc/'libelf.pc').write_text(f'prefix={sys}\nName: libelf\nDescription: AOSP elfutils static\nVersion: 0.193\nLibs: -L${{prefix}}/lib64 -lelf -lz\nCflags: -I${{prefix}}/include\n')
 # Reuse reviewed Android 17 drop-in build rather than full AOSP. Replace only patch selection and compile flags.
 adapter=w/'minigbm-adapter';adapter.mkdir(exist_ok=True);(adapter/'gfx').mkdir(exist_ok=True)
 for n in ('versions.env','lib','versions','gfx/minigbm-patches'):
  d=adapter/n;s=churro/n
  if not d.exists():shutil.copytree(s,d) if s.is_dir() else shutil.copy2(s,d)
 script=blob(churro,CHURRO,'gfx/build-minigbm.sh','b990121643f7665cf64aa2198d94760ce5a4248f').decode();script=adapt_minigbm(script,a.backend);sp=adapter/'gfx/build-minigbm.sh';sp.write_text(script)
 patch=w/'minigbm-amd.patch';patch.write_bytes(blob(ob,OPENBOOK,PATCH) if a.backend=='native' else blob(churro,CHURRO,'gfx/minigbm-patches/api37/amdgpu-linear.patch','b70f948d3060ae655287c5307e1ed59d13da4b19'))
 # Churro's version_env accepts env overrides. Require the exact base revision observed in API37 pins.
 me={**env,'CHURRO_API':'37','CHURRO_IMAGE_BUILD':'16452207','CHURRO_NDK':str(ndk),'CHURRO_MESA_SYSROOT':str(sys),'MINIGBM_REV':'ce79bbee67b3e2ea7abb110e1415e9ceceaa6471','GB01_AMD_PATCH':str(patch)}
 run('bash',sp,w/'minigbm-build',v,env=me)
 # Verify original PS4 Git blobs; explicitly rebase vertex-fetch for Mesa 26.3.1. No fuzzy patch application.
 mesa=src/'mesa-26.3.1';ma=download('https://archive.mesa3d.org/mesa-26.3.1.tar.xz',cache/'mesa-26.3.1.tar.xz',MESA_SHA)
 if not (w/'mesa-patched.json').exists():
  check(not mesa.exists(),'Partial Mesa source exists; inspect and remove only that source dir before retry');run('tar','-xJf',ma,'-C',src)
  for n,h in [('ps4-mesa.patch','896e5203d77865e09ef8724af1cc1158096fd219'),('ps4-vertex-fetch.patch','9eb5e26199c368b4b3e6a6f906d67eb46f19cb5e')]:
   b=blob(a.ps4_repo,PS4,'mesa/experimental/'+n,h);f=w/n;f.write_bytes(b)
   if n=='ps4-mesa.patch':
    apply_file=w/(n+'.gpu-only');apply_file.write_bytes(mesa_patch_bytes(n,b))
   else:
    apply_file=w/(n+'.26.3.1');apply_file.write_bytes(rebase_vertex_patch(mesa,b))
   run('git','apply','--check',apply_file,cwd=mesa);run('git','apply',apply_file,cwd=mesa)
  (w/'mesa-patched.json').write_text(json.dumps({'mesa':MESA_SHA,'ps4':PS4,'vertex_rebase':'26.3.1-compiler-info-v1'}))
 check((mesa/'VERSION').read_text().strip()=='26.3.1','Wrong Mesa source')
 dest=w/'mesa-install';opts=['--prefix=/vendor','--libdir=lib64','--datadir=etc','--buildtype=release','-Db_ndebug=true','-Dplatforms=android','-Dplatform-sdk-version=35','-Dandroid-stub=true','-Dandroid-libbacktrace=disabled','-Dandroid-strict=true','-Dgallium-drivers=radeonsi,softpipe','-Dvulkan-drivers=amd','-Dllvm=disabled','-Damd-use-llvm=false','-Degl=enabled','-Dgles1=enabled','-Dgles2=enabled','-Degl-lib-suffix=_mesa','-Dgles-lib-suffix=_mesa','-Dgbm=enabled','-Dglx=disabled','-Dgallium-va=disabled','-Dvideo-codecs=','-Dxmlconfig=disabled','-Dexpat=disabled','-Dzstd=disabled','-Dvalgrind=disabled','-Dlibunwind=disabled','-Dlmsensors=disabled','-Dbuild-tests=false','-Dtools=']
 meson_build(meson,mesa,w/'mesa-build',cross,opts,dest,a.jobs,env)
 from stage_graphics import stage
 stage(v,w/'minigbm-build/out',dest/'vendor',w/'candidate',a.backend,{'mesa_archive':MESA_SHA,'libdrm_archive':sha(arc),'ndk':(ndk/'source.properties').read_text(),'churro':CHURRO,'openbook':OPENBOOK,'ps4':PS4,'elfutils':ELF,'backend':a.backend})
if __name__=='__main__':
 try:main()
 except (OSError,RuntimeError,subprocess.CalledProcessError) as e:raise SystemExit('BUILD STOPPED: '+str(e))
