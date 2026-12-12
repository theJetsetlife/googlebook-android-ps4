#!/usr/bin/env python3
"""Rebase the GB01 base disk onto a newer Ruby recovery image.

The GB01 base disk is the Ruby recovery disk with the BOOT28 partitions (GBRUNCH, GBVENDOR, GBLOG) appended
and its own GPT. To move it to a newer Ruby build without guessing, every partition the GB01 disk shares
with the Ruby disk (same name, start and size) is compared with the *old* Ruby image:

  ruby       identical to the old Ruby partition: the bytes are replaced with the new Ruby partition;
  gb01       GB01 changed the partition: its bytes are kept and the report lists it for review;

GB01-only partitions, the GPT and every byte outside the shared partitions are kept. The old and new Ruby
images must have the same partition layout. The inputs are only read; the output is a new file.

usage: boot28-rebase-ruby-disk.py --gb01 GB01.raw --old-ruby OLD.bin --new-ruby NEW.bin --out NEW-GB01.raw
                                  --report REPORT.json [--dry-run]
"""
import argparse
import hashlib
import json
import os
import shutil
import struct
import sys

SECTOR = 512
CHUNK = 8 * 1024 * 1024


def gpt(path):
    """{name: (first_lba, sector_count)} from the primary GPT."""
    with open(path, "rb") as stream:
        stream.seek(SECTOR)
        header = stream.read(92)
        if header[:8] != b"EFI PART":
            raise SystemExit("no primary GPT in " + path)
        entries_lba, count, size = struct.unpack_from("<QII", header, 72)
        stream.seek(entries_lba * SECTOR)
        table = stream.read(count * size)
    parts = {}
    for k in range(count):
        entry = table[k * size:(k + 1) * size]
        if entry[:16] == b"\x00" * 16:
            continue
        first, last = struct.unpack_from("<QQ", entry, 32)
        name = entry[56:128].decode("utf-16le").rstrip("\x00")
        if name in parts:
            raise SystemExit("duplicate partition name %r in %s" % (name, path))
        parts[name] = (first, last - first + 1)
    return parts


def range_sha256(path, first, count):
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        stream.seek(first * SECTOR)
        left = count * SECTOR
        while left:
            block = stream.read(min(CHUNK, left))
            if not block:
                raise SystemExit("short read in " + path)
            digest.update(block)
            left -= len(block)
    return digest.hexdigest()


def copy_range(source, destination, first, count):
    with open(source, "rb") as src, open(destination, "r+b") as dst:
        src.seek(first * SECTOR)
        dst.seek(first * SECTOR)
        left = count * SECTOR
        while left:
            block = src.read(min(CHUNK, left))
            if not block:
                raise SystemExit("short read in " + source)
            dst.write(block)
            left -= len(block)


def plan(gb01, old, new):
    base, before, after = gpt(gb01), gpt(old), gpt(new)
    if before != after:
        raise SystemExit("the old and new Ruby images have different partition layouts")
    rows = []
    for name, (first, count) in sorted(base.items(), key=lambda item: item[1][0]):
        if before.get(name) != (first, count):
            rows.append({"name": name, "first_lba": first, "sectors": count, "action": "gb01-only"})
            continue
        mine, theirs = range_sha256(gb01, first, count), range_sha256(old, first, count)
        rows.append({"name": name, "first_lba": first, "sectors": count, "gb01_sha256": mine,
                     "old_ruby_sha256": theirs, "action": "ruby" if mine == theirs else "gb01"})
    return rows


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--gb01", required=True)
    parser.add_argument("--old-ruby", required=True)
    parser.add_argument("--new-ruby", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--report", required=True)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    if os.path.exists(args.out):
        raise SystemExit("refusing to overwrite " + args.out)
    rows = plan(args.gb01, args.old_ruby, args.new_ruby)
    if not args.dry_run:
        free = shutil.disk_usage(os.path.dirname(os.path.abspath(args.out))).free
        if free < os.path.getsize(args.gb01) + (2 << 30):
            raise SystemExit("not enough free space for " + args.out)
        partial = args.out + ".partial"
        shutil.copyfile(args.gb01, partial)
        for row in rows:
            if row["action"] == "ruby":
                copy_range(args.new_ruby, partial, row["first_lba"], row["sectors"])
                row["new_sha256"] = range_sha256(partial, row["first_lba"], row["sectors"])
                if row["new_sha256"] != range_sha256(args.new_ruby, row["first_lba"], row["sectors"]):
                    raise SystemExit("copy check failed for " + row["name"])
        if gpt(partial) != gpt(args.gb01):
            raise SystemExit("the GB01 partition table changed")
        os.replace(partial, args.out)
    report = {"format": "BOOT28-ruby-disk-rebase-v1", "partitions": rows, "dry_run": args.dry_run,
              "replaced": [r["name"] for r in rows if r["action"] == "ruby"],
              "kept_gb01_changes": [r["name"] for r in rows if r["action"] == "gb01"],
              "gb01_only": [r["name"] for r in rows if r["action"] == "gb01-only"]}
    with open(args.report, "w") as stream:
        json.dump(report, stream, indent=1)
    print("replaced=%d kept_gb01_changes=%s gb01_only=%s" % (
        len(report["replaced"]), report["kept_gb01_changes"], report["gb01_only"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
