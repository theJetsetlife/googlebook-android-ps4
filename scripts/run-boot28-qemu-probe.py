#!/usr/bin/env python3
"""Run an offline BOOT28 candidate with a fresh writable QEMU overlay.

Profiles (--profile):
  legacy-max      The original probe command, unchanged and still the default:
                  TCG, "max" CPU minus a short feature list, 4 vCPUs, no network.
  jaguar-strict   TCG only. CPU built up from qemu64 with the explicit Jaguar
                  feature list in scripts/qemu/jaguar-cpu-profiles.json, 8 cores,
                  no SMT. Use for instruction-set and CPU-detection validation.
  fast            KVM when /dev/kvm is usable (host CPU, NOT Jaguar-faithful),
                  otherwise TCG with the strict Jaguar CPU. Use for rapid Android
                  userspace iteration; it establishes nothing about Jaguar ISA.

Optional diagnostics for any profile: --qmp (UNIX socket in the output
directory), --gdb PORT (127.0.0.1 only), --adb-port PORT (restricted user
networking; only 127.0.0.1:PORT is forwarded to guest TCP 5555, and the guest
has no other network access), --virtio-gpu. None of these change the candidate
image; QEMU writes only the per-run QCOW2 overlay.
"""
import argparse
import json
import os
from pathlib import Path
import struct
import subprocess

PROFILE_FILE = Path(__file__).resolve().parent / 'qemu' / 'jaguar-cpu-profiles.json'
LEGACY_CPU = ('max,vendor=AuthenticAMD,family=22,model=0,stepping=1,-avx2,-bmi2,-fma,'
              '-vpclmulqdq,-gfni,-vaes,-avx512f,-avx512vl,-sha-ni,-adx')


def jaguar_cpu(variant):
    profile = json.loads(PROFILE_FILE.read_text())
    if variant not in profile['variants']:
        raise SystemExit(f'Unknown Jaguar CPU variant {variant!r}; '
                         f'choose from {sorted(profile["variants"])}')
    v = profile['variants'][variant]
    parts = [profile['base_model'], *profile['base_properties'],
             f'model={v["model"]}', f'stepping={v["stepping"]}', *profile['features']]
    topo = profile['topology']
    return ','.join(parts), topo


def kvm_usable():
    return os.access('/dev/kvm', os.R_OK | os.W_OK)


def build_machine(args, output):
    """Return (qemu argument list, profile report) for the selected profile."""
    env_note = None
    if args.profile == 'legacy-max':
        accel, cpu = 'tcg', LEGACY_CPU
        smp = ['-smp', str(args.smp or 4)]
    else:
        strict_cpu, topo = jaguar_cpu(args.cpu_variant)
        cores = args.smp or topo['cores']
        smp = ['-smp', f'{cores},sockets={topo["sockets"]},cores={cores},threads={topo["threads"]}']
        if args.profile == 'jaguar-strict':
            accel, cpu = 'tcg', strict_cpu
        elif kvm_usable() and not args.force_tcg:
            accel, cpu = 'kvm', 'host'
            env_note = ('KVM with the host CPU: instructions run natively whatever CPUID '
                        'reports, so this run says nothing about Jaguar ISA compatibility '
                        'or the kernel ISA emulator.')
        else:
            accel, cpu = 'tcg', strict_cpu
    command = ['qemu-system-x86_64', '-machine', f'q35,accel={accel}', '-cpu', cpu,
               '-m', str(args.memory), *smp, '-display', 'none', '-monitor', 'none',
               '-serial', 'stdio', '-no-reboot']
    if args.adb_port:
        command += ['-netdev', f'user,id=adbnet,restrict=on,'
                               f'hostfwd=tcp:127.0.0.1:{args.adb_port}-:5555',
                    '-device', 'virtio-net-pci,netdev=adbnet']
    else:
        command += ['-nic', 'none']
    if args.virtio_gpu:
        command += ['-device', 'virtio-gpu-pci']
    if args.qmp:
        command += ['-qmp', f'unix:{output / "qmp.sock"},server=on,wait=off']
    if args.gdb:
        command += ['-gdb', f'tcp:127.0.0.1:{args.gdb}']
    report = {'profile': args.profile, 'accel': accel, 'cpu': cpu,
              'cpu_variant': None if args.profile == 'legacy-max' else args.cpu_variant,
              'jaguar_isa_faithful': accel == 'tcg' and args.profile != 'legacy-max',
              'adb_forward': f'127.0.0.1:{args.adb_port}->guest:5555' if args.adb_port else None,
              'qmp_socket': str(output / 'qmp.sock') if args.qmp else None,
              'gdb_stub': f'127.0.0.1:{args.gdb}' if args.gdb else None,
              'virtio_gpu': bool(args.virtio_gpu)}
    if env_note:
        report['note'] = env_note
    return command, report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--candidate', type=Path, required=True)
    parser.add_argument('--kernel', type=Path, required=True)
    parser.add_argument('--initramfs', type=Path, required=True)
    parser.add_argument('--bootargs', type=Path, required=True)
    parser.add_argument('--avbtool', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--timeout', type=int, default=180)
    parser.add_argument('--profile', choices=('legacy-max', 'jaguar-strict', 'fast'),
                        default='legacy-max')
    parser.add_argument('--cpu-variant', default='generic',
                        help='Jaguar CPU variant from scripts/qemu/jaguar-cpu-profiles.json')
    parser.add_argument('--smp', type=int, help='vCPU count (default 4 for legacy-max, 8 otherwise)')
    parser.add_argument('--memory', type=int, default=4096, help='Guest RAM in MiB')
    parser.add_argument('--force-tcg', action='store_true', help='fast profile: never use KVM')
    parser.add_argument('--adb-port', type=int, help='Forward 127.0.0.1:PORT to guest TCP 5555')
    parser.add_argument('--qmp', action='store_true', help='QMP UNIX socket in the output directory')
    parser.add_argument('--gdb', type=int, metavar='PORT', help='GDB stub on 127.0.0.1:PORT')
    parser.add_argument('--virtio-gpu', action='store_true')
    parser.add_argument('--qemu-module-dir', type=Path,
                        help='Directory of QEMU modules, e.g. an extracted hw-display-virtio-gpu')
    parser.add_argument('--dry-run', action='store_true',
                        help='Validate inputs, write invocation.json, do not create an overlay or run QEMU')
    args = parser.parse_args()
    if args.timeout <= 0:
        parser.error('--timeout must be positive')
    for name in ('adb_port', 'gdb'):
        port = getattr(args, name)
        if port is not None and not 1024 <= port <= 65535:
            parser.error(f'--{name.replace("_", "-")} must be 1024-65535')
    if args.smp is not None and not 1 <= args.smp <= 8:
        parser.error('--smp must be 1-8 (the PS4 has eight cores)')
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
    # QEMU numeric properties use decimal: Jaguar family 16h is 22, not 16.
    # The kernel ISA emulator deliberately requires AMD family 0x16.
    machine, profile_report = build_machine(args, output)
    command = [*machine,
               '-kernel', str(args.kernel.resolve()), '-initrd', str(args.initramfs.resolve()),
               '-append', command_line, '-drive', f'file={overlay},if=ide,index=0,format=qcow2']
    env = dict(os.environ)
    if args.qemu_module_dir:
        env['QEMU_MODULE_DIR'] = str(args.qemu_module_dir.resolve(strict=True))
    report = {'command': command, 'vbmeta_digest': digest, 'vbmeta_size': vbmeta_size,
              **profile_report,
              'qemu_module_dir': env.get('QEMU_MODULE_DIR'),
              'raw_backing_opened_read_only_by_qemu': True,
              'physical_storage_written': False, 'boot_acceptance_established': False}
    (output / 'invocation.json').write_text(json.dumps(report, indent=2) + '\n')
    if args.dry_run:
        print(f'Dry run: command recorded in {output / "invocation.json"}; QEMU not started.')
        return
    subprocess.run(['qemu-img', 'create', '-f', 'qcow2', '-F', 'raw',
                    '-b', str(raw), str(overlay)], check=True)
    with (output / 'serial.log').open('x') as log:
        try:
            result = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=log,
                                    stderr=subprocess.STDOUT, timeout=args.timeout, env=env)
            report['qemu_exit_code'] = result.returncode
            report['timed_out'] = False
        except subprocess.TimeoutExpired:
            report['qemu_exit_code'] = None
            report['timed_out'] = True
    (output / 'result.json').write_text(json.dumps(report, indent=2) + '\n')
    print(f'QEMU observation finished; inspect {output / "serial.log"}. No boot success inferred.')


if __name__ == '__main__':
    main()
