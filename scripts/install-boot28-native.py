#!/usr/bin/env python3
"""Install an assembled candidate only after an explicit device identity match."""
import argparse
import hashlib
import json
import os
import stat
from pathlib import Path
import subprocess

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--candidate',type=Path,required=True)
    parser.add_argument('--device',type=Path,required=True)
    parser.add_argument('--expected-serial',required=True)
    parser.add_argument('--erase-and-install',action='store_true',required=True)
    args=parser.parse_args()
    device=args.device.resolve(strict=True)
    if not device.is_block_device():
        raise SystemExit('Destination must be a block device')
    info=json.loads(subprocess.check_output(['lsblk','--tree','--json','--bytes','--output','PATH,TYPE,TRAN,SERIAL,SIZE,MOUNTPOINTS',str(device)]))['blockdevices'][0]
    if info['type']!='disk' or info['tran']!='usb' or info['serial']!=args.expected_serial:
        raise SystemExit('Destination must match the explicitly supplied USB disk serial')
    def mounted(node):
        return any(node.get('mountpoints') or []) or any(mounted(c) for c in node.get('children',[]))
    if mounted(info):
        raise SystemExit('Unmount all destination filesystems before installation')
    manifest=json.loads((args.candidate/'candidate.json').read_text())
    name='BOOT28-PS4-native.raw'
    image=args.candidate/name
    expected=manifest['artifacts'][name]
    if int(info['size']) < expected['bytes']:
        raise SystemExit('Destination is too small')
    with image.open('rb') as stream:
        if hashlib.file_digest(stream,'sha256').hexdigest()!=expected['sha256']:
            raise SystemExit('Candidate hash mismatch')
    try:
        disk = device.open('r+b', buffering=0)
        bus = None
    except PermissionError:
        # UDisks performs its own polkit authorization and supplies an open fd.
        from gi.repository import Gio, GLib
        bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
        object_path = '/org/freedesktop/UDisks2/block_devices/' + device.name
        reply, descriptors = bus.call_with_unix_fd_list_sync(
            'org.freedesktop.UDisks2', object_path,
            'org.freedesktop.UDisks2.Block', 'OpenDevice',
            GLib.Variant('(sa{sv})', ('rw', {})), GLib.VariantType.new('(h)'),
            Gio.DBusCallFlags.NONE, 120000, None, None)
        fd = descriptors.get(reply.unpack()[0])
        if not stat.S_ISBLK(os.fstat(fd).st_mode) or os.fstat(fd).st_rdev != device.stat().st_rdev:
            os.close(fd)
            raise SystemExit('Authorized descriptor differs from selected device')
        disk = os.fdopen(fd, 'r+b', buffering=0)
    digest=hashlib.sha256()
    with disk, image.open('rb') as source:
        written = 0
        while chunk := source.read(8*1024*1024):
            view = memoryview(chunk)
            while view:
                count = disk.write(view)
                if not count:
                    raise SystemExit('Short device write')
                view = view[count:]
            written += len(chunk)
            if written % (512*1024*1024) == 0:
                print(f'Written {written}/{expected["bytes"]} bytes', flush=True)
        os.fsync(disk.fileno())
        disk.seek(0)
        remaining=expected['bytes']
        while remaining:
            chunk=disk.read(min(8*1024*1024,remaining))
            if not chunk:
                raise SystemExit('Short device readback')
            digest.update(chunk)
            remaining-=len(chunk)
    if digest.hexdigest()!=expected['sha256']:
        raise SystemExit('Device readback hash mismatch')
    if bus is not None:
        bus.call_sync('org.freedesktop.UDisks2', object_path,
                      'org.freedesktop.UDisks2.Block', 'Rescan',
                      GLib.Variant('(a{sv})', ({},)), None,
                      Gio.DBusCallFlags.NONE, 120000, None)
    else:
        subprocess.run(['blockdev', '--rereadpt', str(device)], check=True)
    print('Installation and readback verified. Load the external boot bundle through the PS4 payload loader.')
if __name__=='__main__':
    main()
