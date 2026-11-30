#!/usr/bin/env python3
"""Check the candidate graphics bundle against the exact FydeOS AMD ROOT-A."""
import hashlib
import re
import subprocess
import sys
from pathlib import Path

bundle, root = map(Path, sys.argv[1:])
bundle, root = bundle.resolve(), root.resolve()

def fail(msg):
    raise SystemExit(msg)

def readelf(p, opt):
    return subprocess.check_output(["readelf", "-W", opt, str(p)], text=True)

def target_path(base, relative):
    # Follow target-root absolute symlinks inside the target root, never host /lib.
    pending = list(Path(relative).parts)
    resolved = []
    links = 0
    while pending:
        part = pending.pop(0)
        if part in ("", ".", "/"):
            continue
        if part == "..":
            if not resolved:
                fail("Symlink escapes target root")
            resolved.pop()
            continue
        p = base.joinpath(*resolved, part)
        if p.is_symlink():
            links += 1
            if links > 40:
                fail("Symlink loop: " + str(p))
            dest = p.readlink()
            if dest.is_absolute():
                resolved = []
            pending = list(dest.parts) + pending
        else:
            resolved.append(part)
    return base.joinpath(*resolved)

if (bundle / "MESA_VERSION").read_text().strip() != "26.3.1":
    fail("Incorrect candidate Mesa version")
release = root / "etc/lsb-release"
if not release.is_file():
    fail("FydeOS ROOT-A not provided")
metadata = release.read_text()
board = re.search(r"^CHROMEOS_RELEASE_BOARD=(.*)$", metadata, re.M)
if not board or "fydeos_apu" not in board.group(1).lower():
    fail("Expected FydeOS AMD Graphics ROOT-A (fydeos_apu); inspect the actual image metadata before adding another board")
print("Target board:", board.group(1))
lib = bundle / "usr/lib64"
required = {"usr/lib64/dri/radeonsi_dri.so", "usr/lib64/libEGL_mesa.so.0"}
files = {}
for p in (bundle / "usr").rglob("*"):
    if p.is_symlink():
        fail("Unexpected bundle symlink: " + str(p))
    if p.is_file():
        name = p.relative_to(bundle).as_posix()
        if name not in required and not re.fullmatch(r"usr/lib64/lib(?:gallium[^/]*|glapi)\.so(?:\.[0-9.]+)?", name):
            fail("Unexpected candidate file: " + name)
        files[name] = p
if not required.issubset(files):
    fail("Incomplete graphics bundle")
manifest = {}
for line in (bundle / "SHA256SUMS").read_text().splitlines():
    digest, name = line.split("  ", 1)
    if name in manifest:
        fail("Duplicate manifest entry")
    manifest[name] = digest
if set(manifest) != set(files):
    fail("Graphics manifest does not match bundle")
for name, p in files.items():
    if hashlib.file_digest(p.open("rb"), "sha256").hexdigest() != manifest[name]:
        fail("Checksum mismatch: " + name)
    hdr = readelf(p, "-h")
    if "ELF64" not in hdr or "Advanced Micro Devices X86-64" not in hdr:
        fail("Not an x86-64 ELF: " + name)

providers = {p.name: p for p in files.values()}
def provider(name):
    if name in providers:
        return providers[name]
    for d in ("usr/lib64", "lib64", "usr/lib", "lib"):
        p = target_path(root, f"{d}/{name}")
        if p.is_file():
            return p
    fail("Unresolved FydeOS runtime library: " + name)

for p in files.values():
    dynamic = readelf(p, "-d")
    needed = re.findall(r"\(NEEDED\).*?\[([^\]]+)\]", dynamic)
    for name in needed:
        if name.startswith(("libLLVM", "libstdc++", "libgcc_s")):
            fail("Unexpected dynamic compiler runtime: " + name)
        provider(name)
    if re.search(r"\((?:RPATH|RUNPATH)\)", dynamic):
        fail("Unexpected library search path: " + str(p))
    versions = readelf(p, "-V")
    needs = versions.split("Version needs section", 1)
    if len(needs) == 2:
        current = None
        for line in needs[1].splitlines():
            m = re.search(r"File: (\S+)", line)
            if m:
                current = m.group(1)
            m = re.search(r"Name: (\S+)", line)
            if current and m:
                defs = readelf(provider(current), "-V").split("Version definition section", 1)
                names = set(re.findall(r"Name: (\S+)", defs[1].split("Version needs section", 1)[0])) if len(defs) == 2 else set()
                if m.group(1) not in names:
                    fail(f"{p.name}: {current} lacks {m.group(1)}")
print("Mesa bundle checksums, architecture, direct dependencies and version requirements passed.")
print("Runtime EGL/DRI/minigbm integration and hardware validation still required.")
