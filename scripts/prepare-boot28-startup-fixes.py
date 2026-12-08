#!/usr/bin/env python3
"""Prepare native configuration replacements from locally authorized Ruby files."""
import argparse
import json
from pathlib import Path
import subprocess


def replace_once(text, original, replacement):
    if text.count(original) != 1:
        raise SystemExit(f'Expected one configuration anchor: {original!r}')
    return text.replace(original, replacement)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--vendor-tree', type=Path, required=True)
    parser.add_argument('--oem-image', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    replacements = {}

    def write(target, name, contents):
        destination = args.output / name
        destination.write_text(contents)
        replacements[target] = str(destination.resolve())

    ueventd = (args.vendor_tree / 'etc/ueventd.rc').read_text()
    ueventd = replace_once(ueventd, '/dev/nvram 0664 system\n',
                          '/dev/nvram 0664 system system\n')
    ueventd += '\n# Native ACK drivers are built in; Ruby modules have a different ABI.\nmodalias_handling disabled\n'
    write('etc/ueventd.rc', 'ueventd.rc', ueventd)
    fatcat = (args.vendor_tree / 'etc/ueventd/ueventd.fatcat.rc').read_text()
    write('etc/ueventd/ueventd.fatcat.rc', 'ueventd.fatcat.rc',
          replace_once(fatcat, 'modalias_handling enabled', 'modalias_handling disabled'))
    for name in ('init.insmod.common.cfg', 'init.insmod.cfg'):
        write('etc/' + name, name, '# Native ACK drivers are built in.\n')
    health_path = 'etc/init/android.hardware.health-service.android-desktop.rc'
    health = (args.vendor_tree / health_path).read_text()
    health = replace_once(health, '    #capabilities BLOCK_SUSPEND',
                          '    capabilities WAKE_ALARM BLOCK_SUSPEND')
    health = replace_once(health,
                          'service vendor.ec-battery-limits-setprop /vendor/bin/hw/ec_battery_limits\n',
                          'service vendor.ec-battery-limits-setprop /vendor/bin/hw/ec_battery_limits\n    disabled\n')
    write(health_path, 'health.rc', health)
    charge_path = 'etc/init/hal_desktop_charge_control_default.rc'
    charge = (args.vendor_tree / charge_path).read_text()
    write(charge_path, 'charge-control.rc',
          replace_once(charge, '    class hal', '    class hal\n    disabled'))
    inert_qemu = Path(__file__).resolve().parents[1] / 'device/sony/ps4/init/init.boot28-qemu-inert.rc'
    write('etc/init/init.boot28-qemu.rc', 'empty.rc', inert_qemu.read_text())
    native_init = Path(__file__).resolve().parents[1] / 'device/sony/ps4/init/init.boot28-ps4.rc'
    additions = {'etc/init/init.boot28-ps4.rc': str(native_init),
                 'odm/etc/sensors/hals.conf': str((args.output / 'hals.conf').resolve())}
    (args.output / 'hals.conf').write_text('# No additional ODM sensor sub-HALs on PS4.\n')
    original = subprocess.check_output(
        ['debugfs', '-R', 'cat /init.gbrunch.rc', str(args.oem_image)], text=True)
    excluded = {'import /system/etc/init/aoad.rc',
                'import /system/etc/init/ec_crash_collector.rc',
                'import /system/etc/init/timberslide.rc'}
    oem = '\n'.join(line for line in original.splitlines()
                    if line not in excluded and not line.lstrip().startswith('insmod ')) + '\n'
    (args.output / 'init.gbrunch.rc').write_text(oem)
    manifest = {'replacements': replacements, 'additions': additions,
                'oem_replacement': 'init.gbrunch.rc',
                'preserve_oem_file_metadata_and_selinux_label': True}
    (args.output / 'replacements.json').write_text(json.dumps(manifest, indent=2) + '\n')


if __name__ == '__main__':
    main()
