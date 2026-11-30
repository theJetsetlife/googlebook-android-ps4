#!/usr/bin/env python3
"""Validate the resolved ACK config against explicit PS4 profile requirements."""
import argparse
import re
from pathlib import Path

def parse(path):
    values = {}
    for line in path.read_text().splitlines():
        match = re.fullmatch(r'CONFIG_(\w+)=(.*)', line)
        if match:
            values[match[1]] = match[2]
        else:
            match = re.fullmatch(r'# CONFIG_(\w+) is not set', line)
            if match:
                values[match[1]] = 'n'
    return values

p = argparse.ArgumentParser(description=__doc__)
p.add_argument('config', type=Path)
p.add_argument('--android', action='store_true', help='Also enforce the Android-facing profile')
p.add_argument('--platform-fragment', type=Path, help='Also enforce the staged platform and firmware profile')
a = p.parse_args()
root = Path(__file__).resolve().parent
expected = parse(root / 'ps4-ack-hardware.cfg')
expected.update({'HPET_EMULATE_RTC': 'n', 'RANDOMIZE_MEMORY': 'n', 'HZ_1000': 'n'})
if a.android:
    expected.update(parse(root / 'ps4-ack-android.cfg'))
if a.platform_fragment:
    expected.update(parse(a.platform_fragment))
actual = parse(a.config)
errors = []
for name, value in expected.items():
    found = actual.get(name, 'n')
    if found != value:
        errors.append(f'CONFIG_{name}: expected {value}, got {found}')
if errors:
    raise SystemExit('Resolved configuration does not satisfy the profile:\n' + '\n'.join(errors))
print(f'Configuration satisfies {len(expected)} profile requirements.')
