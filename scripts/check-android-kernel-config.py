#!/usr/bin/env python3
"""Compare a kernel .config with Android's required base configuration.

Android's kernel/configs project lists, per release and kernel version, the
options a device kernel must set (android-base.config). Userspace relies on
them: for example netd and system_server call synchronizeKernelRCU(), which
opens an AF_KEY socket and fails with EAFNOSUPPORT (-97) when CONFIG_NET_KEY is
off, and NetworkStatsService then crashes system_server.

Options the reference requires but the kernel tree no longer defines (removed
upstream, such as SCHED_DEBUG in 6.15) are reported separately when --kernel-tree
is given, so the remaining list is actionable.

    check-android-kernel-config.py --reference android-base.config \
        --config .config [--kernel-tree /path/to/ack] [--fragment out.config]

--fragment writes the actionable settings as a merge fragment.
Exit status is 1 when actionable mismatches remain.
"""

from __future__ import annotations

import argparse
from pathlib import Path
import re
import subprocess
import sys

NOT_SET = re.compile(r"#\s*(CONFIG_\w+) is not set")


def load(path: Path) -> dict[str, str]:
    values = {}
    for line in path.read_text().splitlines():
        line = line.strip()
        match = NOT_SET.fullmatch(line)
        if match:
            values[match.group(1)] = "n"
        elif line.startswith("CONFIG_") and "=" in line:
            key, value = line.split("=", 1)
            values[key] = value
    return values


def defined_symbols(tree: Path) -> set[str]:
    out = subprocess.run(["git", "-C", str(tree), "grep", "-h", "-E",
                          r"^\s*(menu)?config\s+\w+", "--", "*Kconfig*"],
                         capture_output=True, text=True)
    text = out.stdout
    if out.returncode not in (0, 1) or not text:
        text = ""
        for kconfig in tree.rglob("Kconfig*"):
            try:
                text += kconfig.read_text(errors="replace")
            except OSError:
                pass
    return {"CONFIG_" + m for m in re.findall(r"^\s*(?:menu)?config\s+(\w+)", text, re.M)}


def compare(required: dict[str, str], actual: dict[str, str]) -> list[tuple[str, str, str]]:
    problems = []
    for key, want in sorted(required.items()):
        have = actual.get(key, "n")
        if want == "n":
            if have != "n":
                problems.append((key, "n", have))
        elif want in ("y", "m"):
            if have not in ("y", "m"):
                problems.append((key, want, have))
        elif have != want:
            problems.append((key, want, have))
    return problems


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--reference", type=Path, required=True)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--kernel-tree", type=Path)
    parser.add_argument("--fragment", type=Path)
    args = parser.parse_args()

    required = load(args.reference)
    if not required:
        print(f"{args.reference}: no CONFIG_ entries (placeholder file?)", file=sys.stderr)
        return 2
    problems = compare(required, load(args.config))
    symbols = defined_symbols(args.kernel_tree) if args.kernel_tree else None
    actionable = [p for p in problems if symbols is None or p[0] in symbols]
    obsolete = [p for p in problems if symbols is not None and p[0] not in symbols]

    print(f"{len(required)} required options, {len(actionable)} actionable mismatches"
          + (f", {len(obsolete)} not defined in this kernel tree" if symbols is not None else ""))
    for key, want, have in actionable:
        print(f"  {key}: want {want}, have {have}")
    for key, want, _have in obsolete:
        print(f"  (not in tree) {key}={want}")
    if args.fragment:
        lines = [f"# {key} is not set" if want == "n" else f"{key}={want}"
                 for key, want, _have in actionable]
        args.fragment.write_text("\n".join(lines) + "\n")
    return 1 if actionable else 0


if __name__ == "__main__":
    sys.exit(main())
