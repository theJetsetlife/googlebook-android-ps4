#!/usr/bin/env python3
"""Stage the PS4 x86 early-platform backport on a pristine, pinned ACK checkout.

This deliberately stops before the southbridge and GPU driver port. It generates
a reviewable patch, not a buildable kernel. It never modifies the ACK checkout.
"""
import argparse
import difflib
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tarfile

ROOT = Path(__file__).resolve().parent
LOCK = json.loads((ROOT / "sources.json").read_text())
NEW = (
    "arch/x86/include/asm/ps4.h",
    "arch/x86/platform/ps4/Makefile",
    "arch/x86/platform/ps4/ps4.c",
    "arch/x86/platform/ps4/calibrate.c",
)
COMMON = (
    "arch/x86/Kconfig",
    "arch/x86/platform/Makefile",
    "arch/x86/include/asm/setup.h",
    "arch/x86/include/uapi/asm/bootparam.h",
    "arch/x86/kernel/head64.c",
    "include/linux/pci_ids.h",
)
def replace_once(data, old, new, label):
    if data.count(old) != 1:
        raise ValueError(f"Missing or ambiguous ACK anchor: {label}")
    return data.replace(old, new, 1)

def make_edits(base, ref):
    out = {}
    for p in NEW:
        if p in base:
            raise ValueError(f"Refusing to replace existing platform source: {p}")
        out[p] = ref[p]
    # Preserve existing numeric subarchitecture values. The loader uses 5.
    p = "arch/x86/include/uapi/asm/bootparam.h"
    enum = re.search(r"enum x86_hardware_subarch\s*\{([^}]+)\}", base[p], re.S)
    if not enum:
        raise ValueError("ACK boot protocol enum missing")
    members = [line.strip().rstrip(",") for line in enum[1].splitlines() if line.strip()]
    if members != ["X86_SUBARCH_PC = 0", "X86_SUBARCH_LGUEST", "X86_SUBARCH_XEN",
                   "X86_SUBARCH_INTEL_MID", "X86_SUBARCH_CE4100", "X86_NR_SUBARCHS"]:
        raise ValueError("ACK subarchitecture ABI changed; do not renumber")
    out[p] = replace_once(base[p], "\tX86_NR_SUBARCHS,", "\tX86_SUBARCH_PS4,\n\tX86_NR_SUBARCHS,", p)
    p = "arch/x86/Kconfig"
    m = re.search(r"(?ms)^config X86_PS4\n.*?(?=^config )", ref[p])
    if not m or "config X86_PS4" in base[p]:
        raise ValueError("PS4 platform Kconfig unavailable or already present")
    out[p] = replace_once(base[p], "config X86_VSMP\n", m[0] + "config X86_VSMP\n", p)
    p = "arch/x86/platform/Makefile"
    if re.search(r"\bps4/", base[p]):
        raise ValueError("PS4 platform already wired")
    out[p] = base[p].rstrip("\n") + "\nobj-$(CONFIG_X86_PS4) += ps4/\n"
    p = "arch/x86/include/asm/setup.h"
    m = re.search(r"(?ms)^#ifdef CONFIG_X86_PS4\n.*?^#endif\n", ref[p])
    if not m or "x86_ps4_early_setup" in base[p]:
        raise ValueError("PS4 setup declaration unavailable or already present")
    # The supplied ACK has the KEXEC_HANDOVER include after the CE4100 declaration.
    anchor = "#include <linux/kexec_handover.h>"
    out[p] = replace_once(base[p], anchor, m[0] + "\n" + anchor, p)
    p = "arch/x86/kernel/head64.c"
    match = re.search(r"(?m)^([ \t]*)case X86_SUBARCH_INTEL_MID:\n\s*x86_intel_mid_early_setup\(\);\n\s*break;\n", base[p])
    if not match or "X86_SUBARCH_PS4" in base[p]:
        raise ValueError("ACK platform dispatch anchor changed")
    t = match[1]
    out[p] = replace_once(base[p], match[0], match[0] + t + "case X86_SUBARCH_PS4:\n" +
                          t + "\tx86_ps4_early_setup();\n" + t + "\tbreak;\n", p)
    p = "include/linux/pci_ids.h"
    ids = "".join(line for line in ref[p].splitlines(keepends=True)
                  if re.match(r"#define PCI_DEVICE_ID_SONY_(AEOLIA|BELIZE|BAIKAL)_", line))
    if len(ids.splitlines()) != 24 or "PCI_DEVICE_ID_SONY_AEOLIA_PCIE" in base[p]:
        raise ValueError("Unexpected Sony PCI ID inventory")
    vendor = "#define PCI_VENDOR_ID_SONY\t\t0x104d\n"
    out[p] = replace_once(base[p], vendor, vendor + ids, p)
    return out

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--strawberry", required=True, type=Path)
    inputs = p.add_mutually_exclusive_group(required=True)
    inputs.add_argument("--ack", type=Path)
    inputs.add_argument("--ack-archive", type=Path, help="Verified uploaded git archive")
    p.add_argument("--out", required=True, type=Path)
    a = p.parse_args()
    if a.out.exists():
        p.error("Choose a new patch file")
    with a.strawberry.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != LOCK["strawberry"]["archive_sha256"]:
            p.error("Strawberry archive SHA-256 mismatch")
    if a.ack:
        def git(*args):
            return subprocess.check_output(["git", "-C", str(a.ack), *args], text=True).strip()
        if git("rev-parse", "HEAD") != LOCK["ack"]["revision"] or git("status", "--porcelain"):
            p.error("Expected pristine, pinned ACK checkout")
    else:
        with a.ack_archive.open("rb") as f:
            if hashlib.file_digest(f, "sha256").hexdigest() != LOCK["ack"]["user_git_archive_sha256"]:
                p.error("ACK archive SHA-256 mismatch")
    ref = {}
    with tarfile.open(a.strawberry, "r:gz") as tar:
        for name in NEW + COMMON:
            member = tar.getmember("linux-v7.3.4/" + name)
            if not member.isfile():
                p.error("Not a regular source file: " + name)
            ref[name] = tar.extractfile(member).read().decode()
    if a.ack:
        base = {name: (a.ack / name).read_text() for name in COMMON}
        for name in NEW:
            if (a.ack / name).exists():
                p.error("Platform source already exists: " + name)
    else:
        with tarfile.open(a.ack_archive, "r:gz") as tar:
            names = set(tar.getnames())
            if tar.pax_headers.get("comment") != LOCK["ack"]["revision"]:
                p.error("ACK Git archive commit mismatch")
            if any("ack-6.18.21/" + name in names for name in NEW):
                p.error("ACK archive already has platform sources")
            base = {name: tar.extractfile("ack-6.18.21/" + name).read().decode() for name in COMMON}
    out = make_edits(base, ref)
    patch = []
    for name, data in sorted(out.items()):
        patch.append(f"diff --git a/{name} b/{name}\n")
        if name not in base:
            patch.append("new file mode 100644\n")
        patch.extend(difflib.unified_diff(
            base.get(name, "").splitlines(keepends=True),
            data.splitlines(keepends=True),
            "/dev/null" if name not in base else "a/" + name,
            "b/" + name))
    a.out.parent.mkdir(parents=True, exist_ok=True)
    with a.out.open("x") as f:
        f.writelines(patch)
    if a.ack:
        try:
            subprocess.run(["git", "-C", str(a.ack), "apply", "--check", str(a.out.resolve())], check=True)
        except subprocess.CalledProcessError:
            a.out.unlink()
            raise
        print("Early-platform patch validated for applicability:", a.out)
    else:
        print("Generated against verified archive; run git apply --check in extracted tree:", a.out)
    print("NOT buildable until PS4 southbridge dependencies and shared API call sites are ported.")

if __name__ == "__main__":
    main()
