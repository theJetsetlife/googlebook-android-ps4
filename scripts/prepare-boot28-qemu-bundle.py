#!/usr/bin/env python3
"""Prepare a BOOT28 QEMU boot bundle with the compiled candidate first-stage init.

The PS4 probe initramfs is kept local. This utility copies its kernel inputs,
replaces only the root ``init`` member in its concatenated newc archives, and
adds the explicit permissive SELinux boot argument for development runs.
"""

import argparse
import gzip
import hashlib
import json
from pathlib import Path
import re
import shutil
import stat


HEADER_SIZE = 110
ALIGN = 4
BOOT_FILES = ("bzImage", "initramfs.cpio.gz", "bootargs.txt", "vram.txt",
              "kernel.config", "GB01.json")


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sha256_file(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def align4(value):
    return (value + ALIGN - 1) & ~(ALIGN - 1)


def parse_newc(data):
    """Parse concatenated ``070701`` newc archives without extracting paths."""
    entries = []
    offset = 0
    while offset < len(data):
        gap_start = offset
        while offset < len(data) and data[offset:offset + 6] != b"070701":
            if data[offset] != 0:
                raise ValueError(f"unexpected non-padding byte at initramfs offset {offset}")
            offset += 1
        if offset == len(data):
            break
        start = offset
        if start + HEADER_SIZE > len(data):
            raise ValueError("truncated newc header")
        header = data[start:start + HEADER_SIZE]
        fields = [int(header[index:index + 8], 16)
                  for index in range(6, HEADER_SIZE, 8)]
        namesize = fields[11]
        filesize = fields[6]
        if namesize < 1:
            raise ValueError("newc entry has an empty filename")
        name_start = start + HEADER_SIZE
        name_end = name_start + namesize
        data_start = align4(name_end)
        data_end = data_start + filesize
        end = align4(data_end)
        if end > len(data):
            raise ValueError("truncated newc name or file payload")
        raw_name = data[name_start:name_end]
        if not raw_name.endswith(b"\0"):
            raise ValueError("newc filename is not NUL terminated")
        try:
            name = raw_name[:-1].decode("utf-8")
        except UnicodeDecodeError as error:
            raise ValueError("newc filename is not UTF-8") from error
        entries.append({
            "name": name,
            "header": header,
            "fields": fields,
            "start": start,
            "end": end,
            "gap": data[gap_start:start],
            "name_region": data[name_start:data_start],
            "payload": data[data_start:data_end],
            "raw": data[start:end],
        })
        offset = end
    return entries, data[offset:]


def replace_newc_file(data, name, replacement):
    entries, trailing = parse_newc(data)
    matches = [entry for entry in entries if entry["name"] == name]
    if len(matches) != 1:
        raise ValueError(f"expected exactly one {name!r} newc member; found {len(matches)}")
    target = matches[0]
    fields = target["fields"]
    if stat.S_IFMT(fields[1]) != stat.S_IFREG:
        raise ValueError(f"newc member {name!r} is not a regular file")
    if fields[2] != 0 or fields[3] != 0:
        raise ValueError(f"newc member {name!r} is not root-owned")
    if fields[4] != 1:
        raise ValueError(f"newc member {name!r} is hard-linked; refusing to replace one link")
    if len(replacement) > 0xFFFFFFFF:
        raise ValueError("replacement exceeds the newc 32-bit file-size limit")

    new_header = bytearray(target["header"])
    new_header[54:62] = f"{len(replacement):08x}".encode("ascii")
    new_payload = bytes(replacement)
    name_region = target["name_region"]
    record = bytes(new_header) + name_region + new_payload
    record += b"\0" * (align4(len(record)) - len(record))

    result = bytearray()
    cursor = 0
    for entry in entries:
        result.extend(data[cursor:entry["start"]])
        if entry is target:
            result.extend(record)
        else:
            result.extend(entry["raw"])
        cursor = entry["end"]
    result.extend(data[cursor:])

    verified, _ = parse_newc(bytes(result))
    if len(entries) != len(verified):
        raise ValueError("newc entry count changed while replacing init")
    for before, after in zip(entries, verified):
        if before["name"] != after["name"]:
            raise ValueError("newc entry order changed while replacing init")
        if before is target:
            if after["payload"] != replacement:
                raise ValueError("new init payload failed round-trip validation")
            if before["fields"][:6] != after["fields"][:6] or before["fields"][7:] != after["fields"][7:]:
                raise ValueError("new init owner, mode, link, or device metadata changed")
        elif before["raw"] != after["raw"]:
            raise ValueError(f"unrelated newc member changed: {before['name']}")
    return bytes(result), target["payload"], fields


def verify_source_checksums(source):
    checksum_file = source / "SHA256SUMS"
    if not checksum_file.is_file():
        raise ValueError(f"missing source boot bundle checksum list: {checksum_file}")
    checked = 0
    for line_number, line in enumerate(checksum_file.read_text().splitlines(), 1):
        match = re.fullmatch(r"([0-9a-fA-F]{64})\s+[* ]?(.+)", line)
        if not match:
            raise ValueError(f"malformed SHA256SUMS line {line_number}")
        expected, relative_name = match.groups()
        relative = Path(relative_name)
        if relative.is_absolute() or ".." in relative.parts:
            raise ValueError(f"unsafe filename in source SHA256SUMS: {relative_name}")
        path = (source / relative).resolve(strict=True)
        if not path.is_relative_to(source.resolve()):
            raise ValueError(f"source checksum path escapes its bundle: {relative_name}")
        if sha256_file(path).lower() != expected.lower():
            raise ValueError(f"source bundle checksum mismatch: {relative_name}")
        checked += 1
    return checked


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-bundle", type=Path, required=True,
                        help="existing local BOOT27 PS4 kernel/initramfs bundle")
    parser.add_argument("--compiled-init", type=Path, required=True,
                        help="Jaguar-targeted PS4 product first-stage init")
    parser.add_argument("--output", type=Path, required=True,
                        help="new QEMU-only boot bundle directory")
    parser.add_argument("--qemu-kernel", type=Path,
                        help="existing ACK kernel built for QEMU validation")
    parser.add_argument("--qemu-kernel-config", type=Path,
                        help="configuration from the same QEMU kernel build")
    args = parser.parse_args()
    if bool(args.qemu_kernel) != bool(args.qemu_kernel_config):
        parser.error("--qemu-kernel and --qemu-kernel-config must be supplied together")

    source = args.source_bundle.expanduser().resolve(strict=True)
    if not source.is_dir():
        raise SystemExit(f"source boot bundle is not a directory: {source}")
    compiled_init = args.compiled_init.expanduser().resolve(strict=True)
    if not compiled_init.is_file():
        raise SystemExit(f"compiled init is not a regular file: {compiled_init}")
    init_bytes = compiled_init.read_bytes()
    if len(init_bytes) < 20 or init_bytes[:4] != b"\x7fELF" or init_bytes[4] != 2 or init_bytes[5] != 1:
        raise SystemExit("compiled init is not a little-endian ELF64 binary")
    machine = int.from_bytes(init_bytes[18:20], "little")
    if machine != 62:
        raise SystemExit(f"compiled init ELF machine is {machine}, expected x86-64 (62)")

    try:
        checksum_count = verify_source_checksums(source)
    except (OSError, ValueError) as error:
        raise SystemExit(f"source boot bundle validation failed: {error}") from error
    inputs = {}
    for name in BOOT_FILES:
        path = source / name
        if not path.is_file() or path.is_symlink():
            raise SystemExit(f"missing regular boot input: {path}")
        inputs[name] = path

    source_kernel_hash = sha256_file(inputs["bzImage"])
    if args.qemu_kernel:
        kernel = args.qemu_kernel.expanduser().resolve(strict=True)
        config = args.qemu_kernel_config.expanduser().resolve(strict=True)
        if not kernel.is_file() or not config.is_file():
            parser.error("QEMU kernel and configuration must be regular files")
        if "CONFIG_DRM_VIRTIO_GPU=y" not in config.read_text().splitlines():
            parser.error("QEMU kernel configuration must enable built-in Virtio GPU")
        inputs["bzImage"] = kernel
        inputs["kernel.config"] = config

    try:
        old_archive = gzip.decompress(inputs["initramfs.cpio.gz"].read_bytes())
        new_archive, old_init, old_fields = replace_newc_file(old_archive, "init", init_bytes)
    except (OSError, ValueError) as error:
        raise SystemExit(f"initramfs validation failed: {error}") from error

    bootargs = inputs["bootargs.txt"].read_text().split()
    bootargs = [arg for arg in bootargs if arg.split("=", 1)[0] != "androidboot.selinux"]
    bootargs.append("androidboot.selinux=permissive")
    command_line = " ".join(bootargs) + "\n"
    if len(command_line.strip().encode()) > 2047:
        raise SystemExit("prepared kernel command line exceeds the Linux limit")

    output = args.output.expanduser().resolve()
    if output.exists():
        raise SystemExit(f"refusing to overwrite existing QEMU boot bundle: {output}")
    output.mkdir(parents=True)
    for name in BOOT_FILES:
        if name == "initramfs.cpio.gz":
            (output / name).write_bytes(gzip.compress(new_archive, mtime=0))
        elif name == "bootargs.txt":
            (output / name).write_text(command_line)
        else:
            shutil.copy2(inputs[name], output / name)
    shutil.copy2(source / "SHA256SUMS", output / "SOURCE-SHA256SUMS")

    report = {
        "format": "BOOT28-QEMU-boot-bundle",
        "source_bundle": "existing BOOT27 PS4 boot bundle",
        "source_bundle_sha256sum_entries_verified": checksum_count,
        "source_kernel_sha256": source_kernel_hash,
        "qemu_kernel_sha256": sha256_file(output / "bzImage"),
        "qemu_kernel_config_sha256": sha256_file(output / "kernel.config"),
        "qemu_kernel_override": bool(args.qemu_kernel),
        "kernel_config_pairing": "operator-supplied build pair; runtime verification required",
        "compiled_init_sha256": sha256_bytes(init_bytes),
        "compiled_init_elf_machine": "x86_64",
        "original_ramdisk_init_sha256": sha256_bytes(old_init),
        "original_ramdisk_init_mode": oct(old_fields[1]),
        "original_ramdisk_init_uid": old_fields[2],
        "original_ramdisk_init_gid": old_fields[3],
        "qemu_initramfs_sha256": sha256_file(output / "initramfs.cpio.gz"),
        "source_initramfs_sha256": sha256_file(inputs["initramfs.cpio.gz"]),
        "source_bootargs_sha256": sha256_file(inputs["bootargs.txt"]),
        "qemu_bootargs_sha256": sha256_file(output / "bootargs.txt"),
        "bootarg_changes": ["androidboot.selinux=permissive added for development"],
        "original_bundle_unchanged": True,
        "physical_storage_written": False,
    }
    (output / "boot-bundle.json").write_text(json.dumps(report, indent=2) + "\n")
    sums = []
    for path in sorted(output.iterdir()):
        if path.is_file() and path.name not in {"SHA256SUMS", "boot-bundle.json"}:
            sums.append(f"{sha256_file(path)}  {path.name}")
    (output / "SHA256SUMS").write_text("\n".join(sums) + "\n")
    print(f"Prepared QEMU boot bundle: {output}")
    print(f"Installed compiled first-stage init ({len(init_bytes)} bytes); added permissive SELinux bootarg.")


if __name__ == "__main__":
    main()
