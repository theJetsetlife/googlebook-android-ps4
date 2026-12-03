#!/usr/bin/env python3
"""Run an offline BOOT28 candidate with a fresh writable QEMU overlay."""
import argparse
import json
from pathlib import Path
import struct
import subprocess


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--candidate', type=Path, required=True)
    parser.add_argument('--kernel', type=Path, required=True)
    parser.add_argument('--initramfs', type=Path, required=True)
    parser.add_argument('--bootargs', type=Path, required=True)
    parser.add_argument('--avbtool', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--timeout', type=int, default=180)
    args = parser.parse_args()
    if args.timeout <= 0:
        parser.error('--timeout must be positive')
    raw = (args.candidate / 'BOOT28-development.raw').resolve(strict=True)
    vbmeta = (args.candidate / 'partitions/vbmeta_a.img').resolve(strict=True)
    for path in (raw, vbmeta, args.kernel, args.initramfs, args.bootargs, args.avbtool):
        if not path.is_file():
            parser.error(f'Expected regular file: {path}')
    with vbmeta.open('rb') as stream:
        header = stream.read(256)
    if len(header) != 256 or header[:4] != b'AVB0':
        parser.error('Invalid vbmeta header')
    auth_size, aux_size = struct.unpack_from('>QQ', header, 12)
    vbmeta_size = 256 + auth_size + aux_size
    if vbmeta_size > vbmeta.stat().st_size:
        parser.error('Truncated vbmeta structure')
    digest = subprocess.check_output([
        'python3', str(args.avbtool), 'calculate_vbmeta_digest',
        '--image', str(vbmeta), '--hash_algorithm', 'sha256'], text=True).strip()
    if len(digest) != 64 or any(c not in '0123456789abcdef' for c in digest):
        parser.error('Unexpected vbmeta digest output')
    replacements = {'androidboot.vbmeta.size': str(vbmeta_size),
                    'androidboot.vbmeta.hash_alg': 'sha256',
                    'androidboot.vbmeta.digest': digest}
    words = [word for word in args.bootargs.read_text().split()
             if word.split('=', 1)[0] not in replacements
             and not word.startswith('netconsole=')]
    words.extend(f'{key}={value}' for key, value in replacements.items())
    if 'console=ttyS0,115200' not in words:
        words.append('console=ttyS0,115200')
    command_line = ' '.join(words)
    if len(command_line.encode()) > 2047:
        parser.error('Boot arguments exceed BOOT28 kernel command-line limit')
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    (output / 'bootargs.txt').write_text(command_line + '\n')
    overlay = output / 'scratch.qcow2'
    subprocess.run(['qemu-img', 'create', '-f', 'qcow2', '-F', 'raw',
                    '-b', str(raw), str(overlay)], check=True)
    # QEMU numeric properties use decimal: Jaguar family 16h is 22, not 16.
    # The kernel ISA emulator deliberately requires AMD family 0x16.
    command = ['qemu-system-x86_64', '-machine', 'q35,accel=tcg',
               '-cpu', 'max,vendor=AuthenticAMD,family=22,model=0,stepping=1,-avx2,-bmi1,-bmi2,-fma,-vpclmulqdq,-gfni,-vaes,-avx512f,-avx512vl,-sha-ni,-adx',
               '-m', '4096', '-smp', '4', '-display', 'none', '-monitor', 'none',
               '-serial', 'stdio', '-no-reboot', '-nic', 'none',
               '-kernel', str(args.kernel.resolve()), '-initrd', str(args.initramfs.resolve()),
               '-append', command_line, '-drive', f'file={overlay},if=ide,index=0,format=qcow2']
    report = {'command': command, 'vbmeta_digest': digest, 'vbmeta_size': vbmeta_size,
              'raw_backing_opened_read_only_by_qemu': True,
              'physical_storage_written': False, 'boot_acceptance_established': False}
    (output / 'invocation.json').write_text(json.dumps(report, indent=2) + '\n')
    with (output / 'serial.log').open('x') as log:
        try:
            result = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=log,
                                    stderr=subprocess.STDOUT, timeout=args.timeout)
            report['qemu_exit_code'] = result.returncode
            report['timed_out'] = False
        except subprocess.TimeoutExpired:
            report['qemu_exit_code'] = None
            report['timed_out'] = True
    (output / 'result.json').write_text(json.dumps(report, indent=2) + '\n')
    print(f'QEMU observation finished; inspect {output / "serial.log"}. No boot success inferred.')


if __name__ == '__main__':
    main()
