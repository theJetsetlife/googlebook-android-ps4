
import hashlib
import struct

from boot28_eng_gpt_readback import (
    verify_source_bindings,
    digest_range,
)

from boot28_eng_provenance import sha256
from boot28_eng_signing import checked_path


SECTOR = 512
SUPER_OFFSET = 1458176 * SECTOR
SUPER_SIZE = 12884901888
METADATA_REGION = 1048576

# The exact super layouts of the reviewed Ruby releases, (start sector, bytes) per logical partition. The
# assembled image keeps the source release's layout, so a source with any other layout is refused.
LAYOUTS = {
    "16452207": {
        "system_a": (2048, 1133674496),
        "system_b": (2217984, 4406931456),
        "vendor_a": (10825728, 387108864),
        "product_a": (11583488, 1971519488),
        "system_ext_a": (15435776, 252346368),
        "system_dlkm_a": (15929344, 9232384),
        "vendor_dlkm_a": (15947776, 18096128),
    },
    "17068098": {
        "system_a": (2048, 1134948352),
        "system_b": (2220032, 4407029760),
        "vendor_a": (10827776, 480358400),
        "product_a": (11767808, 1975693312),
        "system_ext_a": (15628288, 252407808),
        "system_dlkm_a": (16121856, 9248768),
        "vendor_dlkm_a": (16140288, 18096128),
    },
}
EXPECTED = LAYOUTS["16452207"]


def known_sizes(partition):
    """Every reviewed size of one logical partition."""
    return {table[partition][1] for table in LAYOUTS.values()}


def release_of(layout):
    """The reviewed release whose layout this is, or None."""
    for release, table in LAYOUTS.items():
        if all(tuple(layout.get(p, ())) == e for p, e in table.items()):
            return release
    return None

EMPTY = {
    "vendor_b",
    "product_b",
    "system_ext_b",
    "system_dlkm_b",
    "vendor_dlkm_b",
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def checked_digest(data, offset):
    require(
        offset >= 0 and offset + 32 <= len(data),
        "Invalid checksum field",
    )

    expected = data[offset:offset + 32]

    payload = (
        data[:offset]
        + bytes(32)
        + data[offset + 32:]
    )

    require(
        hashlib.sha256(payload).digest() == expected,
        "LP metadata checksum mismatch",
    )


def name(data):
    return data.split(b"\0", 1)[0].decode("ascii")


def validate_layout(layout):
    require(
        set(layout) == set(EXPECTED) | EMPTY,
        "Unexpected logical partition inventory",
    )

    ranges = []

    for partition, (sector, size) in layout.items():
        if partition in EMPTY:
            require(
                sector == 0 and size == 0,
                f"Unexpected allocated partition: {partition}",
            )
            continue

        start = sector * SECTOR
        end = start + size

        require(
            start >= METADATA_REGION
            and start % METADATA_REGION == 0
            and size > 0
            and size % SECTOR == 0
            and end <= SUPER_SIZE,
            f"Invalid logical extent: {partition}",
        )

        ranges.append((start, end, partition))

    ranges.sort()

    for previous, current in zip(ranges, ranges[1:]):
        require(
            previous[1] <= current[0],
            "Overlapping logical extents",
        )

    if release_of(layout) is None:
        differing = sorted(p for p, e in EXPECTED.items() if tuple(layout[p]) != e)
        require(False, f"Unsupported logical geometry: {differing[0]}")


def decode_geometry(data):
    magic, size = struct.unpack_from("<II", data)

    require(
        magic == 0x616c4467 and size == 52,
        "Unsupported LP geometry header",
    )

    checked_digest(data[:size], 8)

    result = struct.unpack_from("<III", data, 40)

    require(
        result == (65536, 3, 4096),
        "Unexpected metadata geometry",
    )

    return result


def decode_metadata(data):
    magic, major, minor, header_size = (
        struct.unpack_from("<IHHI", data)
    )

    require(
        (magic, major, minor, header_size)
        == (0x414c5030, 10, 2, 256),
        "Unsupported LP metadata header",
    )

    header = data[:header_size]
    checked_digest(header, 12)

    tables_size = struct.unpack_from("<I", header, 44)[0]

    require(
        0 < tables_size <= len(data) - header_size,
        "Invalid LP table size",
    )

    tables = data[header_size:header_size + tables_size]

    require(
        hashlib.sha256(tables).digest() == header[48:80],
        "LP table checksum mismatch",
    )

    require(
        struct.unpack_from("<I", header, 128)[0] == 1,
        "Unsupported LP metadata flags",
    )

    records = []
    ranges = []

    for index, expected_size in enumerate((52, 24, 48, 64)):
        offset, count, size = struct.unpack_from(
            "<III", header, 80 + index * 12
        )

        end = offset + count * size

        require(
            size == expected_size
            and count > 0
            and end <= tables_size,
            "Invalid LP table descriptor",
        )

        ranges.append((offset, end))

        records.append([
            tables[pos:pos + size]
            for pos in range(offset, end, size)
        ])

    ranges.sort()

    for previous, current in zip(ranges, ranges[1:]):
        require(
            previous[1] <= current[0],
            "Overlapping LP metadata tables",
        )

    partitions, extents, groups, devices = records

    require(
        len(partitions) == 12
        and len(extents) == 7
        and len(groups) == 3
        and len(devices) == 1,
        "Unexpected LP table inventory",
    )

    first, alignment, alignment_offset, capacity, device, flags = (
        struct.unpack("<QIIQ36sI", devices[0])
    )

    require(
        (first, alignment, alignment_offset, capacity, name(device), flags)
        == (2048, 1048576, 0, SUPER_SIZE, "super", 0),
        "Unsupported super block device",
    )

    layout = {}
    used = set()
    group_usage = [0] * len(groups)

    for entry in partitions:
        label, attributes, first_extent, count, group = (
            struct.unpack("<36sIIII", entry)
        )

        label = name(label)

        require(
            label not in layout
            and attributes == 1
            and group < len(groups)
            and first_extent + count <= len(extents),
            "Invalid LP partition entry",
        )

        if count == 0:
            layout[label] = [0, 0]
            continue

        require(
            count == 1 and first_extent not in used,
            "Unsupported or shared logical extent",
        )

        used.add(first_extent)

        sectors, target_type, sector, source = (
            struct.unpack("<QIQI", extents[first_extent])
        )

        require(
            target_type == 0 and source == 0,
            "Unsupported logical extent mapping",
        )

        size = sectors * SECTOR

        layout[label] = [sector, size]
        group_usage[group] += size

    require(
        len(used) == len(extents),
        "Unreferenced logical extent",
    )

    for index, entry in enumerate(groups):
        label, flags, maximum = struct.unpack("<36sIQ", entry)

        require(
            flags == 0
            and (maximum == 0 or group_usage[index] <= maximum),
            "Invalid logical partition group",
        )

    validate_layout(layout)

    return {
        "partitions": layout,
        "tables_sha256": hashlib.sha256(tables).hexdigest(),
    }


def read_lp_layout(raw):
    raw = checked_path(raw)

    with raw.open("rb") as stream:
        stream.seek(SUPER_OFFSET)
        region = stream.read(METADATA_REGION)

    require(
        len(region) == METADATA_REGION,
        "Truncated super metadata region",
    )

    primary = decode_geometry(region[4096:8192])
    backup = decode_geometry(region[8192:12288])

    require(primary == backup, "LP geometry copies differ")

    maximum, count, block_size = primary

    require(
        12288 + maximum * count * 2 <= METADATA_REGION,
        "LP metadata extends into logical data",
    )

    records = []

    for index in range(count * 2):
        offset = 12288 + index * maximum

        records.append(
            decode_metadata(region[offset:offset + maximum])
        )

    require(
        all(record == records[0] for record in records),
        "Primary and backup LP metadata records differ",
    )

    return {
        "metadata_records": len(records),
        "metadata_region_sha256": hashlib.sha256(region).hexdigest(),
        "partitions": records[0]["partitions"],
        "tables_sha256": records[0]["tables_sha256"],
    }


def verify_full_source_bindings(args, unchanged):
    result = verify_source_bindings(args, unchanged)

    raw = checked_path(args.source_image)
    layout = read_lp_layout(raw)

    for partition in ("system", "vendor", "product", "system_ext"):
        image = checked_path(
            getattr(args, partition + "_image")
        )

        require(
            image.stat().st_size
            == layout["partitions"][partition + "_a"][1],
            f"Candidate logical capacity mismatch: {partition}",
        )

    retained = {}

    for partition in ("system_dlkm", "vendor_dlkm"):
        sector, size = layout["partitions"][partition + "_a"]

        reference = checked_path(unchanged[partition])

        require(
            reference.stat().st_size == size,
            f"Retained logical size mismatch: {partition}",
        )

        actual = digest_range(
            raw,
            SUPER_OFFSET + sector * SECTOR,
            size,
        )

        require(
            actual == sha256(reference),
            f"Retained logical source mismatch: {partition}",
        )

        retained[partition] = actual

    result["logical"] = {
        "layout": layout,
        "retained_sha256": retained,
    }

    return result
