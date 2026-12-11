"""Verify the contents of a generated BOOT28 ENG ramdisk."""

import gzip
import hashlib
import json
import re
import stat
import subprocess
from pathlib import Path

FORBIDDEN = {
    "force_debuggable",
    "adb_debug.prop",
    "userdebug_plat_sepolicy.cil",
}

MAX_UNCOMPRESSED = 128 * 1024 * 1024


def digest(data):
    return hashlib.sha256(data).hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def decode_image(image):
    image = Path(image)
    raw = image.read_bytes()

    if raw.startswith(b"\x1f\x8b"):
        with gzip.open(image, "rb") as stream:
            data = stream.read(MAX_UNCOMPRESSED + 1)
        compression = "gzip"

    elif raw.startswith((
        b"\x02\x21\x4c\x18",
        b"\x04\x22\x4d\x18",
    )):
        result = subprocess.run(
            ["lz4", "-dc", str(image)],
            check=True,
            capture_output=True,
        )
        data = result.stdout
        compression = "lz4"

    elif raw.startswith(b"070701"):
        data = raw
        compression = "none"

    else:
        raise ValueError("Unsupported ramdisk compression")

    require(
        0 < len(data) <= MAX_UNCOMPRESSED,
        "Invalid uncompressed ramdisk size",
    )

    return data, compression


def canonical_name(name):
    require(
        name
        and not name.startswith("/")
        and all(
            part not in ("", ".", "..")
            for part in name.split("/")
        ),
        f"Unsafe archive path: {name}",
    )

    require(
        not FORBIDDEN.intersection(name.split("/")),
        f"Forbidden debug override: {name}",
    )

    return name


def parse_cpio(data):
    entries = {}
    offset = 0
    trailer_seen = False

    while offset < len(data):
        require(
            offset + 110 <= len(data),
            "Truncated CPIO header",
        )

        header = data[offset:offset + 110]

        require(
            header[:6] in (b"070701", b"070702"),
            f"Invalid CPIO magic at {offset}",
        )

        require(
            re.fullmatch(b"[0-9a-fA-F]{104}", header[6:]),
            "Malformed CPIO header fields",
        )

        fields = [
            int(header[6 + i * 8:14 + i * 8], 16)
            for i in range(13)
        ]

        (
            inode, mode, uid, gid, nlink,
            mtime, size, devmajor, devminor,
            rdevmajor, rdevminor, namesize, checksum,
        ) = fields

        name_start = offset + 110
        name_end = name_start + namesize

        require(
            namesize > 0 and name_end <= len(data),
            "Invalid CPIO name size",
        )

        name_bytes = data[name_start:name_end]

        require(
            name_bytes.endswith(b"\0")
            and b"\0" not in name_bytes[:-1],
            "Invalid CPIO filename terminator",
        )

        name = name_bytes[:-1].decode("utf-8")

        start = (name_end + 3) & ~3
        end = start + size
        offset = (end + 3) & ~3

        require(
            end <= len(data) and offset <= len(data),
            f"Truncated CPIO payload: {name}",
        )

        require(
            not any(data[name_end:start])
            and not any(data[end:offset]),
            f"Invalid CPIO alignment padding: {name}",
        )

        payload = data[start:end]

        if header[:6] == b"070702":
            require(
                sum(payload) & 0xFFFFFFFF == checksum,
                f"CPIO checksum mismatch: {name}",
            )

        if name == "TRAILER!!!":
            require(size == 0, "Invalid CPIO trailer")
            require(
                not any(data[offset:]),
                "Unexpected data after CPIO trailer",
            )
            trailer_seen = True
            break

        name = canonical_name(name)

        record = {
            "uid": uid,
            "gid": gid,
            "mode": oct(stat.S_IMODE(mode)),
        }

        if stat.S_ISREG(mode):
            require(nlink == 1, f"Unsupported hardlink: {name}")

            record.update({
                "kind": "file",
                "size": size,
                "sha256": digest(payload),
            })

        elif stat.S_ISDIR(mode):
            require(size == 0, f"Directory payload: {name}")
            record["kind"] = "directory"

        elif stat.S_ISLNK(mode):
            record.update({
                "kind": "symlink",
                "target": payload.decode("utf-8"),
            })

        elif stat.S_ISCHR(mode) or stat.S_ISBLK(mode):
            require(size == 0, f"Device node payload: {name}")

            record.update({
                "kind": (
                    "character_device"
                    if stat.S_ISCHR(mode)
                    else "block_device"
                ),
                "major": rdevmajor,
                "minor": rdevminor,
            })

        else:
            raise ValueError(
                f"Unsupported archive entry: {name}"
            )

        if name in entries:
            require(
                record["kind"] == "directory"
                and entries[name] == record,
                f"Conflicting duplicate archive entry: {name}",
            )
        else:
            entries[name] = record

    require(trailer_seen, "Missing CPIO trailer")

    for name in entries:
        parts = name.split("/")

        for index in range(1, len(parts)):
            parent = "/".join(parts[:index])

            require(
                entries.get(parent, {}).get("kind")
                == "directory",
                f"Invalid archive parent: {parent}",
            )

    return entries


def read_node_list(path):
    if not path.exists():
        return {}, None

    require(
        path.is_file() and not path.is_symlink(),
        "Invalid ramdisk node list",
    )

    data = path.read_bytes()
    records = {}

    for line in data.decode("utf-8").splitlines():
        line = line.strip()

        if not line or line.startswith("#"):
            continue

        fields = line.split()

        require(
            len(fields) in (5, 8),
            f"Invalid ramdisk node declaration: {line}",
        )

        kind, name, mode, uid, gid = fields[:5]
        name = canonical_name(name)

        require(
            name not in records,
            f"Duplicate ramdisk node: {name}",
        )

        record = {
            "declared_mode": oct(int(mode, 8)),
            "declared_uid": int(uid),
            "declared_gid": int(gid),
        }

        if kind == "dir" and len(fields) == 5:
            record["kind"] = "directory"

        elif kind == "nod" and len(fields) == 8:
            device_type, major, minor = fields[5:]

            require(
                device_type in ("c", "b"),
                f"Invalid device type: {name}",
            )

            record.update({
                "kind": (
                    "character_device"
                    if device_type == "c"
                    else "block_device"
                ),
                "major": int(major),
                "minor": int(minor),
            })

        else:
            raise ValueError(f"Invalid node declaration: {name}")

        records[name] = record

    return records, digest(data)


def verify_archive(report, image, node_list):
    image = Path(image)
    node_list = Path(node_list)

    require(
        digest(image.read_bytes())
        == report["ramdisk_image_sha256"],
        "Ramdisk image changed after staging inventory",
    )

    data, compression = decode_image(image)
    entries = parse_cpio(data)

    staging = report["entries"]
    nodes, node_list_hash = read_node_list(node_list)

    expected_names = set(staging) | set(nodes)

    require(
        set(entries) == expected_names,
        "Ramdisk inventory mismatch: "
        f"missing={sorted(expected_names - set(entries))}; "
        f"unexpected={sorted(set(entries) - expected_names)}",
    )

    for name, expected in staging.items():
        actual = entries[name]

        require(
            actual["kind"] == expected["kind"],
            f"Archive entry type mismatch: {name}",
        )

        if expected["kind"] == "file":
            require(
                actual["size"] == expected["size"]
                and actual["sha256"] == expected["sha256"],
                f"Archive file content mismatch: {name}",
            )

        elif expected["kind"] == "symlink":
            require(
                actual["target"] == expected["target"],
                f"Archive symlink mismatch: {name}",
            )

    for name, expected in nodes.items():
        actual = entries[name]

        require(
            actual["kind"] == expected["kind"],
            f"Archive node type mismatch: {name}",
        )

        if expected["kind"] != "directory":
            require(
                actual["major"] == expected["major"]
                and actual["minor"] == expected["minor"],
                f"Archive device number mismatch: {name}",
            )

    init = entries.get("init", {})
    mode = int(init.get("mode", "0"), 8)

    require(
        init.get("kind") == "file"
        and init["size"] > 0
        and init["uid"] == 0
        and init["gid"] == 0
        and mode & 0o100
        and not mode & 0o022,
        "Invalid first-stage init ownership or permissions",
    )

    require(
        entries.get("debug_ramdisk", {}).get("kind")
        == "directory",
        "Archive missing debug_ramdisk mount point",
    )

    require(
        digest(image.read_bytes())
        == report["ramdisk_image_sha256"],
        "Ramdisk image changed during verification",
    )

    return {
        "archive_contents_verified": True,
        "archive_compression": compression,
        "archive_uncompressed_sha256": digest(data),
        "archive_uncompressed_size": len(data),
        "archive_entries": dict(sorted(entries.items())),
        "archive_node_list_sha256": node_list_hash,
        "declared_nodes": nodes,
        "archive_metadata_recorded": True,
        "archive_metadata_policy_verified": False,
        "runtime_verified": False,
    }
