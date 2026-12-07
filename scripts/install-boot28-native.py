#!/usr/bin/env python3
"""Install an assembled candidate only after an explicit device identity match."""
import argparse
import hashlib
import json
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
    info=json.loads(subprocess.check_output(['lsblk','--json','--bytes','--output','PATH,TYPE,TRAN,SERIAL,SIZE,MOUNTPOINTS',str(device)]))['blockdevices'][0]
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
    subprocess.run(['dd',f'if={image}',f'of={device}','bs=8M','conv=fsync','status=progress'],check=True)
    digest=hashlib.sha256()
    with device.open('rb',buffering=0) as stream:
        remaining=expected['bytes']
        while remaining:
            chunk=stream.read(min(8*1024*1024,remaining))
            if not chunk:
                raise SystemExit('Short device readback')
            digest.update(chunk)
            remaining-=len(chunk)
    if digest.hexdigest()!=expected['sha256']:
        raise SystemExit('Device readback hash mismatch')
    print('Installation and readback verified. Load the external boot bundle through the PS4 payload loader.')
if __name__=='__main__':
    main()
