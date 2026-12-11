#!/usr/bin/env python3
"""Rank audited files with unsupported instructions by whether the tree can build them.

Inputs: an ISA audit report (boot28-isa-audit.py JSON) and the Soong installed-files makefile
(out/soong/installs-<product>.mk). A file is
  source-exact   when a source module installs the same partition-relative path,
  source-by-name when a source module installs a file of the same name elsewhere,
  source-apex    when it sits inside an APEX whose name a source module installs
                 (a com.google.android.* APEX counts when its com.android.* counterpart is built),
  source-apex-name when a file inside an APEX has the name of a source-built file,
  no-source      otherwise (an exception-list candidate).
Output is JSON with per-class totals and the top files per class.
"""
import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import PurePosixPath

PREFIX = "out/target/product/ps4/"
PARTITIONS = ("system_ext", "product", "vendor", "odm", "system")


def installed_paths(mk_text):
    found = set()
    for line in mk_text.splitlines():
        if not line.startswith(PREFIX):
            continue
        target = line.split(":", 1)[0]
        found.add(normalize_installed(target[len(PREFIX):]))
    return found


def normalize_installed(rel):
    for part in ("vendor", "product", "system_ext", "odm"):
        marker = f"system/{part}/"
        if rel.startswith(marker):
            return part + "/" + rel[len(marker):]
    if rel.startswith("system/"):
        return "system/" + rel[len("system/"):]
    return rel


def normalize_audited(path):
    match = re.search(r"/extracted/([^/]+)/[0-9a-f]+/(.*)$", path)
    if not match:
        return None, None
    partition, rest = match.groups()
    if partition == "system" and rest.startswith("system/"):
        rest = rest[len("system/"):]
    return partition, rest


def apex_name(rest):
    match = re.search(r"(?:^|/)apex/([^/!]+?\.apex)!", rest) or re.search(r"([^/!]+\.apex)!", rest)
    return match.group(1) if match else None


def classify(partition, rest, installed, names, apexes):
    outer = rest.split("!", 1)[0]
    if "!" not in rest and f"{partition}/{outer}" in installed:
        return "source-exact"
    apex = apex_name(rest)
    if apex and (apex in apexes or apex.replace("com.google.android.", "com.android.", 1) in apexes):
        return "source-apex"
    if apex and PurePosixPath(rest.rsplit("!", 1)[-1]).name in names:
        return "source-apex-name"
    if PurePosixPath(outer).name in names and "!" not in rest:
        return "source-by-name"
    return "no-source"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("report")
    ap.add_argument("installs_mk")
    ap.add_argument("--top", type=int, default=25)
    args = ap.parse_args(argv)

    report = json.load(open(args.report))
    installed = installed_paths(open(args.installs_mk, errors="replace").read())
    names = {PurePosixPath(p).name for p in installed}
    apexes = {PurePosixPath(p).name for p in installed if p.endswith(".apex") or p.endswith(".capex")}

    binaries = report["binaries"]
    items = binaries.items() if isinstance(binaries, dict) else ((b.get("path"), b) for b in binaries)
    totals, files, top = Counter(), Counter(), defaultdict(list)
    for path, record in items:
        findings = record.get("findings")
        count = sum(findings.values()) if isinstance(findings, dict) else len(findings or [])
        if not count:
            continue
        partition, rest = normalize_audited(path)
        if partition is None:
            cls, key = "unmapped", path
        else:
            cls, key = classify(partition, rest, installed, names, apexes), f"{partition}/{rest}"
        totals[cls] += count
        files[cls] += 1
        top[cls].append((count, key))
    out = {
        "installed_source_paths": len(installed),
        "classes": {
            cls: {
                "files": files[cls],
                "instructions": totals[cls],
                "top": [{"instructions": c, "file": k} for c, k in sorted(top[cls], reverse=True)[: args.top]],
            }
            for cls in sorted(totals)
        },
    }
    json.dump(out, sys.stdout, indent=2)
    print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
