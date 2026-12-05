#!/usr/bin/env python3
"""Check that TCG preserves AES-NI while masking VEX.128 VAES."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--qemu', default='qemu-system-x86_64')
    parser.add_argument('--report', type=Path, required=True)
    parser.add_argument('--timeout', type=int, default=15,
                        help='seconds allowed for QEMU startup and the tiny guest')
    args = parser.parse_args()
    if args.timeout <= 0:
        parser.error('--timeout must be positive')
    binary = shutil.which(args.qemu)
    if not binary:
        parser.error('QEMU binary not found')
    fixture = Path(__file__).resolve().parents[1] / 'tests/fixtures/vaes-cpuid-boot.S'
    cpu = 'qemu64,+aes,+avx,+xsave,-vaes'
    with tempfile.TemporaryDirectory(prefix='boot28-vaes-cpuid-') as tmp:
        root = Path(tmp)
        obj, boot, log = (root / name for name in ('boot.o', 'boot.img', 'debug.log'))
        subprocess.run(['as', '--32', '-o', str(obj), str(fixture)], check=True)
        subprocess.run(['ld', '-m', 'elf_i386', '-Ttext', '0x7c00',
                        '--oformat', 'binary', '-o', str(boot), str(obj)], check=True)
        command = [binary, '-accel', 'tcg', '-cpu', cpu,
                   '-m', '32', '-display', 'none', '-serial', 'none',
                   '-monitor', 'none', '-nic', 'none', '-no-reboot',
                   '-drive', f'file={boot},format=raw,if=floppy,readonly=on',
                   '-boot', 'a', '-debugcon', f'file:{log}',
                   '-device', 'isa-debug-exit,iobase=0xf4,iosize=0x04']
        timed_out = False
        try:
            result = subprocess.run(command, capture_output=True, timeout=args.timeout)
            code, stderr = result.returncode, result.stderr.decode(errors='replace')
        except subprocess.TimeoutExpired as error:
            timed_out, code = True, None
            stderr = (error.stderr or b'').decode(errors='replace')
        observed = log.read_text() if log.exists() else ''
        report = {'qemu': str(Path(binary).resolve()),
                  'qemu_sha256': hashlib.sha256(Path(binary).read_bytes()).hexdigest(),
                  'fixture_sha256': hashlib.sha256(fixture.read_bytes()).hexdigest(),
                  'cpu': cpu, 'timeout_seconds': args.timeout,
                  'timed_out': timed_out,
                  'exit_code': code, 'debug_output': observed, 'stderr': stderr,
                  'passed': code == 33 and observed == 'BAUUP',
                  'scope': 'TCG CPUID AES=1/VAES=0, legacy AESENCLAST succeeds, '
                           'VEX.128 and VEX.256 VAESDEC raise #UD; '
                           'no Android or PS4 acceptance'}
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, indent=2) + '\n')
        print(json.dumps(report, indent=2))
        return 0 if report['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
