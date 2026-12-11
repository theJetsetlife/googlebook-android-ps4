#!/usr/bin/env python3
"""Check that every option in the merge fragments survived into the resolved kernel .config.

usage: check-kernel-fragments.py CONFIG FRAGMENT [FRAGMENT ...]

`make olddefconfig` silently drops an option whose dependencies are not met, and the kernel then builds without it.
Each `CONFIG_X=value` line must appear unchanged in CONFIG; each `# CONFIG_X is not set` line must be unset or
absent. Any difference is listed and the exit status is 1.
"""
import re
import sys


def parse(path):
    wanted, unset = {}, set()
    for line in open(path):
        line = line.strip()
        match = re.match(r"^CONFIG_([A-Za-z0-9_]+)=(.*)$", line)
        if match:
            wanted[match.group(1)] = match.group(2)
            continue
        match = re.match(r"^# CONFIG_([A-Za-z0-9_]+) is not set$", line)
        if match:
            unset.add(match.group(1))
    return wanted, unset


def main(argv):
    if len(argv) < 3:
        sys.exit(__doc__)
    config, _ = parse(argv[1])
    failures = []
    for fragment in argv[2:]:
        wanted, unset = parse(fragment)
        for key, value in sorted(wanted.items()):
            if config.get(key) != value:
                failures.append("%s: CONFIG_%s=%s requested, resolved %s" % (
                    fragment.rsplit("/", 1)[-1], key, value, config.get(key, "not set")))
        for key in sorted(unset):
            if key in config:
                failures.append("%s: CONFIG_%s must be unset, resolved %s" % (
                    fragment.rsplit("/", 1)[-1], key, config[key]))
    for item in failures:
        print("MISSING", item)
    print("fragments checked: %d, failures: %d" % (len(argv) - 2, len(failures)))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
