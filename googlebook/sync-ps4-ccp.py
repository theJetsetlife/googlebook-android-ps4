#!/usr/bin/env python3
"""Import the reference PS4 storage acceleration driver, without changing its protocol."""
import argparse
import hashlib
from pathlib import Path

p = argparse.ArgumentParser(description=__doc__)
p.add_argument("ack", type=Path)
p.add_argument("reference", type=Path)
g = p.add_mutually_exclusive_group()
g.add_argument("--apply", action="store_true")
g.add_argument("--check", action="store_true")
a = p.parse_args()
A, R = a.ack.resolve(), a.reference.resolve()
if A == R:
    p.error("Separate source trees required")
for root, version in ((A, (6, 18, 21)), (R, (7, 3, 4))):
    lines = (root / "Makefile").read_text().splitlines()
    for key, number in zip(("VERSION", "PATCHLEVEL", "SUBLEVEL"), version):
        if f"{key} = {number}" not in lines:
            p.error(f"Unexpected version in {root}")
rel = "drivers/ps4/ps4-ccp.c"
source = (R / rel).read_bytes()
if hashlib.sha256(source).hexdigest() != "9de065f24b9c6bea9e73cb09ed181655517a388f2dcf2af08bb94087a0d31b0a":
    p.error("Reference CCP driver hash mismatch")
if (A / rel).exists() and (A / rel).read_bytes() != source:
    p.error("Existing CCP source differs; inspect instead of overwriting")
for header, symbols in {
    "arch/x86/include/asm/ps4.h": ("ps4_samu_lock", "ps4_samu_unlock", "ps4_samu_data", "ps4_samu_map", "ps4_samu_unmap", "ps4_samu_ccp"),
    "include/linux/device-mapper.h": ("dm_register_target", "dm_set_target_max_io_len", "dm_table_get_mode", "dm_per_bio_data"),
    "include/linux/bio.h": ("bio_alloc_clone", "BIO_POOL_SIZE"),
    "include/crypto/skcipher.h": ("crypto_alloc_sync_skcipher", "SYNC_SKCIPHER_REQUEST_ON_STACK"),
}.items():
    data = (A / header).read_text()
    if any(s not in data for s in symbols):
        p.error(f"Missing ACK API in {header}")
kpath = A / "arch/x86/Kconfig"
mpath = A / "drivers/ps4/Makefile"
k = kpath.read_text()
m = mpath.read_text()
block = """config PS4_CCP
\tbool "PS4 SAMU CCP hardware crypto engine"
\tdepends on X86_PS4 && DRM_AMDGPU=y && BLK_DEV_DM=y
\tdepends on CRYPTO_XTS=y && CRYPTO_AES=y && BLK_DEV_INITRD
\thelp
\t  Enable the PS4 SAMU AES-XTS bulk storage crypto driver (ps4-ccp).
\t  Experimental: validate on physical hardware before use.

"""
if block not in k:
    if "config PS4_CCP\n" in k or k.count("config PS4_ICCNODE\n") != 1:
        p.error("Unexpected PS4_CCP Kconfig state")
    k = k.replace("config PS4_ICCNODE\n", block + "config PS4_ICCNODE\n", 1)
rule = "obj-$(CONFIG_PS4_CCP) += ps4-ccp.o\n"
if rule not in m:
    if "ps4-ccp.o" in m:
        p.error("Unexpected CCP Makefile state")
    m = m.rstrip("\n") + "\n" + rule
pending = {path: data for path, data in ((A / rel, source), (kpath, k.encode()), (mpath, m.encode())) if not path.exists() or path.read_bytes() != data}
for path in pending:
    print(path.relative_to(A))
if a.check and pending:
    p.exit(1, "CCP synchronization incomplete\n")
if a.apply:
    for path, data in pending.items():
        path.write_bytes(data)
print("CCP source synchronization verified." if a.apply or not pending else "Preview only.")
