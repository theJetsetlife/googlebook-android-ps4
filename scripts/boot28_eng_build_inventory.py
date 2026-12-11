
import argparse
import json
import os
import re
from pathlib import Path

from boot28_eng_bundle import SYMLINKS

from boot28_eng_provenance import (
    regular_file,
    sha256,
)


HOST_TOOLS = frozenset(
    "host/linux-x86/bin/" + name
    for name in (
        "avbtool",
        "fec",
        "lpdump",
        "lpunpack",
        "mkbootfs",
        "mkbootimg",
        "unpack_bootimg",
    )
)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read_host_hashes(manifest):
    result = {}

    for line in manifest.read_text().splitlines():
        match = re.fullmatch(
            r"([0-9a-f]{64}) [ *](.+)",
            line,
        )

        require(
            match is not None,
            "Invalid host tool checksum record",
        )

        checksum, relative = match.groups()

        require(
            relative in HOST_TOOLS
            and relative not in result,
            "Invalid host tool checksum record",
        )

        result[relative] = checksum

    require(
        bool(result),
        "Invalid host tool checksum record",
    )

    return result


def collect_host_tools(out):
    result = {}

    for relative in sorted(HOST_TOOLS):
        tool = regular_file(out, relative)

        require(
            tool.stat().st_size > 0
            and os.access(tool, os.X_OK),
            f"Invalid native host tool: {relative}",
        )

        result[relative] = sha256(tool)

    return result


def collect_symlinks(out):
    result = {}

    for source, expected in SYMLINKS.values():
        path = out / source

        require(
            path.parent.resolve() == path.parent
            and path.is_symlink(),
            f"Missing native symlink: {source}",
        )

        target = os.readlink(path)

        require(
            target == expected,
            f"Unexpected native symlink target: {source}",
        )

        relative = (
            Path(source).parent / expected
        ).as_posix()

        regular_file(out, relative)

        result[source] = target

    return result


def verify_all_host_tools(evidence):
    manifest = regular_file(
        evidence.evidence_dir,
        "host-tool-sha256.txt",
    )

    recorded = read_host_hashes(manifest)

    require(
        set(recorded) == HOST_TOOLS,
        "Incomplete native host tool inventory",
    )

    require(
        recorded == collect_host_tools(evidence.out_dir),
        "Native host tool inventory checksum mismatch",
    )

    return recorded


def write_inventory(out, record):
    out = Path(out).resolve(strict=True)
    record = Path(record).resolve(strict=True)

    hosts = collect_host_tools(out)
    links = collect_symlinks(out)

    outputs = {
        record / "host-tool-sha256.txt": "".join(
            f"{checksum}  {relative}\n"
            for relative, checksum in sorted(hosts.items())
        ),
        record / "artifact-symlinks.json": (
            json.dumps(links, indent=2, sort_keys=True) + "\n"
        ),
    }

    for path in outputs:
        require(
            not path.exists() and not path.is_symlink(),
            f"Evidence already exists: {path}",
        )

    created = []

    try:
        for path, content in outputs.items():
            with path.open("x") as stream:
                created.append(path)
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())

    except Exception:
        for path in created:
            path.unlink()
        raise

    print("PASS: Native host tools:", len(hosts))
    print("PASS: Native artifact symlinks:", len(links))


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, required=True)

    args = parser.parse_args()

    write_inventory(args.out, args.evidence)


if __name__ == "__main__":
    main()
