#!/usr/bin/env python3
"""Read-only inspection of GBVENDOR and GBRUNCH partitions in a regular image file."""
import argparse,json,os,re,shutil,subprocess,tempfile,zipfile
from pathlib import Path

def run(*args):return subprocess.check_output(args,text=True,stderr=subprocess.STDOUT).strip()
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--image',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args();image=a.image.resolve();out=a.out.resolve()
    if not image.is_file() or image.is_block_device():raise ValueError('Only a regular raw image file is accepted; never a physical disk')
    if os.geteuid()!=0:raise ValueError('Run with sudo for read-only loop mounts')
    if out.exists():raise ValueError('Choose a new report filename')
    for tool in ('losetup','lsblk','mount','umount','udevadm','readelf'):
        if not shutil.which(tool):raise ValueError('Missing '+tool)
    loop=run('losetup','--find','--show','--read-only','--partscan',str(image));print('Read-only loop:',loop,flush=True)
    try:
        run('udevadm','settle');j=json.loads(run('lsblk','--json','--paths','--output','NAME,PARTLABEL,RO,FSTYPE',loop));parts={x.get('partlabel'):x for x in j['blockdevices'][0].get('children',[])}
        if not all(n in parts for n in ('GBVENDOR','GBRUNCH')):raise ValueError('Expected GBVENDOR and GBRUNCH labels not found')
        with tempfile.TemporaryDirectory(prefix='gb-vendor-ro-') as tmp:
            root=Path(tmp);mounted=[];report={};configs={}
            try:
                for name,fs,opts in [('GBVENDOR','erofs','ro,nodev,nosuid,noexec'),('GBRUNCH','ext4','ro,noload,nodev,nosuid,noexec')]:
                    dev=parts[name];mp=root/name;mp.mkdir()
                    if str(dev.get('ro')).lower() not in ('true','1'):raise ValueError('Loop partition is not read-only: '+dev['name'])
                    run('mount','-t',fs,'-o',opts,dev['name'],str(mp));mounted.append(mp)
                    files=[];elfs={};textfiles=[]
                    for d,dirs,names in os.walk(mp,followlinks=False):
                        dirs.sort()
                        for n in sorted(names):
                            f=Path(d)/n;rel=str(f.relative_to(mp));files.append(rel)
                            if f.is_symlink() or not f.is_file():continue
                            if re.search(r'(allocator|mapper|gralloc|gbm|hwc3|composer|vulkan|egl|mesa|radeon|swrast|gallium|drm|libc\.so|libart\.so)',rel,re.I):
                                with f.open('rb') as h:magic=h.read(4)
                                if magic==b'\x7fELF':
                                    try:elfs[rel]=run('readelf','-W','-h','-d','-n',str(f))
                                    except subprocess.CalledProcessError as e:elfs[rel]=e.output
                            if f.stat().st_size<512*1024 and (rel.endswith(('.rc','.prop','.xml','.json','.fstab')) or '/fstab' in rel or rel.startswith('fstab')):
                                # Only configuration files, not certificates, private data or binaries.
                                configs[name+'/'+rel]=f.read_text(errors='replace');textfiles.append(rel)
                    report[name]={'files':files,'graphics_elf':elfs,'configs':textfiles}
                out.parent.mkdir(parents=True,exist_ok=True)
                with zipfile.ZipFile(out,'x',compression=zipfile.ZIP_DEFLATED) as z:
                    z.writestr('inventory.json',json.dumps(report,indent=2))
                    for n,s in configs.items():z.writestr('config/'+n,s)
                print('Vendor inventory:',out,flush=True)
            finally:
                for mp in reversed(mounted):run('umount',str(mp))
    finally:run('losetup','--detach',loop)
if __name__=='__main__':
    try:main()
    except (OSError,ValueError,subprocess.CalledProcessError) as e:raise SystemExit('ERROR: '+str(e))
