
import hashlib
import json
import os
import subprocess
from pathlib import Path

from boot28_eng_signing import checked_path
from boot28_eng_provenance import sha256


SECTOR = 512
RAW_SIZE = 19786646016
CHUNK = 8 * 1024 * 1024

FIXED_GEOMETRY = {
    "super": (1458176, 25165824),
    "vbmeta_a": (27942912, 8192),
    "init_boot_a": (28090368, 16384),
    "gbvendor": (37378048, 743424),
}

RETAINED_PHYSICAL = {
    "boot": 64 * 1024**2,
    "vendor_boot": 32 * 1024**2,
    "pvmfw": 4 * 1024**2,
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def normalize_gpt(table, raw_size):
    require(
        table.get("label") == "gpt"
        and table.get("unit") == "sectors"
        and table.get("sectorsize") == SECTOR,
        "Unsupported GPT format or sector geometry",
    )

    require(
        raw_size > 0 and raw_size % SECTOR == 0,
        "Invalid raw image length",
    )

    first = table["firstlba"]
    last = table["lastlba"]

    require(
        0 < first <= last < raw_size // SECTOR,
        "Invalid GPT usable sector range",
    )

    partitions = []

    for entry in table["partitions"]:
        start = entry["start"]
        size = entry["size"]

        require(
            type(start) is int
            and type(size) is int
            and size > 0
            and first <= start
            and start + size - 1 <= last,
            "Invalid GPT partition extent",
        )

        partitions.append({
            key: value
            for key, value in entry.items()
            if key != "node"
        })

    partitions.sort(key=lambda item: item["start"])

    previous_end = first

    for entry in partitions:
        require(
            entry["start"] >= previous_end,
            "Overlapping GPT partition extents",
        )

        previous_end = entry["start"] + entry["size"]

    return {
        "disk_id": table["id"],
        "firstlba": first,
        "lastlba": last,
        "sector_size": SECTOR,
        "partitions": partitions,
    }


def extent(gpt, name):
    matches = [
        entry
        for entry in gpt["partitions"]
        if entry.get("name", "").casefold() == name.casefold()
    ]

    require(
        len(matches) == 1,
        f"Missing or ambiguous GPT partition: {name}",
    )

    entry = matches[0]

    return (
        entry["start"] * SECTOR,
        entry["size"] * SECTOR,
    )


def read_gpt(raw):
    raw = checked_path(raw)

    require(
        raw.stat().st_size == RAW_SIZE,
        "Unsupported BOOT28 raw image size",
    )

    env = dict(os.environ)
    env["LC_ALL"] = "C"

    subprocess.run(
        ["sfdisk", "--verify", str(raw)],
        env=env,
        check=True,
        capture_output=True,
    )

    result = subprocess.run(
        ["sfdisk", "--json", str(raw)],
        env=env,
        check=True,
        capture_output=True,
        text=True,
    )

    table = json.loads(result.stdout)["partitiontable"]

    gpt = normalize_gpt(table, raw.stat().st_size)

    for name, (start, size) in FIXED_GEOMETRY.items():
        require(
            extent(gpt, name) == (
                start * SECTOR,
                size * SECTOR,
            ),
            f"Unexpected fixed GPT geometry: {name}",
        )

    for name, size in RETAINED_PHYSICAL.items():
        require(
            extent(gpt, name + "_a")[1] == size,
            f"Unexpected retained partition capacity: {name}",
        )

    return gpt


def digest_range(path, offset, size):
    require(
        offset >= 0
        and size >= 0
        and offset + size <= path.stat().st_size,
        "Invalid readback range",
    )

    result = hashlib.sha256()

    with path.open("rb") as stream:
        stream.seek(offset)

        while size:
            block = stream.read(min(CHUNK, size))

            require(
                bool(block),
                "Short raw image read",
            )

            result.update(block)
            size -= len(block)

    return result.hexdigest()


def bind_source_image(raw, gpt, name, reference):
    reference = checked_path(reference)
    offset, size = extent(gpt, name)

    require(
        reference.stat().st_size == size,
        f"Source reference size mismatch: {name}",
    )

    actual = digest_range(raw, offset, size)

    require(
        actual == sha256(reference),
        f"Source raw partition differs from reference: {name}",
    )

    return {
        "offset": offset,
        "size": size,
        "sha256": actual,
    }


def verify_source_bindings(args, unchanged):
    raw = checked_path(args.source_image)
    gpt = read_gpt(raw)

    init_report = json.loads(
        checked_path(args.init_boot_report).read_text()
    )

    references = {
        "vbmeta_a": args.original_vbmeta,
        "init_boot_a": init_report["source_init_boot"],
        **{
            name + "_a": unchanged[name]
            for name in RETAINED_PHYSICAL
        },
    }

    bindings = {
        name: bind_source_image(
            raw, gpt, name, reference
        )
        for name, reference in references.items()
    }

    require(
        bindings["init_boot_a"]["sha256"]
        == init_report["source_init_boot_sha256"],
        "Original init_boot report checksum mismatch",
    )

    return {
        "gpt": gpt,
        "source_partitions": bindings,
    }


def extract_extent(raw, target, offset, size):
    require(
        offset >= 0
        and size > 0
        and offset + size <= raw.stat().st_size,
        "Invalid extraction range",
    )

    with raw.open("rb") as source, target.open("xb") as output:
        source.seek(offset)

        remaining = size

        while remaining:
            block = source.read(min(CHUNK, remaining))

            require(
                bool(block),
                "Short partition extraction",
            )

            output.write(block)
            remaining -= len(block)

        output.flush()
        os.fsync(output.fileno())

    require(
        target.stat().st_size == size,
        "Incorrect extracted partition length",
    )


def verify_padded_payload(path, payload_size, expected_hash):
    capacity = path.stat().st_size

    require(
        0 < payload_size <= capacity,
        "Invalid partition payload size",
    )

    require(
        digest_range(path, 0, payload_size) == expected_hash,
        "Partition payload checksum mismatch",
    )

    with path.open("rb") as stream:
        stream.seek(payload_size)

        remaining = capacity - payload_size

        while remaining:
            block = stream.read(min(CHUNK, remaining))

            require(
                bool(block) and not any(block),
                "Nonzero trailing partition padding",
            )

            remaining -= len(block)


def readback_physical(
    args, raw, unpacked, source_binding, acceptance
):
    candidate_gpt = read_gpt(raw)

    require(
        candidate_gpt == source_binding["gpt"],
        "Assembled GPT differs from original",
    )

    result = {}

    for name in RETAINED_PHYSICAL:
        label = name + "_a"
        offset, size = extent(candidate_gpt, label)
        target = unpacked / (name + ".img")

        extract_extent(raw, target, offset, size)

        actual = sha256(target)

        require(
            actual == source_binding[
                "source_partitions"
            ][label]["sha256"],
            f"Retained physical partition changed: {name}",
        )

        result[label] = {
            "sha256": actual,
            "size": size,
        }

    offset, size = extent(candidate_gpt, "init_boot_a")

    init = unpacked / "init_boot.img"

    extract_extent(raw, init, offset, size)

    require(
        sha256(init)
        == acceptance["init_boot"]["image_sha256"],
        "Assembled init_boot checksum mismatch",
    )

    result["init_boot_a"] = {
        "sha256": sha256(init),
        "size": size,
    }

    offset, size = extent(candidate_gpt, "vbmeta_a")

    vbmeta = unpacked / "vbmeta_a.img"

    extract_extent(raw, vbmeta, offset, size)

    verify_padded_payload(
        vbmeta,
        Path(args.vbmeta_image).stat().st_size,
        acceptance["vbmeta"]["image_sha256"],
    )

    result["vbmeta_a"] = {
        "sha256": sha256(vbmeta),
        "size": size,
        "trailing_padding_verified": True,
    }

    return vbmeta, result
