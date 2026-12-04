#!/usr/bin/env python3
"""Summarize a system ELF delta against two content-verified extraction trees."""
import argparse
from collections import Counter, defaultdict
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import stat

import capstone


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def read_json(path):
    with path.open() as stream:
        return json.load(stream)


def tree(root):
    # This is a content comparison. Ownership, labels and AVB have separate gates.
    entries = {}
    for directory, dirs, files in os.walk(root, onerror=raise_walk_error):
        for name in dirs + files:
            path = Path(directory) / name
            relative = path.relative_to(root).as_posix()
            if relative == ".boot28-isa-image.json":
                continue
            mode = path.lstat().st_mode
            if stat.S_ISLNK(mode):
                value = ("link", os.readlink(path))
            elif stat.S_ISDIR(mode):
                value = ("directory",)
            elif stat.S_ISREG(mode):
                value = ("file", digest(path))
            else:
                raise ValueError(f"unexpected file type at {relative}")
            entries["/" + relative] = value
    return entries


def raise_walk_error(error):
    raise error


def check_record(record, expected, path):
    if expected != ("file", record["sha256"]):
        raise ValueError(f"tree and ELF report differ for {path}")
    if record["machine"] != 62 or record["elf_class"] != 64 or record["decode_errors"]:
        raise ValueError(f"incomplete ELF64 x86-64 record for {path}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for argument in ("baseline", "delta", "base-root", "current-root", "classification-map"):
        parser.add_argument("--" + argument, required=True, type=Path)
    args = parser.parse_args()
    base = read_json(args.baseline)
    delta = read_json(args.delta)
    annotations = read_json(args.classification_map)
    for prop in ("supported", "unsupported", "unknown"):
        if set(base["cpu_profile"][prop]) != set(delta["cpu_profile"][prop]):
            raise ValueError(f"profiles differ in {prop}")
    if base["decoder"]["capstone"] != delta["decoder"]["capstone"]:
        raise ValueError("reports used different Capstone versions")
    if delta["issues"]:
        raise ValueError("delta report includes extraction issues")

    old, new = tree(args.base_root), tree(args.current_root)
    changed = {path for path in old.keys() | new.keys() if old.get(path) != new.get(path)}
    delta_system = {r["virtual_path"]: r for r in delta["binaries"].values() if r["component"] == "system"}
    if changed != delta_system.keys():
        raise ValueError(f"unaccounted tree or report paths: {sorted(changed ^ delta_system.keys())}")
    if len(delta_system) != sum(r["component"] == "system" for r in delta["binaries"].values()):
        raise ValueError("duplicate system paths in delta")

    records = base["binaries"].copy()
    base_prefix = base["roots"][0]["display"].rstrip("/")
    changes = {}
    for path in sorted(changed):
        key = base_prefix + path
        original, replacement = records[key], delta_system[path]
        check_record(original, old.get(path), path)
        check_record(replacement, new.get(path), path)
        records[key] = replacement
        changes[path] = {"baseline_sha256": original["sha256"], "candidate_sha256": replacement["sha256"],
                         "baseline_findings": len(original["findings"]), "candidate_findings": len(replacement["findings"])}

    spec = importlib.util.spec_from_file_location("boot28_audit", Path(__file__).with_name("boot28-isa-audit.py"))
    audit = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(audit)
    decoder = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_64)
    decoder.detail = True

    def summarize(rows):
        counts = Counter()
        transitions = Counter()
        for record in rows:
            for finding in record["findings"]:
                feature = finding["feature"]
                if feature in ("VAES", "VPCLMULQDQ"):
                    encoding = bytes.fromhex(finding["encoding"]["bytes"])
                    insn, = decoder.disasm(encoding, int(finding["elf_virtual_address"], 16))
                    if insn.size != len(encoding) or insn.mnemonic != finding["mnemonic"]:
                        raise ValueError(f"cannot reproduce stored encoding {encoding.hex()}")
                    candidates = set(audit.feature_for(insn)) & {"VAES", "VPCLMULQDQ", "AES", "PCLMUL"}
                    corrected, = candidates
                    if feature != corrected:
                        transitions[f"{feature} to {corrected}"] += 1
                        feature = corrected
                counts[feature] += 1
        return {"feature_findings": counts, "reclassified": transitions}

    components = defaultdict(list)
    evidence = defaultdict(Counter)
    for record in delta["binaries"].values():
        if record["decode_errors"]:
            raise ValueError(f"delta ELF has decode errors: {record['path']}")
        component = record["component"]
        components[component].append(record)
        for finding in record["findings"]:
            match = re.match(r"^((?:[0-9a-fA-F]{2}\s+)+)", finding.get("llvm_objdump") or "")
            if not match or bytes.fromhex(match[1]).hex() != finding["encoding"]["bytes"]:
                raise ValueError(f"LLVM byte mismatch in {record['path']} at {finding['elf_file_offset']}")
            key = f"{record['sha256']}:{finding['elf_file_offset']}:{finding['feature']}"
            evidence[component][annotations.get(key, {}).get("category", "unclassified_in_map")] += 1

    result = {
        "base_report_sha256": digest(args.baseline), "delta_report_sha256": digest(args.delta),
        "classification_map_sha256": digest(args.classification_map),
        "tree_entries": Counter(v[0] for v in new.values()), "changed_system_elfs": changes,
        "base_schema": base["schema"], "delta_schema": delta["schema"],
        "baseline_system": summarize(base["binaries"].values()),
        "candidate_system": summarize(records.values()),
        "system_records": len(records), "system_x86_64": sum(r.get("machine") == 62 and r.get("elf_class") == 64 for r in records.values()),
        "baseline_scan_issues": len(base["issues"]),
        "delta_components": {component: {"elfs": len(rows), **summarize(rows), "source_classifications": evidence[component]}
                             for component, rows in sorted(components.items())},
    }
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
