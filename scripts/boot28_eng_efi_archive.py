# BOOT28 native ENG EFI archive merger.
import gzip
import re
import stat
from pathlib import PurePosixPath

from boot28_eng_init_boot import raw_entries
from boot28_eng_ramdisk_archive import parse_cpio


PREFIX = "first_stage_ramdisk"
MARKER = b"BOOT28-PS4-ENG-EARLY-DIAGNOSTICS-v1\n"

REQUIRED_VENDOR = {
    "fstab.android-desktop",
    "system/bin/linker64",
    "system/bin/resize2fs",
    "system/bin/tune2fs",
}

FORBIDDEN = {
    "force_debuggable",
    "adb_debug.prop",
    "userdebug_plat_sepolicy.cil",
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read_entries(data):
    records, _ = raw_entries(data)
    result = {}

    for name, raw in records:
        path = PurePosixPath(name)

        require(
            not path.is_absolute()
            and ".." not in path.parts
            and path.as_posix() == name,
            f"Invalid archive path: {name}",
        )

        require(
            path.name not in FORBIDDEN,
            f"Forbidden debug override: {name}",
        )

        fields = [
            int(raw[6 + i * 8:14 + i * 8], 16)
            for i in range(13)
        ]

        start = (110 + fields[11] + 3) & ~3
        payload = raw[start:start + fields[6]]

        require(
            len(payload) == fields[6],
            f"Truncated payload: {name}",
        )

        metadata = tuple(
            fields[1:6] + fields[7:11]
        )

        record = (metadata, payload)

        if name in result:
            require(
                stat.S_ISDIR(metadata[0])
                and result[name] == record,
                f"Duplicate archive entry: {name}",
            )
        else:
            result[name] = record

    return result


def encode_entry(name, record, inode):
    metadata, payload = record

    mode, uid, gid, nlink, mtime, devmajor, devminor, rmajor, rminor = metadata

    encoded_name = name.encode("utf-8") + bytes(1)

    fields = [
        inode, mode, uid, gid, nlink, mtime,
        len(payload), devmajor, devminor,
        rmajor, rminor, len(encoded_name), 0,
    ]

    output = bytearray(
        b"070701" + "".join(
            f"{field:08x}" for field in fields
        ).encode("ascii")
    )

    output.extend(encoded_name)
    output.extend(bytes((-len(output)) % 4))
    output.extend(payload)
    output.extend(bytes((-len(output)) % 4))

    return bytes(output)


def encode_archive(entries):
    output = bytearray()

    for inode, name in enumerate(
        sorted(entries), start=300000
    ):
        output.extend(
            encode_entry(name, entries[name], inode)
        )

    trailer = (
        (0, 0, 0, 1, 0, 0, 0, 0, 0),
        b"",
    )

    output.extend(
        encode_entry(
            "TRAILER!!!",
            trailer,
            300000 + len(entries),
        )
    )

    output.extend(bytes((-len(output)) % 256))

    return bytes(output)


def executable(record):
    metadata, payload = record

    return (
        stat.S_ISREG(metadata[0])
        and bool(metadata[0] & 0o100)
        and metadata[1:3] == (0, 0)
        and not metadata[0] & 0o022
        and bool(payload)
    )


def valid_vendor_path(name):
    if name in REQUIRED_VENDOR:
        return True

    return bool(re.fullmatch(
        r"system/lib64/[A-Za-z0-9_.+\-]+\.so(?:\.[0-9]+)*",
        name,
    ))


def complete_efi_structure(generic):
    """Create only the missing GKI mount-point directory scaffold.

    EFI already canonically encodes archive metadata; no historical file,
    device record, or binary is imported into this native derivative.
    """
    base = read_entries(generic)
    if PREFIX in base:
        require(stat.S_ISDIR(base[PREFIX][0][0]), "Invalid first-stage directory")
        return generic, []
    require(not any(name.startswith(PREFIX + "/") for name in base),
            "Incomplete first-stage directory hierarchy")
    names = [PREFIX] + [PREFIX + "/" + name for name in (
        "debug_ramdisk", "dev", "metadata", "mnt", "proc",
        "second_stage_resources", "sys",
    )]
    directory = ((stat.S_IFDIR | 0o755, 0, 0, 1, 0, 0, 0, 0, 0), b"")
    expected = dict(base)
    expected.update({name: directory for name in names})
    result = encode_archive(expected)
    parse_cpio(result)
    require(read_entries(result) == expected, "EFI scaffold roundtrip mismatch")
    return result, sorted(names)


def merge_efi_archives(generic, vendor, approved_vendor_paths):
    base = read_entries(generic)
    extra = read_entries(vendor)

    approved = set(approved_vendor_paths)

    require(
        REQUIRED_VENDOR <= approved,
        "Missing required vendor resource",
    )

    require(
        all(valid_vendor_path(name) for name in approved),
        "Unapproved vendor resource path",
    )

    for name in ("init", "system/bin/snapuserd_ramdisk"):
        require(
            name in base and executable(base[name]),
            f"Missing native executable: {name}",
        )

    require(
        "boot28-debug-enable" in base
        and stat.S_ISREG(base["boot28-debug-enable"][0][0])
        and base["boot28-debug-enable"][1] == MARKER,
        "Invalid ENG diagnostic marker",
    )

    for name in (PREFIX, "debug_ramdisk"):
        require(
            name in base
            and stat.S_ISDIR(base[name][0][0]),
            f"Missing native directory: {name}",
        )

    require(
        not any(
            PurePosixPath(name).name.startswith("fstab.")
            for name in base
        ),
        "Unexpected generic ramdisk fstab",
    )

    actual = {
        name for name, record in extra.items()
        if not stat.S_ISDIR(record[0][0])
    }

    require(
        actual == approved,
        "Vendor archive differs from approved inventory",
    )

    directories = {
        parent.as_posix()
        for name in approved
        for parent in PurePosixPath(name).parents
        if parent.as_posix() != "."
    }

    require(
        set(extra) == approved | directories,
        "Unexpected or missing vendor directory",
    )

    for name in sorted(approved):
        record = extra[name]

        require(
            stat.S_ISREG(record[0][0])
            and record[0][1:3] == (0, 0)
            and not record[0][0] & 0o022
            and bool(record[1]),
            f"Invalid vendor file: {name}",
        )

        if name.startswith("system/bin/"):
            require(
                executable(record),
                f"Invalid vendor executable: {name}",
            )

    for name, record in sorted(extra.items()):
        destination = PREFIX + "/" + name

        if destination in base:
            require(
                stat.S_ISDIR(record[0][0])
                and base[destination] == record,
                f"Conflicting EFI archive entry: {destination}",
            )
        else:
            base[destination] = record

    result = encode_archive(base)

    parse_cpio(result)

    require(
        read_entries(result) == base,
        "EFI archive round-trip mismatch",
    )

    return result


def compress_efi_archive(data):
    parse_cpio(data)
    return gzip.compress(data, compresslevel=9, mtime=0)
