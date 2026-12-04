#!/usr/bin/env python3
"""Check an ELF's DT_NEEDED closure and dynamic imports against a candidate root."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys


def output(*argv: str) -> str:
    return subprocess.run(argv, check=True, text=True, capture_output=True).stdout


def symbols(path: Path, nm: str, undefined: bool) -> list[dict[str, str | bool]]:
    text = output(nm, "-D", "--undefined-only" if undefined else "--defined-only", str(path))
    result: list[dict[str, str]] = []
    for line in text.splitlines():
        fields = line.split()
        if len(fields) < 2:
            continue
        kind, name = fields[-2], fields[-1]
        if kind.upper() not in {"U", "T", "W", "V", "D", "B", "R", "A", "C", "G", "S", "I", "N"}:
            continue
        version = None
        default_version = False
        if "@@" in name:
            name, version = name.split("@@", 1)
            default_version = True
        elif "@" in name:
            name, version = name.split("@", 1)
        if not name:
            continue
        result.append({"name": name, "version": version or "", "default_version": default_version, "kind": kind})
    return result


def needed(path: Path, readelf: str) -> tuple[list[str], str | None, str | None]:
    text = output(readelf, "-d", "--wide", str(path))
    names = re.findall(r"\(NEEDED\).*?\[([^]]+)\]", text)
    soname_match = re.search(r"\(SONAME\).*?\[([^]]+)\]", text)
    runpath_match = re.search(r"\((?:RUNPATH|RPATH)\).*?\[([^]]+)\]", text)
    return names, soname_match.group(1) if soname_match else None, runpath_match.group(1) if runpath_match else None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path, help="candidate filesystem root")
    parser.add_argument("--binary", required=True, type=Path, help="ELF on host or inside the candidate root")
    parser.add_argument("--search-dir", action="append", required=True, help="absolute path in candidate, in linker order")
    parser.add_argument("--llvm-readelf", default="llvm-readelf")
    parser.add_argument("--llvm-nm", default="llvm-nm")
    parser.add_argument("--json-out", required=True, type=Path)
    args = parser.parse_args()
    root = args.root.resolve()
    binary = args.binary.resolve()
    if not binary.is_file():
        parser.error(f"binary not found: {binary}")
    search_dirs = [root / d.lstrip("/") for d in args.search_dir]

    objects: dict[str, Path] = {str(binary): binary}
    edges: dict[str, list[str]] = {}
    unresolved_needed: list[dict[str, str]] = []
    queue = [binary]
    while queue:
        current = queue.pop(0)
        current_key = str(current)
        try:
            names, _soname, _runpath = needed(current, args.llvm_readelf)
        except subprocess.CalledProcessError as exc:
            unresolved_needed.append({"object": current_key, "error": exc.stderr.strip()})
            edges[current_key] = []
            continue
        edges[current_key] = []
        for name in names:
            target = next((directory / name for directory in search_dirs if (directory / name).is_file()), None)
            if target is None:
                unresolved_needed.append({"object": current_key, "needed": name})
                continue
            target = target.resolve()
            target_key = str(target)
            edges[current_key].append(target_key)
            if target_key not in objects:
                objects[target_key] = target
                queue.append(target)

    exported: dict[str, set[str]] = {}
    imported: dict[str, list[dict[str, str]]] = {}
    obj_rows: list[dict[str, object]] = []
    for key, path in objects.items():
        try:
            defs = symbols(path, args.llvm_nm, False)
            undefs = symbols(path, args.llvm_nm, True)
            _needed, soname, _runpath = needed(path, args.llvm_readelf)
        except subprocess.CalledProcessError as exc:
            obj_rows.append({"path": key, "error": exc.stderr.strip()})
            unresolved_needed.append({"object": key, "error": "ELF symbol inspection failed: " + exc.stderr.strip()})
            continue
        by_version: set[tuple[str, str]] = set()
        for symbol in defs:
            if symbol["version"]:
                by_version.add((symbol["name"], symbol["version"]))
        exported[key] = {symbol["name"] for symbol in defs
                         if not symbol["version"] or symbol["default_version"]}
        imported[key] = undefs
        obj_rows.append({
            "path": key,
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "soname": soname,
            "needed": edges.get(key, []),
            "dynamic_exports": len(defs),
            "dynamic_imports": len(undefs),
        })

    all_names = set().union(*exported.values()) if exported else set()
    all_versions: set[tuple[str, str]] = set()
    for key, path in objects.items():
        if key not in exported:
            continue
        defs = symbols(path, args.llvm_nm, False)
        all_versions.update((s["name"], s["version"]) for s in defs if s["version"])
    missing: list[dict[str, str]] = []
    for key, rows in imported.items():
        for symbol in rows:
            if symbol["kind"].lower() == "w":
                continue
            present = ((symbol["name"], symbol["version"]) in all_versions
                       if symbol["version"] else symbol["name"] in all_names)
            if not present:
                missing.append({"object": key, **symbol})

    report = {
        "binary": str(binary),
        "root": str(root),
        "search_dirs": [str(x) for x in search_dirs],
        "closure_objects": len(objects),
        "unresolved_dt_needed": unresolved_needed,
        "unresolved_strong_imports": missing,
        "objects": obj_rows,
        "status": "pass" if not unresolved_needed and not missing else "fail",
        "limitations": ["Symbol availability is checked over the full loaded closure; Android namespace lookup order and ABI behavioral compatibility still require separate review."],
    }
    args.json_out.parent.mkdir(parents=True, exist_ok=True)
    args.json_out.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({"status": report["status"], "closure_objects": len(objects),
                      "unresolved_dt_needed": len(unresolved_needed),
                      "unresolved_strong_imports": len(missing), "json": str(args.json_out)}))
    return 0 if report["status"] == "pass" else 1


if __name__ == "__main__":
    sys.exit(main())
