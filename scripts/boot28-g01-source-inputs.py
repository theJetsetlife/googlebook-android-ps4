#!/usr/bin/env python3
"""Write the G01 source-input manifest (BOOT28-G01-source-inputs-v1) for one Ruby release.

The manifest names the base disk and the twelve source partition images G01 consumes, with their size and
SHA-256, and the byte offset each one occupies in the base disk: GPT partitions from the GPT, logical
partitions from the first extent of their LP metadata entry inside `super`. Every image is compared with
the bytes at that offset of the base disk, so a manifest can only describe images that really come from it.

usage: boot28-g01-source-inputs.py --raw BASE.raw --partitions DIR --gbvendor GBVENDOR.img --out MANIFEST.json
"""
import argparse
import hashlib
import importlib.util
import json
import os
import struct
import sys

SECTOR = 512
GPT_PARTITIONS = ("boot_a", "init_boot_a", "vendor_boot_a", "pvmfw_a", "vbmeta_a")
LOGICAL_PARTITIONS = ("system_a", "system_ext_a", "product_a", "vendor_a", "system_dlkm_a", "vendor_dlkm_a")
LP_MAGIC = 0x414C5030
LP_GEOMETRY_OFFSET = 4096


def _rebase():
    here = os.path.dirname(os.path.abspath(__file__))
    spec = importlib.util.spec_from_file_location("rebase", os.path.join(here, "boot28-rebase-ruby-disk.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        for block in iter(lambda: stream.read(8 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def logical_offsets(raw, super_offset):
    """{partition: byte offset of its first extent in the disk} from the primary LP metadata, slot 0."""
    with open(raw, "rb") as stream:
        stream.seek(super_offset + LP_GEOMETRY_OFFSET)
        geometry = stream.read(4096)
        metadata_max, = struct.unpack_from("<I", geometry, 40)
        stream.seek(super_offset + LP_GEOMETRY_OFFSET + 2 * 4096)
        header = stream.read(256)
        magic, major, minor, header_size = struct.unpack_from("<IHHI", header, 0)
        if magic != LP_MAGIC:
            raise SystemExit("no LP metadata at the start of super")
        stream.seek(super_offset + LP_GEOMETRY_OFFSET + 2 * 4096 + header_size)
        tables_size, = struct.unpack_from("<I", header, 44)
        tables = stream.read(tables_size)
    p_off, p_num, p_size, e_off, e_num, e_size = struct.unpack_from("<IIIIII", header, 80)
    if metadata_max and tables_size > metadata_max:
        raise SystemExit("LP metadata larger than the geometry allows")
    offsets = {}
    for k in range(p_num):
        entry = tables[p_off + k * p_size:p_off + (k + 1) * p_size]
        name = entry[:36].rstrip(b"\x00").decode()
        _, first_extent, extents = struct.unpack_from("<III", entry, 36)
        if not extents:
            continue
        extent = tables[e_off + first_extent * e_size:e_off + (first_extent + 1) * e_size]
        _, target_type, target_data = struct.unpack_from("<QIQ", extent, 0)
        if target_type == 0:  # LP_TARGET_TYPE_LINEAR
            offsets[name] = super_offset + target_data * SECTOR
    return offsets


def matches_disk(image, raw, offset):
    """True when the image's bytes equal the disk's bytes at offset (checked in full)."""
    with open(image, "rb") as a, open(raw, "rb") as b:
        b.seek(offset)
        while True:
            block = a.read(8 << 20)
            if not block:
                return True
            if b.read(len(block)) != block:
                return False


def build(raw, partitions, gbvendor):
    table = _rebase().gpt(raw)
    super_offset = table["super"][0] * SECTOR
    logical = logical_offsets(raw, super_offset)
    with open(raw, "rb") as stream:
        stream.seek(super_offset)
        lp_digest = hashlib.sha256(stream.read(1 << 20)).hexdigest()
    entries = {}
    for name in GPT_PARTITIONS + LOGICAL_PARTITIONS:
        path = os.path.abspath(os.path.join(partitions, name + ".img"))
        offset = table[name][0] * SECTOR if name in GPT_PARTITIONS else logical.get(name)
        if offset is None:
            raise SystemExit("no LP extent for " + name)
        if not matches_disk(path, raw, offset):
            raise SystemExit("%s does not match the base disk at offset %d" % (name, offset))
        entries[name] = {"offset": offset, "path": path, "sha256": sha256(path), "size": os.path.getsize(path)}
    path = os.path.abspath(gbvendor)
    offset = table["GBVENDOR"][0] * SECTOR
    if not matches_disk(path, raw, offset):
        raise SystemExit("GBVENDOR does not match the base disk")
    entries["GBVENDOR"] = {"offset": offset, "path": path, "sha256": sha256(path), "size": os.path.getsize(path)}
    return {"format": "BOOT28-G01-source-inputs-v1", "lp_metadata_sha256": lp_digest, "partitions": entries,
            "physical_storage_written": False, "source_raw": os.path.abspath(raw),
            "source_size": os.path.getsize(raw)}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--raw", required=True)
    parser.add_argument("--partitions", required=True)
    parser.add_argument("--gbvendor", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args(argv)
    manifest = build(args.raw, args.partitions, args.gbvendor)
    with open(args.out + ".partial", "w") as stream:
        json.dump(manifest, stream, indent=1, sort_keys=True)
    os.replace(args.out + ".partial", args.out)
    print("wrote %s: %d partitions" % (args.out, len(manifest["partitions"])))
    return 0


if __name__ == "__main__":
    sys.exit(main())
