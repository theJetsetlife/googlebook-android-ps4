#!/usr/bin/env python3
"""Stage GB01 from a locally assembled GBRUNCH RAW image; never write a disk.
Uses the normal-boot compatibility ramdisk and preserves the original AVB/fstab
configuration. Does not claim that the resulting Android userspace will run on
Jaguar, or that the Intel graphics vendor stack has been replaced.
"""
import argparse
import gzip
import hashlib
import json
import pathlib
import re
import shlex
import shutil
import stat
import struct
import subprocess
import uuid
import zlib

KERNEL_HASH = '0887369d9e7c76ac22a8237fee0f5784f6f5a316c3928c7b1c440999a4e9de9c'
RECOVERY_HASH = '4f4490415d4db0721fa99ad10abd64b1b05c284b6c0e413907da948561de8c9e'
ESP_TYPE = 'c12a7328-f81f-11d2-ba4b-00a0c93ec93b'
REQUIRED = {'boot_a', 'init_boot_a', 'vendor_boot_a', 'vbmeta_a', 'super', 'userdata', 'GBRUNCH', 'GBVENDOR', 'GBLOG'}


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def regular(path):
    require(path.is_file() and not path.is_symlink(), f'Expected regular, non-symlink input: {path}')
    return path.resolve()


def partitions(path):
    with path.open('rb') as f:
        f.seek(512)
        h = bytearray(f.read(512))
        require(h[:8] == b'EFI PART', 'Expected raw GPT image (not QCOW2 or ZIP)')
        hs, crc = struct.unpack_from('<II', h, 12)
        require(92 <= hs <= 512, 'Invalid GPT header size')
        struct.pack_into('<I', h, 16, 0)
        require(zlib.crc32(h[:hs]) == crc, 'GPT header CRC mismatch')
        lba, count, size, crc = struct.unpack_from('<QIII', h, 72)
        require(0 < count <= 4096 and 128 <= size <= 4096, 'Invalid GPT table dimensions')
        f.seek(lba * 512)
        table = f.read(count * size)
        require(len(table) == count * size and zlib.crc32(table) == crc, 'GPT table CRC mismatch')
    out = {}
    for i in range(count):
        e = table[i*size:(i+1)*size]
        if not any(e[:16]):
            continue
        first, last = struct.unpack_from('<QQ', e, 32)
        name = e[56:128].decode('utf-16le').rstrip('\0')
        require(name not in out and first <= last and (last + 1)*512 <= path.stat().st_size, 'Invalid or duplicate GPT partition')
        out[name] = {'type': str(uuid.UUID(bytes_le=e[:16])), 'guid': str(uuid.UUID(bytes_le=e[16:32])), 'offset': first*512, 'bytes': (last-first+1)*512}
    require(REQUIRED <= set(out), 'Not a complete GBRUNCH compatibility image; missing: '+', '.join(sorted(REQUIRED-set(out))))
    return out


def cpio_entry(name, data, mode, inode):
    name = name.encode() + b'\0'
    v = [inode, mode, 0, 0, 1, 0, len(data), 0, 0, 0, 0, len(name), 0]
    a = b'070701' + b''.join(f'{x:08x}'.encode() for x in v) + name
    return a + bytes(-len(a)%4) + data + bytes(-len(data)%4)


def strip_early_modules(raw):
    # Keep original archive records byte-for-byte, including owners, symlinks,
    # and device nodes. Drop only entries inside lib/modules. Archive alignment
    # remains valid because every retained record is a multiple of four bytes.
    pos = 0
    result = bytearray()
    names = set()
    removed = 0
    archives = 0
    while pos < len(raw):
        if raw[pos] == 0:
            pos += 1
            continue
        require(pos % 4 == 0 and raw[pos:pos+6] in (b'070701', b'070702'), f'Unexpected CPIO record at {pos}')
        start = pos
        fields = [int(raw[pos+6+8*i:pos+14+8*i], 16) for i in range(13)]
        size, nlen = fields[6], fields[11]
        require(nlen > 0 and pos+110+nlen <= len(raw), 'Malformed CPIO name')
        n = raw[pos+110:pos+110+nlen]
        require(n.endswith(b'\0'), 'Unterminated CPIO name')
        name = n[:-1].decode('utf-8').removeprefix('./').lstrip('/')
        data = (pos+110+nlen+3)&~3
        pos = (data+size+3)&~3
        require(pos <= len(raw), 'Truncated CPIO record')
        require('..' not in pathlib.PurePosixPath(name).parts, 'Unsafe CPIO path')
        if name.startswith('lib/modules/') or name == 'lib/modules':
            removed += 1
            continue
        result.extend(raw[start:pos])
        names.add(name)
        if name == 'TRAILER!!!':
            archives += 1
    require(archives > 0 and 'init' in names and 'first_stage_ramdisk/fstab.android-desktop' in names, 'Expected original Android init and GBRUNCH first-stage fstab')
    require(removed > 0, 'No early module records found: unexpected input ramdisk')
    files = [('lib/modules', b'', stat.S_IFDIR|0o755)]
    files += [('lib/modules/'+n, b'\n', stat.S_IFREG|0o644) for n in ('modules.load','modules.load.recovery','modules.dep','modules.alias','modules.softdep','modules.options')]
    files += [('TRAILER!!!', b'', 0)]
    for i,(n,d,m) in enumerate(files):
        result.extend(cpio_entry(n,d,m,990000+i))
    return bytes(result), removed, archives


def bootargs(ps4, android, guid):
    # Keep proven PS4 hardware parameters. Android properties come only from
    # the existing compatibility manifest, never from the BusyBox recovery.
    ps4_words = shlex.split(ps4)
    android_words = shlex.split(android)
    drop = {'BOOT_IMAGE','root','rootfstype','rootflags','rootwait','rootdelay','init','rdinit','console','earlycon','earlyprintk','panic','loglevel','quiet','splash','bootconfig','ignore_loglevel','printk.devkmsg'}
    words = [w for w in ps4_words if w.split('=',1)[0] not in drop and not w.startswith('androidboot.')]
    props = [w for w in android_words if w.startswith('androidboot.') and not w.startswith(('androidboot.boot_devices=','androidboot.boot_part_uuid=','androidboot.init_log_level='))]
    require('androidboot.init_rc=/oem/init.gbrunch.rc' in props, 'Expected known GBRUNCH normal-boot init configuration')
    require('androidboot.slot_suffix=_a' in props, 'Expected slot A')
    require(any(w.startswith('androidboot.vbmeta.digest=') for w in props), 'Missing original vbmeta digest')
    props += ['androidboot.boot_part_uuid='+guid,'androidboot.init_log_level=debug']
    words += ['rdinit=/init','console=tty0','panic=0','loglevel=7','ignore_loglevel','printk.devkmsg=on'] + props
    require(all(re.fullmatch(r'[!-~]+', w) for w in words), 'Unsupported whitespace/control characters in boot arguments')
    return ' '.join(words)+'\n'


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--image', required=True, type=pathlib.Path, help='Existing GBRUNCH native raw compatibility image, not stock recovery')
    p.add_argument('--manifest', type=pathlib.Path, help='Default: IMAGE.manifest.json')
    p.add_argument('--kernel', required=True, type=pathlib.Path)
    p.add_argument('--ps4-cmdline', required=True, type=pathlib.Path, help='Saved /proc/cmdline from working build #17')
    p.add_argument('--out', required=True, type=pathlib.Path, help='New local output directory')
    a = p.parse_args()
    image, kernel = regular(a.image), regular(a.kernel)
    manifest = json.loads(regular(a.manifest or a.image.with_name(a.image.name+'.manifest.json')).read_text())
    require(manifest.get('format') == 'raw' and manifest.get('original_raw_sha256') == RECOVERY_HASH, 'Unexpected GBRUNCH image provenance')
    require(isinstance(manifest.get('cmdline'), str), 'Missing native assembler command line')
    require(shutil.which('mcopy'), 'mtools/mcopy is required on the laptop')
    require(not a.out.exists() and not a.out.is_symlink() and a.out.parent.is_dir(), 'Output must be a new directory under an existing parent')
    require(sha(kernel) == KERNEL_HASH, 'Not the hardware-tested kernel #17')
    require(manifest.get('output_sha256') == sha(image), 'Compatibility image differs from assembler manifest')
    parts = partitions(image)
    esp = [v for v in parts.values() if v['type']==ESP_TYPE]
    require(len(esp)==1, 'Expected one EFI system partition')
    original = subprocess.check_output(['mcopy','-i',f'{image}@@{esp[0]["offset"]}','::/EFI/GBRUNCH/initrd.gz','-'])
    raw, removed, archives = strip_early_modules(gzip.decompress(original))
    packed = gzip.compress(raw, compresslevel=9, mtime=0)
    k = kernel.read_bytes()
    require(k[0x202:0x206] == b'HdrS', 'Invalid Linux boot header')
    cmd = bootargs(regular(a.ps4_cmdline).read_text(), manifest['cmdline'], parts['boot_a']['guid'])
    limit = struct.unpack_from('<I',k,0x238)[0]
    require(len(cmd.encode()) < limit, f'Command line exceeds kernel limit {limit}')
    # Do not silently claim that the original loader can accept arbitrary sizes.
    require(len(packed) <= 64*1024*1024, 'Ramdisk exceeds prior 64 MiB loader candidate limit; review actual loader capacity')
    a.out.mkdir()
    shutil.copyfile(kernel,a.out/'bzImage')
    (a.out/'initramfs.cpio.gz').write_bytes(packed)
    (a.out/'bootargs.txt').write_text(cmd)
    (a.out/'vram.txt').write_text('1024\n')
    (a.out/'GB01.json').write_text(json.dumps({'scope':'first native Android boot attempt, untested; not desktop-ready','kernel_sha256':KERNEL_HASH,'source_image_sha256':manifest['output_sha256'],'boot_part_uuid':parts['boot_a']['guid'],'early_module_records_removed':removed,'original_cpio_archives':archives,'initramfs_bytes':len(packed),'original_avb_and_fstab':'retained','late_vendor_modules':'not yet reconciled','cpu_isa':'unresolved','graphics':'Intel vendor userspace not replaced'},indent=2)+'\n')
    names=['bzImage','initramfs.cpio.gz','bootargs.txt','vram.txt','GB01.json']
    (a.out/'SHA256SUMS').write_text(''.join(f'{sha(a.out/n)}  {n}\n' for n in names))
    print('GB01 staged:',a.out)
    print('No disk written. Dedicated external OS disk is still required; retain recovery USB.')

if __name__ == '__main__':
    main()
