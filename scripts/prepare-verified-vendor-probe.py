#!/usr/bin/env python3
"""Copy a QEMU probe ramdisk, restoring logical vendor AVB in every fstab copy."""
import argparse
import gzip
import hashlib
import json
from pathlib import Path


def entries(data):
    offset = 0
    while offset < len(data):
        while offset < len(data) and data[offset] == 0:
            offset += 1
        if offset == len(data):
            return
        start = offset
        magic = data[offset:offset + 6]
        if magic not in (b"070701", b"070702") or offset + 110 > len(data):
            raise ValueError(f"Invalid newc header at {offset}")
        fields = [int(data[offset + 6 + i * 8:offset + 14 + i * 8], 16)
                  for i in range(13)]
        end_name = offset + 110 + fields[11]
        name = data[offset + 110:end_name]
        if not name or not name.endswith(b"\0"):
            raise ValueError("Invalid newc name")
        payload_start = (end_name + 3) & ~3
        payload_end = payload_start + fields[6]
        if payload_end > len(data):
            raise ValueError("Truncated newc payload")
        offset = (payload_end + 3) & ~3
        yield magic, fields, name, data[payload_start:payload_end], data[start:offset]


def transform(data):
    output = bytearray()
    changes = 0
    for magic, fields, name, payload, raw in entries(data):
        if name == b"first_stage_ramdisk/fstab.android-desktop\0":
            lines = []
            mounts = 0
            for line in payload.decode().splitlines(keepends=True):
                words = line.split()
                if len(words) >= 5 and words[1] == "/vendor":
                    if words[2] not in ("erofs", "ext4"):
                        raise ValueError("Unexpected vendor filesystem")
                    line = (f"vendor /vendor {words[2]} {words[3]} "
                            "wait,logical,first_stage_mount,slotselect,avb=vbmeta\n")
                    mounts += 1
                lines.append(line)
            if not mounts:
                raise ValueError("Fstab has no vendor mount")
            payload = "".join(lines).encode()
            fields[6] = len(payload)
            if magic == b"070702":
                fields[12] = sum(payload) & 0xffffffff
            output.extend(magic + b"".join(f"{x:08x}".encode() for x in fields) + name)
            output.extend(b"\0" * (-len(output) & 3))
            output.extend(payload)
            output.extend(b"\0" * (-len(output) & 3))
            changes += 1
        else:
            output.extend(raw)
    if not changes:
        raise ValueError("No matching fstab entries")
    output.extend(b"\0" * (-len(output) & 511))
    before = [(n, p) for _, _, n, p, _ in entries(data)
              if n != b"first_stage_ramdisk/fstab.android-desktop\0"]
    after = [(n, p) for _, _, n, p, _ in entries(output)
             if n != b"first_stage_ramdisk/fstab.android-desktop\0"]
    if before != after:
        raise ValueError("Non-fstab archive content changed")
    return bytes(output), changes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    source = args.source.read_bytes()
    result, count = transform(gzip.decompress(source))
    compressed = gzip.compress(result, mtime=0)
    with args.output.open("xb") as stream:
        stream.write(compressed)
    print(json.dumps({"source_sha256": hashlib.sha256(source).hexdigest(),
                      "output_sha256": hashlib.sha256(compressed).hexdigest(),
                      "fstab_entries_updated": count,
                      "other_entry_names_and_payloads_preserved": True,
                      "runtime_vendor_avb_verified": False}, indent=2))


if __name__ == "__main__":
    main()
