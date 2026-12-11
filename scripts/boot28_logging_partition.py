"""Create and verify the GBLOG log partition inside a raw disk image.

The ENG image keeps its persistent log capture on the GBLOG GPT partition, which init mounts as
vfat at /oem/logs. The preserved baseline leaves that partition without a filesystem, so the
mount fails and every on-device capture is lost. The assembler formats it as part of the
candidate and checks the result before the image is accepted.
"""
import shutil
import struct
import subprocess
from pathlib import Path

SECTOR = 512
GBLOG_START_SECTOR = 38_121_472
GBLOG_SECTORS = 524_288
GBLOG_SIZE = GBLOG_SECTORS * SECTOR
GBLOG_LABEL = "GBLOG"
CLUSTER_SECTORS = 4


def _tool(name):
    path = shutil.which(name)
    if path is None:
        raise SystemExit(f"Required tool is missing: {name}")
    return path


def format_gblog(raw, start_sector=GBLOG_START_SECTOR, sectors=GBLOG_SECTORS):
    """Write a FAT32 filesystem labelled GBLOG over the partition range of `raw`."""
    if sectors % 2:
        raise ValueError("partition must be a whole number of KiB")
    subprocess.run(
        [_tool("mkfs.vfat"), "-F", "32", "-s", str(CLUSTER_SECTORS), "-n", GBLOG_LABEL,
         "--offset", str(start_sector), str(raw), str(sectors // 2)],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def read_boot_sector(raw, start_sector=GBLOG_START_SECTOR):
    with Path(raw).open("rb") as stream:
        stream.seek(start_sector * SECTOR)
        sector = stream.read(SECTOR)
    if len(sector) != SECTOR:
        raise ValueError("short read of the GBLOG boot sector")
    return {
        "signature": sector[510:512],
        "bytes_per_sector": struct.unpack_from("<H", sector, 11)[0],
        "sectors_per_cluster": sector[13],
        "total_sectors": struct.unpack_from("<I", sector, 32)[0],
        "fs_type": sector[82:90].rstrip(b" \0").decode("ascii", "replace"),
        "label": sector[71:82].rstrip(b" \0").decode("ascii", "replace"),
    }


def verify_gblog(raw, start_sector=GBLOG_START_SECTOR, sectors=GBLOG_SECTORS):
    """Return a record of the GBLOG filesystem, raising SystemExit if it is not usable."""
    info = read_boot_sector(raw, start_sector)
    problems = []
    if info["signature"] != b"\x55\xaa":
        problems.append("boot sector signature")
    if info["bytes_per_sector"] != SECTOR:
        problems.append("bytes per sector")
    if info["fs_type"] != "FAT32":
        problems.append(f"filesystem type {info['fs_type']!r}")
    if info["label"] != GBLOG_LABEL:
        problems.append(f"label {info['label']!r}")
    # mkfs.vfat trims the filesystem to its alignment, so it may end a sector or two short of the partition
    # but never past it; anything that leaves a whole cluster unused is rejected.
    if not sectors - CLUSTER_SECTORS < info["total_sectors"] <= sectors:
        problems.append(f"sector count {info['total_sectors']}")
    if problems:
        raise SystemExit("GBLOG filesystem rejected: " + ", ".join(problems))
    listing = subprocess.run(
        [_tool("mdir"), "-i", f"{raw}@@{start_sector * SECTOR}", "::"],
        capture_output=True, text=True)
    if listing.returncode != 0:
        raise SystemExit("GBLOG filesystem cannot be read back: " + listing.stderr.strip())
    return {"label": info["label"], "fs_type": info["fs_type"],
            "sectors": info["total_sectors"], "readback": "passed"}
