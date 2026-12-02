#!/usr/bin/env python3
"""Prepare separate Android graphics source trees; never modify an image or original source."""
import argparse, hashlib, json, shutil, subprocess, tempfile
from pathlib import Path
PINS={'mesa/experimental/ps4-mesa.patch':'896e5203d77865e09ef8724af1cc1158096fd219','mesa/experimental/ps4-vertex-fetch.patch':'9eb5e26199c368b4b3e6a6f906d67eb46f19cb5e'}
OB='6ad829d3f22616458fcc50a6a90b315ba2a01c36'
MINI='aosp/patches/external/minigbm'

def run(*args,cwd=None):
    print('+',' '.join(map(str,args)),flush=True);subprocess.run([str(x) for x in args],cwd=cwd,check=True)
def get(repo,ref,path):return subprocess.check_output(['git','-C',str(repo),'show',f'{ref}:{path}'])
def blob(b):return hashlib.sha1(f'blob {len(b)}\0'.encode()+b).hexdigest()
def apply(root,patch,*opts):
    run('git','apply','--check',*opts,patch,cwd=root);run('git','apply',*opts,patch,cwd=root)
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--mesa',type=Path,required=True);p.add_argument('--minigbm',type=Path,required=True);p.add_argument('--ps4-repo',type=Path,required=True);p.add_argument('--openbook',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args()
    out=a.out.resolve();assert not out.exists(),'Choose a new output directory'
    assert (a.mesa/'VERSION').read_text().strip()=='26.3.1','Expected pristine Mesa 26.3.1'
    assert (a.minigbm/'Android.bp').is_file(),'Expected Android minigbm source'
    for src in (a.mesa,a.minigbm):assert not out.is_relative_to(src.resolve()),'Output must not be within source'
    out.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.graphics22-',dir=out.parent) as t:
        stage=Path(t)/'candidate';stage.mkdir();m=stage/'mesa';g=stage/'minigbm';patches=stage/'patches';patches.mkdir()
        shutil.copytree(a.mesa,m,symlinks=True,ignore=shutil.ignore_patterns('.git'));shutil.copytree(a.minigbm,g,symlinks=True,ignore=shutil.ignore_patterns('.git'))
        provenance={}
        for path,h in PINS.items():
            b=get(a.ps4_repo,'f9af7205f06e012e7fec5daa0d4b82469850b7e6',path);assert blob(b)==h,'Wrong PS4 patch: '+path
            dest=patches/Path(path).name;dest.write_bytes(b);apply(m,dest,*(['--exclude=src/compiler/clc/clc_helpers.cpp'] if path.endswith('ps4-mesa.patch') else []));provenance[path]=h
        for name in ['0001-ANYBOOK-amdgpu-allocate-through-Mesa-s-GBM-linear-on.patch','0002-ANYBOOK-gralloc-try-the-pinned-render-node-first.patch']:
            b=get(a.openbook,OB,MINI+'/'+name);dest=patches/name;dest.write_bytes(b);apply(g,dest);provenance[name]=blob(b)
        # Device properties are a separate candidate; do not blindly overwrite a live vendor image.
        (stage/'ps4-graphics.prop').write_text('ro.hardware.egl=mesa\nro.hardware.gralloc=minigbm\nro.hardware.hwcomposer=drm\nro.hwui.use_vulkan=false\nro.vendor.hwc.use_overlay_planes=false\ndebug.minigbm.amdgpu.linear_only=true\n')
        (stage/'meson-options.txt').write_text('\n'.join(['--prefix=/vendor','--libdir=lib64','--datadir=etc','--buildtype=release','-Dplatforms=android','-Dplatform-sdk-version=37','-Dandroid-stub=true','-Dandroid-libbacktrace=disabled','-Dgallium-drivers=radeonsi','-Dvulkan-drivers=','-Dllvm=disabled','-Damd-use-llvm=false','-Degl=enabled','-Dgles1=enabled','-Dgles2=enabled','-Degl-lib-suffix=_mesa','-Dgles-lib-suffix=_mesa','-Dgbm=enabled','-Dglx=disabled','-Dgallium-va=disabled','-Dvideo-codecs=','-Dallow-fallback-for=libdrm','-Dxmlconfig=disabled','-Dexpat=disabled','-Dzstd=disabled','-Dvalgrind=disabled','-Dlibunwind=disabled','-Dlmsensors=disabled','-Dbuild-tests=false','-Dtools=','-Dc_args=-march=btver2','-Dcpp_args=-march=btver2'])+'\n')
        (stage/'provenance.json').write_text(json.dumps(provenance,indent=2)+'\n');stage.rename(out)
    print('Graphics source candidate prepared:',out,'; no binaries built or installed')
if __name__=='__main__':main()
