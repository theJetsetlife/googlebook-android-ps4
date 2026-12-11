#!/usr/bin/env python3
"""Rewrite the BMI2 and AVX2 instructions of an x86-64 ELF shared object for the Jaguar CPU.

Jaguar has no BMI2 and no AVX2. Three kinds of rewrite, all static and byte-exact in length:

  inplace   the instruction has a bit-identical AVX encoding (vextracti128, vpand, vpblendd, ...): the
            opcode byte and pp bits are patched where the instruction sits, at any length;
  stub      the site is at least five bytes: it becomes `jmp rel32` (NOP padded) to a stub that does the
            same work with legacy / AVX instructions and jumps back; the stubs live in one new PT_LOAD
            (R+X) that reuses the PT_NOTE program header, so nothing else in the file moves;
  left      anything else (instructions shorter than five bytes without an AVX twin, forms without a
            stub) keeps its original bytes and stays with the kernel's #UD emulator.

Stubs skip the 128-byte red zone, never call out and keep every register and flag the original kept.

usage: boot28_ndk_isa_rewrite.py IN.so OUT.so REPORT.json [--no-avx2] [--no-bmi2]
"""
import collections
import hashlib
import json
import os
import re
import struct
import subprocess
import sys
import tempfile
import shutil

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import boot28_ndk_avx2_stubs as avx2  # noqa: E402
import boot28_ndk_bmi2_stubs as bmi2  # noqa: E402
from boot28_ndk_bmi2_rewrite import PAGE, sha256, tool, disassemble_lines  # noqa: E402

BMI2_OPS = frozenset("shlx shrx sarx rorx bzhi mulx".split())
BMI2_ANY = frozenset("shlx shrx sarx rorx bzhi mulx pdep pext".split())
# AVX2-only mnemonics this tool knows how to treat; anything else with a ymm operand is reported
SCALAR_FORMS = set(avx2.VARSHIFT) | set(avx2.MASKMOV) | set(avx2.PERM_ELEMENT)
AVX2_HANDLED = (avx2.LANEWISE | set(avx2.WIDEN) | avx2.BROADCAST | set(avx2.INPLACE) | SCALAR_FORMS
                | {"vpermq", "vpermpd", "vpblendvb", "vpmovmskb"})
AVX2_ONLY_UNHANDLED = frozenset("""vpgatherdd vpgatherdq vpgatherqd vpgatherqq vgatherdps vgatherdpd vgatherqps vgatherqpd vpbroadcastb vpbroadcastw
vpbroadcastd vpbroadcastq vbroadcasti128 vinserti128 vextracti128 vperm2i128 vpblendd""".split()) - AVX2_HANDLED
LINE = re.compile(r"^\s*([0-9a-f]+):\t((?:[0-9a-f]{2} )+)\s*\t([a-z0-9]+)\s*(.*)$")
RIP_TARGET = re.compile(r"#\s*([0-9a-f]+)\b")
RIP_OP = re.compile(r"\(%rip\)")


def is_avx2_site(op, operands_text):
    if op in AVX2_ONLY_UNHANDLED:
        return True
    if op not in AVX2_HANDLED:
        return False
    if op in avx2.BROADCAST or op in avx2.INPLACE and op in ("vpblendd", "vbroadcasti128"):
        return True
    if op in avx2.VARSHIFT or op in avx2.MASKMOV:  # the 128-bit forms are AVX2 as well
        return True
    return "%ymm" in operands_text


def find_sites(path, want_bmi2, want_avx2):
    sites = []
    for line in disassemble_lines(path):
        match = LINE.match(line)
        if not match:
            continue
        addr, raw, op, rest = match.groups()
        kind = None
        if want_bmi2 and op in BMI2_OPS:
            kind = "bmi2"
        elif want_avx2 and op.startswith("v") and is_avx2_site(op, rest):
            kind = "avx2"
        if kind is None:
            continue
        target = None
        comment = RIP_TARGET.search(rest)
        if comment and RIP_OP.search(rest):
            target = int(comment.group(1), 16)
        operands = bmi2.split_operands(rest.split("#")[0].strip())
        sites.append({"addr": int(addr, 16), "raw": bytes.fromhex(raw.replace(" ", "")), "op": op,
                      "operands": operands, "kind": kind, "target": target})
    return sites


def count_remaining(path):  # counts every site, EVEX ones included
    counts = collections.Counter()
    for line in disassemble_lines(path):
        match = LINE.match(line)
        if not match:
            continue
        op, rest = match.group(3), match.group(4)
        if op in BMI2_ANY:
            counts["bmi2"] += 1
        elif op.startswith("v") and is_avx2_site(op, rest):
            counts["avx2"] += 1
    return dict(counts)


def make_stub(site):
    op, operands = site["op"], site["operands"]
    if site["kind"] == "bmi2":
        return bmi2.gen_any(op, operands, site["target"])
    return avx2.gen_any(op, operands, site["target"])


def rewrite(source, destination, report_path, want_bmi2=True, want_avx2=True):
    with open(source, "rb") as stream:
        data = bytearray(stream.read())
    if data[:4] != b"\x7fELF" or data[4] != 2 or struct.unpack_from("<H", data, 18)[0] != 62:
        raise SystemExit("ISA rewrite input is not an x86-64 ELF64 object: %s" % source)
    e_phoff, = struct.unpack_from("<Q", data, 0x20)
    e_phentsize, e_phnum = struct.unpack_from("<HH", data, 0x36)
    phdrs = []
    for i in range(e_phnum):
        off = e_phoff + i * e_phentsize
        phdrs.append((off,) + struct.unpack_from("<IIQQQQQQ", data, off))
    loads = [p for p in phdrs if p[1] == 1]
    notes = [p for p in phdrs if p[1] == 4]
    sites = find_sites(source, want_bmi2, want_avx2)
    if not sites:
        raise SystemExit("ISA rewrite found no BMI2/AVX2 sites in " + str(source))
    top = max(p[4] + p[7] for p in loads)
    new_vaddr = (top + PAGE - 1) // PAGE * PAGE

    def file_offset(vaddr):
        for p in loads:
            if p[4] <= vaddr < p[4] + p[6]:
                return vaddr - p[4] + p[3]
        raise SystemExit("ISA rewrite site outside every PT_LOAD: " + hex(vaddr))

    inplace, kept = [], []
    left = collections.Counter()
    left_examples = {}
    asm = [".set NEWBASE, 0x%x" % new_vaddr, ".text", ".balign 1", ".Lblob:"]
    for site in sites:
        addr, raw, op, operands = site["addr"], site["raw"], site["op"], site["operands"]
        label = "%s:%s" % (site["kind"], op)
        if site["kind"] == "avx2":
            patched = avx2.inplace_patch(raw, op, operands)
            if patched is not None:
                inplace.append((addr, patched, op))
                continue
        if site["kind"] == "avx2" and raw[0] not in (0xC4, 0xC5):
            reason = "%s (EVEX or prefixed encoding)" % label
            left[reason] += 1
            left_examples.setdefault(reason, hex(addr))
            continue
        try:
            lines = make_stub(site)
        except (bmi2.Unsupported, avx2.Unsupported) as error:
            left[label + " (" + str(error) + ")"] += 1
            left_examples.setdefault(label + " (" + str(error) + ")", hex(addr))
            continue
        if len(raw) < 5:
            left[label + " (shorter than 5 bytes)"] += 1
            left_examples.setdefault(label + " (shorter than 5 bytes)", hex(addr))
            continue
        index = len(kept)
        kept.append((addr, len(raw), op))
        body = "\n  ".join(lines)
        body = re.sub(r"\{RIP:(\d+):\w+\}", lambda m: "%d-NEWBASE+.Lblob(%%rip)" % int(m.group(1)), body)
        asm.append("s%d:\n  %s\n  .byte 0xe9\n  .long 0" % (index, body))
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
            parts = line.split()
            if len(parts) == 3:
                symbols[parts[2]] = int(parts[0], 16)
        mc_version = subprocess.run([llvm_mc, "--version"], capture_output=True, text=True).stdout
    finally:
        shutil.rmtree(work, ignore_errors=True)
    offsets = [symbols["s%d" % k] for k in range(len(kept))] + [symbols["send"]]
    if symbols["send"] != len(blob):
        raise SystemExit("ISA rewrite stub blob size mismatch")

    for k, (addr, length, op) in enumerate(kept):
        end = offsets[k + 1]
        struct.pack_into("<i", blob, end - 4, (addr + length) - (new_vaddr + end))
    for k, (addr, length, op) in enumerate(kept):
        o = file_offset(addr)
        rel = (new_vaddr + offsets[k]) - (addr + 5)
        data[o:o + length] = b"\xe9" + struct.pack("<i", rel) + b"\x90" * (length - 5)
    for addr, patched, op in inplace:
        o = file_offset(addr)
        data[o:o + len(patched)] = patched

    if blob:
        if not notes:
            raise SystemExit("ISA rewrite needs a PT_NOTE program header to reuse")
        new_offset = (len(data) + PAGE - 1) // PAGE * PAGE
        data += b"\x00" * (new_offset - len(data))
        data += blob
        struct.pack_into("<IIQQQQQQ", data, notes[0][0], 1, 5, new_offset, new_vaddr, new_vaddr,
                         len(blob), len(blob), PAGE)
    else:
        new_offset = 0
    with open(destination, "wb") as stream:
        stream.write(data)
    os.chmod(destination, 0o755)

    remaining = count_remaining(destination)
    here = os.path.dirname(os.path.abspath(__file__))
    by_op = collections.Counter(op for _, _, op in kept)
    by_inplace = collections.Counter(op for _, _, op in inplace)
    report = {
        "input_sha256": sha256(source), "output_sha256": sha256(destination),
        "tool_sha256": {n: sha256(os.path.join(here, n)) for n in (
            "boot28_ndk_isa_rewrite.py", "boot28_ndk_avx2_stubs.py", "boot28_ndk_bmi2_stubs.py")},
        "llvm_mc": mc_version.strip().splitlines()[1].strip() if mc_version.strip() else "",
        "stub_segment": {"vaddr": hex(new_vaddr), "file_offset": hex(new_offset), "size": len(blob)},
        "sites_found": len(sites), "rewritten_by_stub": len(kept), "rewritten_in_place": len(inplace),
        "left_for_emulator": sum(left.values()),
        "left_for_emulator_by_reason": dict(left.most_common()),
        "left_examples": left_examples,
        "stub_sites_by_mnemonic": dict(by_op.most_common()),
        "inplace_sites_by_mnemonic": dict(by_inplace.most_common()),
        "remaining_after_rewrite": remaining,
        "replaced_program_header": "PT_NOTE" if blob else None,
    }
    if report_path:
        with open(report_path, "w") as stream:
            json.dump(report, stream, indent=1, sort_keys=True)
    return report


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    flags = {a for a in sys.argv[1:] if a.startswith("--")}
    source, destination, report = args[:3]
    result = rewrite(source, destination, report, "--no-bmi2" not in flags, "--no-avx2" not in flags)
    print("found=%d stub=%d inplace=%d left=%d stub_bytes=%d remaining=%s" % (
        result["sites_found"], result["rewritten_by_stub"], result["rewritten_in_place"],
        result["left_for_emulator"], result["stub_segment"]["size"], result["remaining_after_rewrite"]))


if __name__ == "__main__":
    main()
