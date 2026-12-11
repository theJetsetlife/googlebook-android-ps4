#!/usr/bin/env python3
"""Rewrite BMI2 instructions of an x86-64 ELF shared object into jumps to legacy-instruction stubs.

The Jaguar CPU has no BMI2. Each shlx/shrx/sarx/rorx/bzhi/mulx at least five bytes long is overwritten
by `jmp rel32` (padded with NOPs) to a stub that performs the same operation with legacy
instructions and jumps back. The stubs live in a new PT_LOAD (R+X) that reuses the PT_NOTE program
header; nothing else in the file moves. Stubs skip the 128-byte red zone, never call out, and keep
every register and flag the original instruction kept.

usage: boot28_ndk_bmi2_rewrite.py IN.so OUT.so REPORT.json
"""
import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import boot28_ndk_bmi2_stubs as stubs  # noqa: E402

PAGE = 0x4000
OPS = "shlx|shrx|sarx|rorx|bzhi|mulx"
SITE = re.compile(r"^\s*([0-9a-f]+):\t((?:[0-9a-f]{2} )+)\s*\t(" + OPS + r")\s+(.*)$")
BMI_ANY = re.compile(r"\t(shlx|shrx|sarx|rorx|bzhi|mulx|pdep|pext)\s")  # BMI2 only; BMI1 is native on Jaguar


def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def tool(*names):
    for name in names:
        path = shutil.which(name)
        if path:
            return path
    raise SystemExit("BMI2 rewrite needs one of: " + ", ".join(names))


def disassemble(path):
    return subprocess.run([tool("objdump", "llvm-objdump"), "-d", "-w", str(path)],
                          capture_output=True, text=True, check=True).stdout


def disassemble_lines(path):
    """Yield the disassembly line by line, so a 150 MB library never sits in memory as one string."""
    process = subprocess.Popen([tool("objdump", "llvm-objdump"), "-d", "-w", str(path)],
                               stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    try:
        for line in process.stdout:
            yield line.rstrip("\n")
    finally:
        process.stdout.close()
        if process.wait() != 0:
            raise subprocess.CalledProcessError(process.returncode, "objdump " + str(path))


def find_sites(path):
    sites = []
    for line in disassemble(path).splitlines():
        match = SITE.match(line)
        if match:
            addr, raw, op, args = match.groups()
            sites.append((int(addr, 16), bytes.fromhex(raw.replace(" ", "")), op,
                          stubs.split_operands(args)))
    return sites


def count_bmi2(path):
    return sum(1 for line in disassemble(path).splitlines() if BMI_ANY.search(line))


def rewrite(source, destination, report_path):
    with open(source, "rb") as stream:
        data = bytearray(stream.read())
    if data[:4] != b"\x7fELF" or data[4] != 2 or struct.unpack_from("<H", data, 18)[0] != 62:
        raise SystemExit("BMI2 rewrite input is not an x86-64 ELF64 object: %s" % source)
    e_phoff, = struct.unpack_from("<Q", data, 0x20)
    e_phentsize, e_phnum = struct.unpack_from("<HH", data, 0x36)
    phdrs = []
    for i in range(e_phnum):
        off = e_phoff + i * e_phentsize
        phdrs.append((off,) + struct.unpack_from("<IIQQQQQQ", data, off))
    loads = [p for p in phdrs if p[1] == 1]
    notes = [p for p in phdrs if p[1] == 4]
    sites = find_sites(source)
    if not sites:
        raise SystemExit("BMI2 rewrite found no BMI2 sites in " + str(source))
    if not notes:
        raise SystemExit("BMI2 rewrite needs a PT_NOTE program header to reuse")
    top = max(p[4] + p[7] for p in loads)
    new_vaddr = (top + PAGE - 1) // PAGE * PAGE

    kept, skipped = [], []
    asm = [".text", ".balign 1"]
    for addr, raw, op, ops in sites:
        try:
            lines = stubs.gen_any(op, ops)
        except stubs.Unsupported as error:
            skipped.append({"addr": hex(addr), "insn": op + " " + ",".join(ops), "why": str(error)})
            continue
        if len(raw) < 5:
            skipped.append({"addr": hex(addr), "insn": op, "why": "shorter than 5 bytes"})
            continue
        index = len(kept)
        kept.append((addr, len(raw), op, ops))
        asm.append("s%d:\n  %s\n  .byte 0xe9\n  .long 0" % (index, "\n  ".join(lines)))
    asm.append("send:")

    work = tempfile.mkdtemp(prefix="ndkrw.")
    try:
        sfile, ofile, bfile = (os.path.join(work, n) for n in ("stubs.S", "stubs.o", "stubs.bin"))
        with open(sfile, "w") as stream:
            stream.write("\n".join(asm) + "\n")
        llvm_mc = tool("llvm-mc")
        subprocess.run([llvm_mc, "-triple=x86_64-linux-gnu", "-filetype=obj", "-o", ofile, sfile],
                       check=True)
        subprocess.run([tool("objcopy", "llvm-objcopy"), "-O", "binary", "--only-section=.text",
                        ofile, bfile], check=True)
        with open(bfile, "rb") as stream:
            blob = bytearray(stream.read())
        symbols = {}
        for line in subprocess.run([tool("nm", "llvm-nm"), ofile], capture_output=True, text=True,
                                   check=True).stdout.splitlines():
            address, _, name = line.split()
            symbols[name] = int(address, 16)
        mc_version = subprocess.run([llvm_mc, "--version"], capture_output=True, text=True).stdout
    finally:
        shutil.rmtree(work, ignore_errors=True)
    offsets = [symbols["s%d" % k] for k in range(len(kept))] + [symbols["send"]]
    if symbols["send"] != len(blob):
        raise SystemExit("BMI2 rewrite stub blob size mismatch")

    def file_offset(vaddr):
        for p in loads:
            if p[4] <= vaddr < p[4] + p[6]:
                return vaddr - p[4] + p[3]
        raise SystemExit("BMI2 site outside every PT_LOAD: " + hex(vaddr))

    for k, (addr, length, op, ops) in enumerate(kept):
        end = offsets[k + 1]
        struct.pack_into("<i", blob, end - 4, (addr + length) - (new_vaddr + end))
    for k, (addr, length, op, ops) in enumerate(kept):
        o = file_offset(addr)
        rel = (new_vaddr + offsets[k]) - (addr + 5)
        data[o:o + length] = b"\xe9" + struct.pack("<i", rel) + b"\x90" * (length - 5)

    new_offset = (len(data) + PAGE - 1) // PAGE * PAGE
    data += b"\x00" * (new_offset - len(data))
    data += blob
    struct.pack_into("<IIQQQQQQ", data, notes[0][0], 1, 5, new_offset, new_vaddr, new_vaddr,
                     len(blob), len(blob), PAGE)
    with open(destination, "wb") as stream:
        stream.write(data)
    os.chmod(destination, 0o755)

    remaining = count_bmi2(destination) if not skipped else None
    if not skipped and remaining:
        raise SystemExit("BMI2 rewrite left %d BMI instructions behind" % remaining)
    here = os.path.dirname(os.path.abspath(__file__))
    report = {
        "input_sha256": sha256(source), "output_sha256": sha256(destination),
        "tool_sha256": {n: sha256(os.path.join(here, n)) for n in (
            "boot28_ndk_bmi2_rewrite.py", "boot28_ndk_bmi2_stubs.py")},
        "llvm_mc": mc_version.strip().splitlines()[1].strip() if mc_version.strip() else "",
        "stub_segment": {"vaddr": hex(new_vaddr), "file_offset": hex(new_offset), "size": len(blob)},
        "sites_found": len(sites), "sites_rewritten": len(kept), "sites_skipped": skipped,
        "bmi2_instructions_remaining": remaining,
        "replaced_program_header": "PT_NOTE",
    }
    if report_path:
        with open(report_path, "w") as stream:
            json.dump(report, stream, indent=1, sort_keys=True)
    return report


def main():
    source, destination, report = sys.argv[1:4]
    result = rewrite(source, destination, report)
    print("found=%d rewritten=%d skipped=%d stub_bytes=%d" % (
        result["sites_found"], result["sites_rewritten"], len(result["sites_skipped"]),
        result["stub_segment"]["size"]))


if __name__ == "__main__":
    main()
