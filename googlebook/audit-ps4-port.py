#!/usr/bin/env python3
"""Inventory PS4 platform sources against an Android kernel checkout; no patching."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import tarfile
import sys

LOCK = json.loads((Path(__file__).resolve().parent / "sources.json").read_text())
PS4_PATHS = LOCK["ps4_source_paths"]
CONFIG = LOCK["required_ps4_config"]
# These common files also require semantic review; existence alone is not a port.
CALL_SITES = (
    "arch/x86/Kconfig", "arch/x86/kernel/setup.c", "arch/x86/kernel/head64.c",
    "arch/x86/platform/Makefile", "drivers/Kconfig", "drivers/Makefile",
    "drivers/usb/host/Kconfig", "drivers/usb/host/Makefile",
    "drivers/gpu/drm/amd/amdgpu/amdgpu_drv.c",
    "drivers/gpu/drm/amd/amdgpu/amdgpu_device.c",
    "drivers/gpu/drm/amd/amdgpu/Makefile", "drivers/ata/ahci.c",
    "drivers/pci/quirks.c", "include/uapi/linux/bootparam.h",
)
PS4_MARKERS = re.compile(r"(?i)\b(?:\w*ps4\w*|\w*aeolia\w*|\w*belize\w*|\w*baikal\w*|\w*liverpool\w*|\w*gladius\w*)\b")

def digest(data):
    return hashlib.sha256(data).hexdigest()

def config_values(data):
    return dict(re.findall(r"^CONFIG_([A-Z0-9_]+)=(.*)$", data.decode(), re.M))

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--strawberry", type=Path, required=True, help="Pinned linux-v7.3.4.tar.gz")
    p.add_argument("--ack", type=Path, help="Prepared Android Common Kernel source directory")
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    with a.strawberry.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != LOCK["strawberry"]["archive_sha256"]:
            p.error("Strawberry archive SHA-256 mismatch")
    if a.out.exists():
        p.error("Choose a new report path")
    contents = {}
    prefix = "linux-v7.3.4/"
    with tarfile.open(a.strawberry, "r|gz") as archive:
        for m in archive:
            if not m.isfile() or not m.name.startswith(prefix):
                continue
            name = m.name[len(prefix):]
            if (name in {*PS4_PATHS, *CALL_SITES, "config"} or
                name.startswith(("drivers/ps4/", "arch/x86/platform/ps4/"))):
                contents[name] = archive.extractfile(m).read()
    required = set(PS4_PATHS) | {"config"}
    if not required.issubset(contents):
        p.error("Incomplete reference source")
    values = config_values(contents["config"])
    rows = []
    for name in sorted(contents.keys() - {"config"}):
        original = contents[name]
        target = a.ack / name if a.ack else None
        installed = target.read_bytes() if target and target.is_file() else None
        rows.append({
            "path": name, "reference_sha256": digest(original),
            "ack_sha256": digest(installed) if installed is not None else None,
            "reference_ps4_identifiers": sorted(set(PS4_MARKERS.findall(original.decode(errors="replace")))),
            "ack_ps4_identifiers": sorted(set(PS4_MARKERS.findall(installed.decode(errors="replace")))) if installed is not None else [],
            "status": ("not_compared" if not a.ack else
                       "missing" if installed is None else
                       "identical" if installed == original else "review_required")
        })
    report = {
        "reference_version": LOCK["strawberry"]["version"],
        "ack_target_revision": LOCK["ack"]["revision"],
        "ack_compared": bool(a.ack),
        "ps4_reference_config": {k: values.get(k, "n") for k in CONFIG},
        "source_inventory": rows,
        "missing_required_source_paths": [r["path"] for r in rows if r["path"] in PS4_PATHS and r["status"] == "missing"],
        "hardware_port_verified": False,
        "android_boot_verified": False,
        "note": "Presence and identifier comparisons are inventory only; port call sites and API changes must be reviewed."
    }
    a.out.parent.mkdir(parents=True, exist_ok=True)
    with a.out.open("x") as f:
        json.dump(report, f, indent=2)
        f.write("\n")
    print(f"Inventoried {len(rows)} source files; report: {a.out}")
    if not a.ack:
        print("ACK not supplied; reference inventory only.")

if __name__ == "__main__":
    main()
