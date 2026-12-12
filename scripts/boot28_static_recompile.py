#!/usr/bin/env python3
"""Static recompiler driver: adapt every precompiled x86-64 ELF in an image tree to the Jaguar CPU.

Jaguar (AMD family 16h) has no BMI2 and no AVX2. The rewriter (boot28_ndk_isa_rewrite.py) removes those
instructions from one closed binary ahead of execution, so the kernel's #UD emulator stays a diagnostic
fallback and not a normal operating dependency. This module makes that a permanent pipeline step instead of
a hand-picked list of files:

  * `find_targets(tree)`   scans every regular x86-64 ELF in a partition tree, in parallel and with a cache
                           keyed by file hash and tool hash, and returns the paths that hold sites;
  * `ledger_entry(record)` reduces a rewrite report to the fields the ledger keeps;
  * `summarize(entries)`   totals for a run;
  * `check_ledger(...)`    the gate: no BMI2 may be left, and no file may leave more sites for the
                           emulator than the reviewed baseline allows.

A new Ruby release needs no new patches: the candidate builders call `find_targets` on the donor tree, rewrite
whatever it reports, and write the ledger. Residual sites (four-byte encodings, EVEX) are listed per file so
that a release which adds emulator work shows up in review as a baseline change.

CLI:
  boot28_static_recompile.py scan TREE [TREE ...] [--jobs N] [--cache DIR] [--out FILE]
  boot28_static_recompile.py check LEDGER [--baseline FILE] [--write-baseline FILE]
"""
import argparse
import concurrent.futures
import hashlib
import json
import os
import struct
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

TOOL_FILES = ("boot28_ndk_isa_rewrite.py", "boot28_ndk_avx2_stubs.py", "boot28_ndk_bmi2_stubs.py",
              "boot28_ndk_bmi2_rewrite.py", "boot28_static_recompile.py")
EM_X86_64 = 62
SCHEMA = 1


def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def tool_hash():
    here = os.path.dirname(os.path.abspath(__file__))
    digest = hashlib.sha256()
    for name in TOOL_FILES:
        digest.update(name.encode() + b"\0" + bytes.fromhex(sha256(os.path.join(here, name))))
    return digest.hexdigest()


def is_x86_64_elf(path):
    """True for a regular (non-symlink) ELF64 little-endian x86-64 file."""
    if os.path.islink(path) or not os.path.isfile(path):
        return False
    try:
        with open(path, "rb") as stream:
            head = stream.read(20)
    except OSError:
        return False
    if len(head) < 20 or head[:4] != b"\x7fELF" or head[4] != 2 or head[5] != 1:
        return False
    return struct.unpack_from("<H", head, 18)[0] == EM_X86_64


def is_freestanding_image(path):
    """True for an executable with no interpreter, no dynamic section, no note and no TLS: firmware or a guest kernel.

    A static Android executable (snapuserd, for example) has no interpreter either, but bionic's startup objects
    always give it the Android ident note (PT_NOTE); a freestanding image has neither that nor TLS.

    Linux never runs such a file as a process (the Trusty VM images, for example, boot inside a protected
    VM and are signed), so it is not a recompile target: rewriting it would only break its signature."""
    try:
        with open(path, "rb") as stream:
            head = stream.read(64)
            if len(head) < 64 or struct.unpack_from("<H", head, 16)[0] != 2:  # ET_EXEC
                return False
            phoff, = struct.unpack_from("<Q", head, 0x20)
            phentsize, phnum = struct.unpack_from("<HH", head, 0x36)
            if not phnum or phentsize < 4:
                return False
            stream.seek(phoff)
            table = stream.read(phentsize * phnum)
    except OSError:
        return False
    if len(table) < phentsize * phnum:
        return False
    kinds = {struct.unpack_from("<I", table, k * phentsize)[0] for k in range(phnum)}
    return not kinds & {2, 3, 4, 7}  # PT_DYNAMIC, PT_INTERP, PT_NOTE, PT_TLS


INTEGRITY_SYMBOLS = (b"BORINGSSL_integrity_test",)


def has_integrity_self_check(path):
    """True for a module that verifies a hash of its own code when it loads: a BoringSSL FIPS module.

    Such a library (libcrypto.so in /system and /vendor) hashes its own text and rodata in its power-on self
    test and aborts with "FIPS integrity test failed" if one byte differs; boringssl_self_test then reboots the
    device (reboot_on_failure). It is therefore never rewritten. It picks its AVX2 and BMI2 paths at run time
    from CPUID, so on Jaguar they are not taken, and anything else is served by the kernel emulator. Recomputing
    the embedded hash so that a modified module passes would falsify the self check and is not done.

    Detected by a defined (not imported) dynamic or static symbol BORINGSSL_integrity_test."""
    try:
        with open(path, "rb") as stream:
            head = stream.read(64)
            if len(head) < 64 or head[:4] != b"\x7fELF" or head[4] != 2:
                return False
            shoff, = struct.unpack_from("<Q", head, 0x28)
            shentsize, shnum = struct.unpack_from("<HH", head, 0x3A)
            if not shoff or not shnum or shentsize < 64:
                return False
            stream.seek(shoff)
            table = stream.read(shentsize * shnum)
            if len(table) < shentsize * shnum:
                return False
            sections = [struct.unpack_from("<IIQQQQIIQQ", table, k * shentsize) for k in range(shnum)]
            for _name, kind, _flags, _addr, offset, size, link, _info, _align, entsize in sections:
                if kind not in (2, 11) or link >= shnum or entsize < 24:  # SHT_SYMTAB, SHT_DYNSYM
                    continue
                strtab = sections[link]
                stream.seek(strtab[4])
                names = stream.read(strtab[5])
                wanted = set()
                for symbol in INTEGRITY_SYMBOLS:
                    at = names.find(symbol + b"\0")
                    while at != -1:
                        if at == 0 or names[at - 1] == 0:
                            wanted.add(at)
                        at = names.find(symbol + b"\0", at + 1)
                if not wanted:
                    continue
                stream.seek(offset)
                symbols = stream.read(size)
                for k in range(0, len(symbols) - 23, entsize):
                    name, = struct.unpack_from("<I", symbols, k)
                    shndx, = struct.unpack_from("<H", symbols, k + 6)
                    if name in wanted and shndx != 0:  # defined here, not imported
                        return True
    except (OSError, struct.error):
        return False
    return False


def integrity_checked_modules(tree):
    """Relative paths of the x86-64 modules elf_files() leaves out because they check their own integrity."""
    found = []
    for directory, names, files in os.walk(tree):
        names.sort()
        for name in sorted(files):
            path = os.path.join(directory, name)
            if is_x86_64_elf(path) and has_integrity_self_check(path):
                found.append(os.path.relpath(path, tree).replace(os.sep, "/"))
    return found


def freestanding_images(tree):
    """Relative paths of the x86-64 images elf_files() leaves out, for the ledger and reports."""
    found = []
    for directory, names, files in os.walk(tree):
        names.sort()
        for name in sorted(files):
            path = os.path.join(directory, name)
            if is_x86_64_elf(path) and is_freestanding_image(path):
                found.append(os.path.relpath(path, tree).replace(os.sep, "/"))
    return found


def elf_files(tree):
    """Relative POSIX paths of every x86-64 ELF under `tree` that Linux loads as a process or library, sorted.

    Hard links are listed once; freestanding images (see is_freestanding_image) and modules that check their own
    integrity (see has_integrity_self_check) are left out."""
    seen, found = set(), []
    for directory, names, files in os.walk(tree):
        names.sort()
        for name in sorted(files):
            path = os.path.join(directory, name)
            if not is_x86_64_elf(path) or is_freestanding_image(path) or has_integrity_self_check(path):
                continue
            status = os.stat(path)
            if status.st_nlink > 1:
                key = (status.st_dev, status.st_ino)
                if key in seen:
                    continue
                seen.add(key)
            found.append(os.path.relpath(path, tree).replace(os.sep, "/"))
    return sorted(found)


def _count_sites(path, cache_dir, tools):
    """Number of BMI2/AVX2 sites in one file, from the cache when the file and the tools are unchanged."""
    import boot28_ndk_isa_rewrite as isa

    digest = sha256(path)
    cached = os.path.join(cache_dir, "%s.%s.json" % (digest, tools[:16])) if cache_dir else None
    if cached and os.path.isfile(cached):
        with open(cached) as stream:
            return json.load(stream)["sites"], digest
    count = len(isa.find_sites(path, True, True))
    if cached:
        os.makedirs(cache_dir, exist_ok=True)
        temporary = cached + ".%d.tmp" % os.getpid()
        with open(temporary, "w") as stream:
            json.dump({"sites": count}, stream)
        os.replace(temporary, cached)
    return count, digest


def _scan_job(arguments):
    path, cache_dir, tools = arguments
    try:
        count, digest = _count_sites(path, cache_dir, tools)
    except Exception as error:  # report, never hide: an unreadable file must not pass as clean
        return path, None, None, "%s: %s" % (type(error).__name__, error)
    return path, count, digest, None


def open_store(root):
    """The content-addressed store at `root`, or None when no store is configured."""
    if not root:
        return None
    import boot28_cas
    return boot28_cas.Store(root)


def find_targets(tree, jobs=4, cache_dir=None, relative=None):
    """Scan `tree` and return {relative_path: {"sites": n, "sha256": hex}} for files that hold sites.

    Raises SystemExit when a file cannot be scanned: a scan failure is not a clean result.
    """
    tree = str(tree)
    relative = elf_files(tree) if relative is None else list(relative)
    tools = tool_hash()
    work = [(os.path.join(tree, name), cache_dir, tools) for name in relative]
    targets, failures = {}, []
    if jobs > 1 and len(work) > 1:
        with concurrent.futures.ProcessPoolExecutor(max_workers=jobs) as pool:
            results = list(pool.map(_scan_job, work, chunksize=1))
    else:
        results = [_scan_job(item) for item in work]
    for (path, count, digest, error), name in zip(results, relative):
        if error:
            failures.append("%s: %s" % (name, error))
        elif count:
            targets[name] = {"sites": count, "sha256": digest}
    if failures:
        raise SystemExit("Static recompile scan failed for %d file(s):\n  %s" % (
            len(failures), "\n  ".join(failures[:10])))
    return targets


def scratch_name(relative):
    """A file name that is unique per image path (two libraries can share a base name)."""
    return relative.strip("/").replace("/", "__")


def _rewrite_job(arguments):
    import boot28_ndk_isa_rewrite as isa

    source, destination, report = arguments
    try:
        return source, isa.rewrite(source, destination, report), None
    except SystemExit as error:
        return source, None, str(error)
    except Exception as error:
        return source, None, "%s: %s" % (type(error).__name__, error)


# What a cached rewrite depends on besides the input bytes and the tool sources (those are in tool_hash()).
CONFIG = {"bmi2": True, "avx2": True, "ledger_schema": SCHEMA}
LAST_STATS = {}


def rewrite_many(items, jobs=4, cas=None):
    """Rewrite many files in parallel. `items` is [(source, destination, report_path)].

    With a content-addressed store, a file whose (content hash, tool hash, target, configuration) has been rewritten
    before is materialized from the store instead of being rewritten again; a changed rewriter, rule or target
    changes the key, so nothing stale is reused. Returns {source: report}; `LAST_STATS` records hits and misses.
    Raises SystemExit naming every file that failed.
    """
    items = [(str(a), str(b), str(c)) for a, b, c in items]
    refused = sorted(source for source, _, _ in items if has_integrity_self_check(source))
    if refused:
        raise SystemExit("Refusing to rewrite modules that check their own integrity: " + ", ".join(refused))
    tools = tool_hash()
    reports, keys, pending = {}, {}, []
    stats = {"files": len(items), "cache_hits": 0, "cache_misses": 0, "seconds_rewriting": 0.0}
    for source, destination, report in items:
        if cas is not None:
            digest = sha256(source)
            key = cas.result_key(digest, tools, CONFIG)
            keys[source] = (key, digest)
            hit = cas.get_result(key)
            if hit and hit.get("output") and hit["report"].get("output_sha256") == hit["output"]:
                cas.materialize(hit["output"], destination)
                if sha256(destination) == hit["output"]:
                    with open(report, "w") as stream:
                        json.dump(hit["report"], stream, indent=1)
                    reports[source] = hit["report"]
                    stats["cache_hits"] += 1
                    continue
        pending.append((source, destination, report))
    stats["cache_misses"] = len(pending)
    started = time.time()
    if jobs > 1 and len(pending) > 1:
        with concurrent.futures.ProcessPoolExecutor(max_workers=jobs) as pool:
            results = list(pool.map(_rewrite_job, pending, chunksize=1))
    else:
        results = [_rewrite_job(item) for item in pending]
    stats["seconds_rewriting"] = round(time.time() - started, 2)
    failures = ["%s: %s" % (source, error) for source, _, error in results if error]
    if failures:
        raise SystemExit("Static recompile failed for %d file(s):\n  %s" % (
            len(failures), "\n  ".join(failures[:10])))
    destinations = {source: destination for source, destination, _ in pending}
    for source, record, _ in results:
        reports[source] = record
        if cas is not None:
            key, digest = keys[source]
            cas.put_result(key, digest, tools, CONFIG, destinations[source], record)
    LAST_STATS.clear()
    LAST_STATS.update(stats)
    return reports


def ledger_entry(path, record, status):
    """The per-file ledger fields, from a rewrite report (boot28_ndk_isa_rewrite.rewrite)."""
    remaining = record.get("remaining_after_rewrite") or {}
    return {
        "path": path,
        "status": status,
        "input_sha256": record.get("input_sha256"),
        "output_sha256": record.get("output_sha256") or record.get("sha256"),
        "sites_found": record.get("sites_found", 0),
        "rewritten_by_stub": record.get("rewritten_by_stub", 0),
        "rewritten_in_place": record.get("rewritten_in_place", 0),
        "left_for_emulator": record.get("left_for_emulator", 0),
        "left_by_reason": record.get("left_for_emulator_by_reason", {}),
        "remaining_bmi2": remaining.get("bmi2", 0),
        "remaining_avx2": remaining.get("avx2", 0),
    }


def summarize(entries):
    rewritten = [e for e in entries if e["sites_found"]]
    return {
        "files_scanned_with_sites": len(rewritten),
        "sites_found": sum(e["sites_found"] for e in entries),
        "rewritten_by_stub": sum(e["rewritten_by_stub"] for e in entries),
        "rewritten_in_place": sum(e["rewritten_in_place"] for e in entries),
        "left_for_emulator": sum(e["left_for_emulator"] for e in entries),
        "files_with_residual": sum(1 for e in entries if e["left_for_emulator"]),
        "remaining_bmi2": sum(e["remaining_bmi2"] for e in entries),
    }


def make_ledger(partition, entries, unmodified=()):
    """`unmodified` lists the modules left byte-for-byte as built because they check their own integrity."""
    return {"schema": SCHEMA, "tool_sha256": tool_hash(), "partition": partition,
            "summary": summarize(entries),
            "files": sorted(entries, key=lambda e: e["path"]),
            "unmodified_integrity_modules": sorted(unmodified)}


def merge_ledgers(ledgers):
    entries = []
    for ledger in ledgers:
        for entry in ledger["files"]:
            entries.append(dict(entry, path="%s:%s" % (ledger["partition"], entry["path"])))
    unmodified = sorted("%s:%s" % (ledger["partition"], path)
                        for ledger in ledgers for path in ledger.get("unmodified_integrity_modules", ()))
    return {"schema": SCHEMA, "tool_sha256": tool_hash(), "partition": "image",
            "summary": summarize(entries), "files": sorted(entries, key=lambda e: e["path"]),
            "unmodified_integrity_modules": unmodified}


def residual_baseline(ledger):
    """The reviewed ceiling: for every file with residual sites, how many the emulator may serve."""
    return {"schema": SCHEMA,
            "residual": {e["path"]: e["left_for_emulator"] for e in ledger["files"]
                         if e["left_for_emulator"]}}


def check_ledger(ledger, baseline=None):
    """Return the list of gate failures (empty means the gate passes).

    * BMI2 must never be left: every BMI2 form has a stub, so a leftover is a rewriter defect.
    * With a baseline, no file may leave more sites for the emulator than its entry allows, and a file
      that is not in the baseline may leave none. Fewer is always fine.
    """
    problems = []
    unmodified = {path.split(":", 1)[-1] for path in ledger.get("unmodified_integrity_modules", ())}
    for entry in ledger["files"]:
        if entry["path"].split(":", 1)[-1] in unmodified and entry.get("status") == "rewritten":
            problems.append("%s checks its own integrity but was rewritten" % entry["path"])
        if entry["remaining_bmi2"]:
            problems.append("%s keeps %d BMI2 instruction(s)" % (entry["path"], entry["remaining_bmi2"]))
    if baseline is not None:
        allowed = baseline.get("residual", {})
        for entry in ledger["files"]:
            ceiling = allowed.get(entry["path"], 0)
            if entry["left_for_emulator"] > ceiling:
                problems.append("%s leaves %d site(s) for the emulator, baseline allows %d" % (
                    entry["path"], entry["left_for_emulator"], ceiling))
    return problems


def _main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    scan = sub.add_parser("scan", help="list the files that hold BMI2/AVX2 sites")
    scan.add_argument("trees", nargs="+")
    scan.add_argument("--jobs", type=int, default=4)
    scan.add_argument("--cache")
    scan.add_argument("--out")
    check = sub.add_parser("check", help="apply the gate to a ledger")
    check.add_argument("ledger")
    check.add_argument("--baseline")
    check.add_argument("--write-baseline")
    args = parser.parse_args()

    if args.command == "scan":
        report = {}
        for tree in args.trees:
            found = find_targets(tree, args.jobs, args.cache)
            report[tree] = found
            print("%s: %d file(s) with sites, %d site(s)" % (
                tree, len(found), sum(v["sites"] for v in found.values())))
        if args.out:
            with open(args.out, "w") as stream:
                json.dump(report, stream, indent=1, sort_keys=True)
        return 0

    with open(args.ledger) as stream:
        ledger = json.load(stream)
    if args.write_baseline:
        with open(args.write_baseline, "w") as stream:
            json.dump(residual_baseline(ledger), stream, indent=1, sort_keys=True)
            stream.write("\n")
    baseline = None
    if args.baseline:
        with open(args.baseline) as stream:
            baseline = json.load(stream)
    problems = check_ledger(ledger, baseline)
    summary = ledger["summary"]
    print("files=%d sites=%d stub=%d inplace=%d residual=%d bmi2_left=%d" % (
        summary["files_scanned_with_sites"], summary["sites_found"], summary["rewritten_by_stub"],
        summary["rewritten_in_place"], summary["left_for_emulator"], summary["remaining_bmi2"]))
    for problem in problems:
        print("FAIL: " + problem)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(_main())
