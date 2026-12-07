#!/usr/bin/env python3
"""Grow BOOT28 userdata to the USB disk capacity while preserving partition IDs.

Run once without --apply to back up the four tail partitions and validate the
new GPT in --work-dir. Repeat with --apply only for an explicitly authorized
disk. UDisks handles device authorization, rescanning, and ext4 resizing.
"""
import argparse
import hashlib
import json
import os
import struct
import subprocess
import uuid
from pathlib import Path
from gi.repository import Gio, GLib
parser = argparse.ArgumentParser()
parser.add_argument('--apply', action='store_true')
parser.add_argument('--device', required=True)
parser.add_argument('--expected-serial', required=True)
parser.add_argument('--work-dir', required=True)
args = parser.parse_args()
workspace = Path(args.work_dir)
workspace.mkdir(parents=True, exist_ok=True)
if not args.apply and (workspace / 'plan.json').exists():
    raise SystemExit('A prepared plan already exists; use --apply or a new work directory')
stable = Path(args.device)
if stable.parent != Path('/dev/disk/by-id') or not stable.is_symlink():
    raise SystemExit('Select a stable /dev/disk/by-id device symlink')
device = stable.resolve(strict=True)
info = json.loads(subprocess.check_output(['lsblk', '--tree', '--json', '--bytes', '-o', 'PATH,TYPE,SERIAL,TRAN,SIZE,MOUNTPOINTS', str(device)]))['blockdevices'][0]
if not (info['serial'] == args.expected_serial and info['type'] == 'disk' and (info['tran'] == 'usb')):
    raise SystemExit('Safety or integrity check failed')

def mounted(node):
    return any(node.get('mountpoints') or []) or any((mounted(child) for child in node.get('children', [])))
if not not mounted(info):
    raise SystemExit('Mounted partitions')
if not int((Path('/sys/class/block') / device.name / 'queue/logical_block_size').read_text()) == 512:
    raise SystemExit('512-byte sectors required')
system_bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
block_object = '/org/freedesktop/UDisks2/block_devices/' + device.name
reply, descriptors = system_bus.call_with_unix_fd_list_sync('org.freedesktop.UDisks2', block_object, 'org.freedesktop.UDisks2.Block', 'OpenDevice', GLib.Variant('(sa{sv})', ('rw' if args.apply else 'r', {})), GLib.VariantType.new('(h)'), Gio.DBusCallFlags.NONE, 120000, None, None)
fd = descriptors.get(reply.unpack()[0])
if not os.fstat(fd).st_rdev == device.stat().st_rdev:
    raise SystemExit('Safety or integrity check failed')
with os.fdopen(fd, 'r+b' if args.apply else 'rb', buffering=0) as disk:
    disk.seek(512)
    header = disk.read(512)
    if not header[:8] == b'EFI PART':
        raise SystemExit('Safety or integrity check failed')
    alternate_lba = struct.unpack_from('<Q', header, 32)[0]
    first_usable = struct.unpack_from('<Q', header, 40)[0]
    entries_lba, entry_count, entry_size = struct.unpack_from('<QII', header, 72)
    disk.seek(entries_lba * 512)
    table = disk.read(entry_count * entry_size)
    parts = []
    for index in range(entry_count):
        entry = table[index * entry_size:(index + 1) * entry_size]
        if not any(entry[:16]):
            continue
        start, last_usable, flags = struct.unpack_from('<QQQ', entry, 32)
        parts.append(dict(number=index + 1, label=entry[56:128].decode('utf-16le').rstrip('\x00'), start=start, end=last_usable, flags=flags, type=str(uuid.UUID(bytes_le=entry[:16])), guid=str(uuid.UUID(bytes_le=entry[16:32]))))
    if not args.apply:
        disk.seek(0)
        (workspace / 'primary-before.bin').write_bytes(disk.read(first_usable * 512))
        for name, offset_lba in [('alternate-before.bin', alternate_lba - 32), ('physical-end-before.bin', info['size'] // 512 - 33)]:
            disk.seek(offset_lba * 512)
            (workspace / name).write_bytes(disk.read(33 * 512))
        model = workspace / 'layout-model.raw'
        with model.open('wb') as stream:
            stream.truncate(info['size'])
            stream.seek(0)
            stream.write((workspace / 'primary-before.bin').read_bytes())
            stream.seek((alternate_lba - 32) * 512)
            stream.write((workspace / 'alternate-before.bin').read_bytes())
        moved = [partition for partition in parts if partition['label'] in ('ota_recovery_b', 'GBRUNCH', 'GBVENDOR', 'GBLOG')]
        if not len(moved) == 4:
            raise SystemExit('Safety or integrity check failed')
        last_usable = info['size'] // 512 - 34
        tail_start = (last_usable + 1 - sum((partition['end'] - partition['start'] + 1 for partition in moved))) // 2048 * 2048
        oldparts = [dict(partition) for partition in parts]
        userdata = next((partition for partition in parts if partition['label'] == 'userdata'))
        if not userdata['number'] == 1:
            raise SystemExit('Safety or integrity check failed')
        if not not [partition for partition in parts if partition['start'] > userdata['end'] and partition not in moved]:
            raise SystemExit('Safety or integrity check failed')
        if tail_start - 1 < userdata['end']:
            raise SystemExit('Insufficient space to grow userdata without shrinking it')
        userdata['end'] = tail_start - 1
        for partition in moved:
            sector_count = partition['end'] - partition['start'] + 1
            partition['start'] = tail_start
            partition['end'] = tail_start + sector_count - 1
            tail_start += sector_count
        command = ['sgdisk', '--move-second-header'] + [f"--delete={partition['number']}" for partition in [userdata] + moved]
        for partition in [userdata] + moved:
            index = partition['number']
            command += [f"--new={index}:{partition['start']}:{partition['end']}", f"--typecode={index}:{partition['type']}", f"--partition-guid={index}:{partition['guid']}", f"--change-name={index}:{partition['label']}", f"--attributes={index}:=:0x{partition['flags']:016x}"]
        subprocess.run(command + [str(model)], check=True, stdout=subprocess.DEVNULL)
        subprocess.run(['sgdisk', '--verify', str(model)], check=True)
        with model.open('rb') as stream:
            stream.seek(512)
            new_header = stream.read(512)
            stream.seek(struct.unpack_from('<Q', new_header, 72)[0] * 512)
            new_table = stream.read(entry_count * entry_size)
            for partition in parts:
                if not struct.unpack_from('<QQ', new_table, (partition['number'] - 1) * entry_size + 32) == (partition['start'], partition['end']):
                    raise SystemExit('Safety or integrity check failed')
        for partition in moved:
            old_partition = next((original for original in oldparts if original['number'] == partition['number']))
            disk.seek(old_partition['start'] * 512)
            remaining = (old_partition['end'] - old_partition['start'] + 1) * 512
            image = workspace / (partition['label'] + '.img')
            digest = hashlib.sha256()
            with image.open('wb') as stream:
                while remaining:
                    block = disk.read(min(8 * 1024 * 1024, remaining))
                    if not block:
                        raise SystemExit('Safety or integrity check failed')
                    stream.write(block)
                    digest.update(block)
                    remaining -= len(block)
            partition['sha256'] = digest.hexdigest()
        plan = dict(device=str(stable), serial=info['serial'], capacity=info['size'], old_alternate_lba=alternate_lba, first_usable=first_usable, old_partitions=oldparts, new_partitions=parts, moved=moved, userdata_bytes=(userdata['end'] - userdata['start'] + 1) * 512)
        (workspace / 'plan.json').write_text(json.dumps(plan, indent=2) + '\n')
        print('Prepared userdata size', plan['userdata_bytes'], 'bytes', flush=True)
    else:
        plan = json.loads((workspace / 'plan.json').read_text())
        if plan['serial'] != args.expected_serial or plan['capacity'] != info['size']:
            raise SystemExit('Growth plan does not match the selected drive')
        disk.seek(0)
        if not disk.read(plan['first_usable'] * 512) == (workspace / 'primary-before.bin').read_bytes():
            raise SystemExit('GPT changed after preparation')

        def write_all(data):
            view = memoryview(data)
            while view:
                written = disk.write(view)
                if not written:
                    raise SystemExit('Safety or integrity check failed')
                view = view[written:]
        for partition in plan['moved']:
            image = workspace / (partition['label'] + '.img')
            with image.open('rb') as source:
                if not hashlib.file_digest(source, 'sha256').hexdigest() == partition['sha256']:
                    raise SystemExit('Safety or integrity check failed')
                source.seek(0)
                disk.seek(partition['start'] * 512)
                while (block := source.read(8 * 1024 * 1024)):
                    write_all(block)
            os.fsync(disk.fileno())
            disk.seek(partition['start'] * 512)
            digest = hashlib.sha256()
            remaining = image.stat().st_size
            while remaining:
                block = disk.read(min(8 * 1024 * 1024, remaining))
                if not block:
                    raise SystemExit('Safety or integrity check failed')
                digest.update(block)
                remaining -= len(block)
            if not digest.hexdigest() == partition['sha256']:
                raise SystemExit('Safety or integrity check failed')
            print('Relocated and verified', partition['label'], flush=True)
        with (workspace / 'layout-model.raw').open('rb') as stream:
            stream.seek(plan['capacity'] - 33 * 512)
            disk.seek(plan['capacity'] - 33 * 512)
            write_all(stream.read(33 * 512))
            os.fsync(disk.fileno())
            stream.seek(0)
            disk.seek(0)
            write_all(stream.read(plan['first_usable'] * 512))
            os.fsync(disk.fileno())
        print('GPT committed; userdata partition expanded', flush=True)
if args.apply:
    system_bus.call_sync('org.freedesktop.UDisks2', block_object, 'org.freedesktop.UDisks2.Block', 'Rescan', GLib.Variant('(a{sv})', ({},)), None, Gio.DBusCallFlags.NONE, 120000, None)
    print('Kernel partition table rescanned', flush=True)
if args.apply:
    filesystem_object = '/org/freedesktop/UDisks2/block_devices/' + device.name + '1'
    for method, parameters in [('Repair', GLib.Variant('(a{sv})', ({},))), ('Resize', GLib.Variant('(ta{sv})', (plan['userdata_bytes'], {}))), ('Repair', GLib.Variant('(a{sv})', ({},))), ('Check', GLib.Variant('(a{sv})', ({},)))]:
        result = system_bus.call_sync('org.freedesktop.UDisks2', filesystem_object, 'org.freedesktop.UDisks2.Filesystem', method, parameters, None, Gio.DBusCallFlags.NONE, 1800000, None)
        if method in ('Repair', 'Check'):
            if not result.unpack()[0]:
                raise SystemExit(method + ' failed')
        print('Filesystem', method, 'completed', flush=True)
