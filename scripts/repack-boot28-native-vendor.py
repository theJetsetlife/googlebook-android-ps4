#!/usr/bin/env python3
"""Reuse the existing native API37 Mesa bundle in the preserved physical vendor."""
import argparse
from pathlib import Path
import subprocess
import sys

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source-gbvendor',type=Path,required=True)
    p.add_argument('--graphics',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    a=p.parse_args()
    repo=Path(__file__).resolve().parents[1]
    native_init=repo/'device/sony/ps4/init/init.boot28-ps4.rc'
    args=[sys.executable,str(repo/'scripts/build-ruby-vendor-candidate.py'),
          '--allow-fakeroot','--source-gbvendor-image',str(a.source_gbvendor.resolve()),
          '--avbtool','/usr/bin/avbtool','--fsck-erofs','/usr/bin/fsck.erofs',
          '--mkfs-erofs','/usr/bin/mkfs.erofs','--output',str(a.output.resolve())]
    qemu_inert=repo/'device/sony/ps4/init/init.boot28-qemu-inert.rc'
    adb_init=repo/'device/sony/ps4/vendor/etc/init/init.adbd-killer.rc'
    for f in sorted((a.graphics/'lib64').rglob('*')):
        if f.is_file():
            args+=['--replacement',str(f.relative_to(a.graphics))+'='+str(f.resolve())]
    args+=['--replacement','build.prop='+str((a.graphics/'build.prop').resolve()),
           '--replacement','etc/init/init.boot28-qemu.rc='+str(qemu_inert),
           '--replacement','etc/init/init.adbd-killer.rc='+str(adb_init),
           '--upsert','etc/init/init.boot28-ps4.rc='+str(native_init),
           '--replacement','bin/init.adbd-killer.sh='+str((repo/'device/sony/ps4/vendor/init.adbd-killer.sh').resolve())]
    subprocess.run(args,check=True)
if __name__=='__main__':
    main()
