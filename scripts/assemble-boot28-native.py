#!/usr/bin/env python3
"""Assemble a PS4 development candidate from preserved Ruby images and native inputs."""
import argparse
import gzip
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import struct
import subprocess

def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--baseline', type=Path, required=True)
    p.add_argument('--kernel', type=Path, required=True)
    p.add_argument('--config', type=Path, required=True)
    p.add_argument('--kernel-sha256', default='3c4d80f385e382dfe851b2accaa67d437db58bdb782f38b59901e7166e3eee73')
    p.add_argument('--init-rc', default='/vendor/etc/init/init.boot28-qemu.rc')
    p.add_argument('--boot-bundle', type=Path, required=True)
    p.add_argument('--gbvendor', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--boot-fat32-image', type=Path, help='FAT32 filesystem containing the four loader inputs')
    a = p.parse_args()
    expected = a.kernel_sha256
    if sha(a.kernel) != expected:
        raise SystemExit('Unexpected native kernel hash')
    if a.output.exists():
        raise SystemExit('Output must be new')
    if not a.baseline.is_file() or not a.gbvendor.is_file():
        raise SystemExit('Regular-file image inputs required')
    a.output.mkdir(parents=True)
    bundle = a.output / 'boot'
    bundle.mkdir()
    shutil.copyfile(a.kernel, bundle/'bzImage')
    shutil.copyfile(a.config, bundle/'kernel.config')
    for name in ('initramfs.cpio.gz', 'vram.txt'):
        shutil.copyfile(a.boot_bundle/name, bundle/name)
    spec = importlib.util.spec_from_file_location('ramdisk', Path(__file__).with_name('prepare-boot28-qemu-bundle.py'))
    helper = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(helper)
    entries, _ = helper.parse_newc(gzip.decompress((bundle/'initramfs.cpio.gz').read_bytes()))
    fstabs = [e['payload'] for e in entries if e['name']=='first_stage_ramdisk/fstab.android-desktop']
    if not fstabs or b'/dev/block/by-name/GBVENDOR /vendor erofs' not in fstabs[-1] or b'/dev/block/by-name/GBRUNCH /oem ext4' not in fstabs[-1]:
        raise SystemExit('Native first-stage fstab mappings missing')
    (bundle/'fstab.android-desktop').write_bytes(fstabs[-1])
    args = (a.boot_bundle/'bootargs.txt').read_text().split()
    remove = ('androidboot.vbmeta.', 'netconsole=', 'gb01.build=', 'rdinit=', 'androidboot.init_rc=', 'androidboot.selinux=')
    args = [v for v in args if not v.startswith(remove)]
    args += ['rdinit=/init', f'androidboot.init_rc={a.init_rc}',
             'androidboot.selinux=permissive', 'gb01.build=BOOT28-PS4-NATIVE']
    (bundle/'bootargs.txt').write_text(' '.join(args)+'\n')
    parts = []
    with a.baseline.open('rb') as stream:
        stream.seek(512)
        header = stream.read(512)
        lba, count, size = struct.unpack_from('<QII', header, 72)
        stream.seek(lba*512)
        for _ in range(count):
            entry = stream.read(size)
            if not any(entry[:16]):
                continue
            first, last = struct.unpack_from('<QQ', entry, 32)
            parts.append(dict(label=entry[56:128].decode('utf-16le').rstrip('\0'),
                              offset=first*512, size=(last-first+1)*512))
    vendor = next(v for v in parts if v['label']=='GBVENDOR')
    if a.gbvendor.stat().st_size > vendor['size']:
        raise SystemExit('Native vendor exceeds physical partition')
    image = a.output/'BOOT28-PS4-native.raw'
    subprocess.run(['cp','--reflink=auto','--sparse=always',str(a.baseline),str(image)],check=True)
    with image.open('r+b') as dest, a.gbvendor.open('rb') as source:
        dest.seek(vendor['offset'])
        shutil.copyfileobj(source,dest,8*1024*1024)
        remaining = vendor['size']-a.gbvendor.stat().st_size
        while remaining:
            block = min(remaining,1024*1024)
            dest.write(bytes(block))
            remaining -= block
    if a.boot_fat32_image:
        boot_partition = next(v for v in parts if v['label'] == 'EFI-SYSTEM')
        if a.boot_fat32_image.stat().st_size != boot_partition['size']:
            raise SystemExit('FAT32 image must match the EFI-SYSTEM partition size')
        with image.open('r+b') as destination, a.boot_fat32_image.open('rb') as source:
            destination.seek(boot_partition['offset'])
            shutil.copyfileobj(source, destination)
    manifest = dict(candidate='BOOT28-PS4-native', baseline=str(a.baseline),
                    kernel_base='3938c8d97142d5cf31543aa96f864a2cf832dda0',
                    partitions=parts, physical_storage_written=False,
                    physical_ps4_boot_tested=False,
                    boot_method='External PS4 payload loader loads boot/bzImage and boot/initramfs.cpio.gz with boot/bootargs.txt and boot/vram.txt',
                    development_only=True,
                    hardware_requirements=['PS4 loader handoff, USB storage enumeration, AMDGPU KMS, HWC3 presentation and Ruby startup require physical console testing'])
    files = [image]+sorted(v for v in bundle.iterdir() if v.is_file())
    manifest['artifacts']={str(v.relative_to(a.output)):dict(bytes=v.stat().st_size,sha256=sha(v)) for v in files}
    (a.output/'candidate.json').write_text(json.dumps(manifest,indent=2)+'\n')
    (a.output/'SHA256SUMS').write_text(''.join(f"{sha(v)}  {v.relative_to(a.output)}\n" for v in files))
if __name__=='__main__':
    main()
