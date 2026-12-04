#!/usr/bin/env python3
"""Inventory the generated dependency trees of the selected BOOT28 targets."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("checkout", type=Path)
parser.add_argument("targets", nargs="+")
args = parser.parse_args()
os.chdir(args.checkout)
ninja = ["prebuilts/build-tools/linux-x86/bin/ninja", "-f", "out/combined-aosp_cf_x86_64_pc.ninja"]
errors = set()
missing_inputs = set()
missing_modules = {}
counts = {}
# 'commands' includes actions already built. The Soong missing-dependency rule
# expands to echo <diagnostic> && false. 'inputs' lists the transitive leaves.
for tool in ["commands", "inputs"]:
    count = 0
    with subprocess.Popen([*ninja, "-t", tool, *args.targets], stdout=subprocess.PIPE) as proc:
        for raw in proc.stdout:
            line = os.fsdecode(raw).rstrip("\n")
            count += 1
            if tool == "inputs":
                if not os.path.exists(line):
                    missing_inputs.add(line)
            elif line.startswith("prebuilts/build-tools/path/linux-x86/echo ") and line.rstrip().endswith("&& false"):
                match = re.search(r"module (\S+) missing dependencies: (.*?)['\s]*&& false$", line)
                if match:
                    missing_modules.setdefault(match[1], set()).update(s.strip() for s in match[2].split(","))
                else:
                    errors.add(line)
        if proc.wait():
            sys.exit(f"Ninja {tool} failed; inventory is incomplete")
    counts[tool] = count
report = {"targets": args.targets, "counts": counts, "missing_modules": {k: sorted(v) for k, v in sorted(missing_modules.items())},
          "missing_input_files": sorted(missing_inputs), "other_soong_errors": sorted(errors)}
print(json.dumps(report, indent=2))
sys.exit(int(bool(missing_modules or missing_inputs or errors)))
