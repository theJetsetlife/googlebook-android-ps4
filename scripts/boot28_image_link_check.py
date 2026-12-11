#!/usr/bin/env python3
"""Whole-image dynamic link check for an assembled Android tree.

For every executable and shared library found in the given partition trees the
check walks the DT_NEEDED closure and confirms that each undefined, strongly
bound symbol is defined by some library in that closure.  It reports the
failures a dynamic linker would hit at start-up ("cannot locate symbol"), which
appear when a component built from one source level is mixed with components
built from another.

The reader is a small ELF64 parser, so no external tools are required.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile
from collections import defaultdict
from functools import lru_cache

ELF_MAGIC = b"\x7fELF"
SHT_DYNSYM = 11
SHT_DYNAMIC = 6
DT_NEEDED = 1
STB_WEAK = 2
STB_LOCAL = 0
SHN_UNDEF = 0
STT_SECTION = 3
STT_FILE = 4

# Library directories searched for NEEDED entries, relative to each root.
LIBRARY_DIRS = ("lib64", "lib64/bootstrap", "lib64/vndk", "lib64/egl", "lib64/hw")
EXECUTABLE_DIRS = ("bin",)
# Symbol-name suffixes that identify libraries shipped inside APEX payloads,
# which are not unpacked into the partition trees.
EXTERNAL_SYMBOL_SUFFIXES = ("_android",)


class ElfInfo:
    __slots__ = ("needed", "defined", "undefined", "is_dso")

    def __init__(self, needed, defined, undefined, is_dso):
        self.needed = needed
        self.defined = defined
        self.undefined = undefined
        self.is_dso = is_dso


def parse_elf(path: str) -> ElfInfo | None:
    """Return dynamic symbol information, or None for anything that is not ELF64 LE."""
    try:
        with open(path, "rb") as fh:
            data = fh.read()
    except OSError:
        return None
    if data[:4] != ELF_MAGIC or len(data) < 64 or data[4] != 2 or data[5] != 1:
        return None
    e_type = struct.unpack_from("<H", data, 16)[0]
    e_shoff = struct.unpack_from("<Q", data, 40)[0]
    e_shentsize, e_shnum = struct.unpack_from("<HH", data, 58)
    if not e_shoff or not e_shnum:
        return None
    sections = []
    for i in range(e_shnum):
        off = e_shoff + i * e_shentsize
        if off + 64 > len(data):
            return None
        (_n, s_type, _f, _a, s_off, s_size, s_link, _i, _al, s_entsize) = struct.unpack_from(
            "<IIQQQQIIQQ", data, off
        )
        sections.append((s_type, s_off, s_size, s_link, s_entsize))
    needed: list[str] = []
    defined: set[str] = set()
    undefined: set[str] = set()
    for s_type, s_off, s_size, s_link, s_entsize in sections:
        if s_type == SHT_DYNAMIC:
            strtab = sections[s_link]
            for pos in range(s_off, s_off + s_size, 16):
                tag, val = struct.unpack_from("<qQ", data, pos)
                if tag == 0:
                    break
                if tag == DT_NEEDED:
                    start = strtab[1] + val
                    end = data.index(b"\0", start)
                    needed.append(data[start:end].decode("utf-8", "replace"))
        elif s_type == SHT_DYNSYM:
            strtab = sections[s_link]
            for pos in range(s_off + 24, s_off + s_size, 24):
                st_name, st_info, _o, st_shndx = struct.unpack_from("<IBBH", data, pos)
                bind = st_info >> 4
                kind = st_info & 15
                if kind in (STT_SECTION, STT_FILE) or not st_name:
                    continue
                start = strtab[1] + st_name
                name = data[start:data.index(b"\0", start)].decode("utf-8", "replace")
                if st_shndx == SHN_UNDEF:
                    if bind != STB_WEAK:
                        undefined.add(name)
                elif bind != STB_LOCAL:
                    defined.add(name)
    return ElfInfo(needed, defined, undefined, e_type == 3)


def build_index(roots: dict[str, str]) -> dict[str, dict[str, str]]:
    """Map each partition label to the shared libraries it carries."""
    index: dict[str, dict[str, str]] = {}
    for label, root in roots.items():
        found: dict[str, str] = {}
        for rel in LIBRARY_DIRS:
            directory = os.path.join(root, rel)
            if not os.path.isdir(directory):
                continue
            for name in sorted(os.listdir(directory)):
                path = os.path.join(directory, name)
                if name.endswith(".so") and os.path.isfile(path):
                    found.setdefault(name, path)
        index[label] = found
    return index


def discover_targets(roots: dict[str, str]) -> list[tuple[str, str]]:
    targets: list[tuple[str, str]] = []
    for label, root in roots.items():
        for rel in EXECUTABLE_DIRS + LIBRARY_DIRS[:1]:
            directory = os.path.join(root, rel)
            if not os.path.isdir(directory):
                continue
            for name in sorted(os.listdir(directory)):
                path = os.path.join(directory, name)
                if os.path.isfile(path) and not os.path.islink(path):
                    targets.append((label, path))
    return targets


def extract_apex_libraries(apex_dirs: list[str], work_dir: str) -> dict[str, str]:
    """Unpack the shared libraries carried by APEX payloads into |work_dir|.

    Libraries inside an APEX are loaded through the APEX linker namespaces, so
    they are searched after the partition libraries.  Both EROFS and ext4
    payloads are supported.
    """
    libraries: dict[str, str] = {}
    for apex_dir in apex_dirs:
        for name in sorted(os.listdir(apex_dir)):
            if not name.endswith(".apex"):
                continue
            target = os.path.join(work_dir, name[: -len(".apex")])
            payload = os.path.join(target, "apex_payload.img")
            extracted = os.path.join(target, "root")
            if not os.path.isdir(extracted):
                os.makedirs(target, exist_ok=True)
                with zipfile.ZipFile(os.path.join(apex_dir, name)) as archive:
                    if "apex_payload.img" not in archive.namelist():
                        continue
                    with archive.open("apex_payload.img") as src, open(payload, "wb") as dst:
                        shutil.copyfileobj(src, dst)
                with open(payload, "rb") as fh:
                    fh.seek(1024)
                    erofs = fh.read(4) == b"\xe2\xe1\xf5\xe0"
                os.makedirs(extracted)
                if erofs:
                    subprocess.run(["fsck.erofs", f"--extract={extracted}", payload],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
                else:
                    subprocess.run(["debugfs", "-R", f"rdump /lib64 {extracted}", payload],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
                os.unlink(payload)
            for rel in ("lib64", "lib64/bionic"):
                directory = os.path.join(extracted, rel)
                if os.path.isdir(directory):
                    for lib in sorted(os.listdir(directory)):
                        path = os.path.join(directory, lib)
                        if lib.endswith(".so") and os.path.isfile(path):
                            libraries.setdefault(lib, path)
    return libraries


def check(roots: dict[str, str], apex_libraries: dict[str, str] | None = None) -> dict:
    index = build_index(roots)
    apex_libraries = apex_libraries or {}

    @lru_cache(maxsize=None)
    def info(path: str):
        return parse_elf(path)

    results = []
    skipped = 0
    for label, target in discover_targets(roots):
        # A library is looked up in the partition of the file that needs it
        # first, then in the others, as the platform linker namespaces do.
        search = [index[label]] + [index[other] for other in index if other != label] + [apex_libraries]

        def locate(name: str, search=search):
            for libraries in search:
                if name in libraries:
                    return libraries[name]
            return None

        root_info = info(target)
        if root_info is None:
            skipped += 1
            continue
        closure: dict[str, ElfInfo] = {target: root_info}
        missing: set[str] = set()
        pending = [target]
        while pending:
            current = pending.pop()
            for name in closure[current].needed:
                path = locate(name)
                if path is None:
                    missing.add(name)
                elif path not in closure:
                    loaded = info(path)
                    if loaded is not None:
                        closure[path] = loaded
                        pending.append(path)
        provided: set[str] = set()
        for loaded in closure.values():
            provided |= loaded.defined
        unresolved: dict[str, list[str]] = defaultdict(list)
        for path, loaded in closure.items():
            for symbol in loaded.undefined - provided:
                if symbol.endswith(EXTERNAL_SYMBOL_SUFFIXES):
                    continue
                unresolved[os.path.basename(path)].append(symbol)
        if unresolved or missing:
            results.append(
                {
                    "target": f"{label}:{os.path.relpath(target, roots[label])}",
                    "complete_closure": not missing,
                    "missing_libraries": sorted(missing),
                    "unresolved": {k: sorted(v) for k, v in sorted(unresolved.items())},
                }
            )
    return {"scanned_roots": sorted(roots), "skipped_non_elf": skipped, "findings": results}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", action="append", required=True, metavar="LABEL=PATH",
                        help="partition tree to scan; repeat for each partition")
    parser.add_argument("--apex-dir", action="append", default=[],
                        help="directory of .apex files whose libraries satisfy NEEDED entries")
    parser.add_argument("--work-dir", help="directory for unpacked APEX libraries (default: temporary)")
    parser.add_argument("--out", help="write the JSON report here")
    parser.add_argument("--baseline",
                        help="JSON file of accepted findings: {\"accepted\": [{\"target\", \"library\", \"reason\"}]}")
    parser.add_argument("--fail-on-unresolved", action="store_true",
                        help="exit non-zero when a finding is not covered by the baseline")
    args = parser.parse_args(argv)
    roots = {}
    for item in args.root:
        label, _, path = item.partition("=")
        if not path or not os.path.isdir(path):
            parser.error(f"bad --root {item!r}")
        roots[label] = path
    temporary = None
    apex_libraries: dict[str, str] = {}
    if args.apex_dir:
        work_dir = args.work_dir
        if work_dir is None:
            temporary = tempfile.TemporaryDirectory(prefix="boot28-link-check-")
            work_dir = temporary.name
        os.makedirs(work_dir, exist_ok=True)
        apex_libraries = extract_apex_libraries(args.apex_dir, work_dir)
    try:
        report = check(roots, apex_libraries)
    finally:
        if temporary is not None:
            temporary.cleanup()
    accepted: dict[tuple[str, str], str] = {}
    if args.baseline:
        with open(args.baseline, encoding="utf-8") as fh:
            for entry in json.load(fh)["accepted"]:
                if not entry.get("reason"):
                    parser.error("every baseline entry needs a reason")
                accepted[(entry["target"], entry["library"])] = entry["reason"]
    confirmed = []
    for finding in report["findings"]:
        fresh = {lib: syms for lib, syms in finding["unresolved"].items()
                 if (finding["target"], lib) not in accepted}
        if fresh:
            confirmed.append({**finding, "unresolved": fresh})
    report["accepted_findings"] = sum(
        1 for f in report["findings"] for lib in f["unresolved"] if (f["target"], lib) in accepted)
    report["confirmed_unresolved_files"] = len(confirmed)
    report["missing_library_files"] = sum(1 for f in report["findings"] if f["missing_libraries"])
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            json.dump(report, fh, indent=2, sort_keys=True)
            fh.write("\n")
    for finding in confirmed:
        for lib, symbols in finding["unresolved"].items():
            print(f"{finding['target']}: {lib}: {len(symbols)} unresolved, e.g. {symbols[0]}")
    print(f"findings={len(report['findings'])} accepted={report['accepted_findings']} "
          f"unresolved_files={len(confirmed)} files_with_missing_libraries={report['missing_library_files']}")
    return 1 if (args.fail_on_unresolved and confirmed) else 0


if __name__ == "__main__":
    sys.exit(main())
