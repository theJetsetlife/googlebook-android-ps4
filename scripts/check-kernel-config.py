#!/usr/bin/env python3
"""Fail on dropped, modular or overridden kernel profile settings."""
import json
import pathlib
import re
import sys

if len(sys.argv) < 3:
    sys.exit("usage: check-kernel-config.py .config fragment.cfg [fragment.cfg ...]")
actual = {}
for line in pathlib.Path(sys.argv[1]).read_text().splitlines():
    disabled = re.fullmatch(r"# (CONFIG_\w+) is not set", line)
    if disabled:
        actual[disabled[1]] = "n"
    elif re.match(r"^CONFIG_\w+=", line):
        name, value = line.split("=", 1)
        actual[name] = value

expected = {}
for fragment in sys.argv[2:]:
    for n, line in enumerate(pathlib.Path(fragment).read_text().splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split(None, 2)
        if len(parts) < 2 or not re.fullmatch(r"CONFIG_\w+", parts[1]):
            sys.exit(f"{fragment}:{n}: malformed option")
        op, name = parts[:2]
        if op in ("enable", "disable") and len(parts) == 2:
            value = "y" if op == "enable" else "n"
        elif op in ("set-val", "set-str") and len(parts) == 3:
            value = json.dumps(parts[2]) if op == "set-str" else parts[2]
        else:
            sys.exit(f"{fragment}:{n}: malformed action")
        # The last fragment wins, as in scripts/config.
        expected[name] = value

bad = []
for name, want in expected.items():
    got = actual.get(name, "n")
    if got != want:
        bad.append(f"{name}: expected {want}, got {got}")
if bad:
    sys.exit("Kernel configuration contract failed:\n" + "\n".join(bad))
print(f"Kernel configuration contract passed ({len(expected)} options)")
