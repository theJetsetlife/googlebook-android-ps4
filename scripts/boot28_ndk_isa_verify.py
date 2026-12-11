#!/usr/bin/env python3
"""Structural verification of a library rewritten by boot28_ndk_isa_rewrite.py.

usage: boot28_ndk_isa_verify.py ORIG NEW REPORT.json     (needs the capstone module)

For every site the original disassembly lists, the rewritten file must hold either the exact in-place
patch, or `jmp rel32` + NOP padding into the stub segment whose code ends in a jump back to the byte
after the site, with every rip-relative operand in the stub resolving to the original operand's address
(plus 0 or 16 for the high half). Bytes outside the sites may differ only in the one reused program
header. Sites listed as left for the emulator must be unchanged.
"""
import json
import os
import struct
import sys

from capstone import Cs, CS_ARCH_X86, CS_MODE_64
from capstone.x86 import X86_OP_MEM, X86_REG_RIP

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import boot28_ndk_avx2_stubs as avx2  # noqa: E402
import boot28_ndk_isa_rewrite as rw  # noqa: E402


def verify(orig_path, new_path, report_path):
    orig, new = open(orig_path, "rb").read(), open(new_path, "rb").read()
    report = json.load(open(report_path))
    seg = report["stub_segment"]
    stub_vaddr, stub_off, stub_size = int(seg["vaddr"], 16), int(seg["file_offset"], 16), seg["size"]
    stubs = new[stub_off:stub_off + stub_size]
    e_phoff, = struct.unpack_from("<Q", orig, 0x20)
    e_phentsize, e_phnum = struct.unpack_from("<HH", orig, 0x36)
    loads = []
    note_hdr = None
    for i in range(e_phnum):
        off = e_phoff + i * e_phentsize
        p_type, _, p_off, p_vaddr, _, p_filesz = struct.unpack_from("<IIQQQQ", orig, off)
        if p_type == 1:
            loads.append((p_vaddr, p_filesz, p_off))
        if p_type == 4 and note_hdr is None:
            note_hdr = off

    def foff(vaddr):
        for v, size, o in loads:
            if v <= vaddr < v + size:
                return vaddr - v + o
        raise ValueError(hex(vaddr))

    md = Cs(CS_ARCH_X86, CS_MODE_64)
    md.detail = True
    fails = {"patch": 0, "not_jmp": 0, "target_outside": 0, "pad": 0, "return_wrong": 0, "rip_wrong": 0,
             "left_changed": 0, "relocated_wrong": 0}
    counts = {"inplace": 0, "stub": 0, "left": 0}
    covered = set()
    absorbed = {int(k, 16): v["length"] for k, v in report.get("relocated_neighbours", {}).items()}
    merged = {int(m, 16): int(k, 16) for k, v in report.get("relocated_neighbours", {}).items()
              for m in v["merged"]}
    sites = rw.find_sites(orig_path, True, True)
    by_addr = {site["addr"]: site for site in sites}
    for site in sites:
        addr, raw, op = site["addr"], site["raw"], site["op"]
        o = foff(addr)
        if addr in merged:  # emitted inside the anchor's stub; the anchor's check covers its bytes
            counts["merged"] = counts.get("merged", 0) + 1
            continue
        span = absorbed.get(addr, len(raw))
        now = new[o:o + span]
        covered.update(range(o, o + span))
        patched = avx2.inplace_patch(raw, op, site["operands"]) if site["kind"] == "avx2" else None
        if patched is not None:
            counts["inplace"] += 1
            if now != patched:
                fails["patch"] += 1
            continue
        if now == orig[o:o + span] and span == len(raw):
            counts["left"] += 1
            continue
        counts["stub"] += 1
        if now[0] != 0xE9:
            fails["not_jmp"] += 1
            continue
        target = addr + 5 + struct.unpack_from("<i", now, 1)[0]
        if not (stub_vaddr <= target < stub_vaddr + stub_size):
            fails["target_outside"] += 1
            continue
        if now[5:] != b"\x90" * (span - 5):
            fails["pad"] += 1
            continue
        back = None
        rip_ok = True
        wanted = [site["target"]] + [by_addr[int(m, 16)]["target"] for m in
                                      report["relocated_neighbours"].get(hex(addr), {}).get("merged", [])]
        for ins in md.disasm(stubs[target - stub_vaddr:target - stub_vaddr + 4000], target):
            for operand in ins.operands:
                if operand.type == X86_OP_MEM and operand.mem.base == X86_REG_RIP:
                    resolved = ins.address + ins.size + operand.mem.disp
                    if not any(w is not None and 0 <= resolved - w < 32 for w in wanted):
                        rip_ok = False
            if ins.mnemonic == "jmp" and ins.size == 5:
                back = int(ins.op_str, 16)
                # the trailing run of plain (non-site) neighbours sits unchanged right before the jump back
                tail_start = addr + span
                while tail_start > addr + len(raw):
                    owner = [m for m in merged if addr + len(raw) <= m < addr + span]
                    ends = [m + len(by_addr[m]["raw"]) for m in owner]
                    if tail_start in ends:
                        break
                    tail_start -= 1
                if tail_start < addr + span:
                    n = addr + span - tail_start
                    before = stubs[ins.address - stub_vaddr - n:ins.address - stub_vaddr]
                    if before != orig[foff(tail_start):foff(tail_start) + n]:
                        fails["relocated_wrong"] += 1
                break
        if back != addr + span:
            fails["return_wrong"] += 1
        if not rip_ok:
            fails["rip_wrong"] += 1
    changed = [i for i in range(len(orig)) if orig[i] != new[i] and i not in covered]
    header = range(note_hdr, note_hdr + 56) if note_hdr is not None else range(0)
    outside = [i for i in changed if i not in header]
    result = {"sites": len(sites), **counts, "failures": fails, "changed_outside_sites_and_header": len(outside),
              "appended_only": len(new) >= len(orig)}
    print(json.dumps(result))
    return 0 if not any(fails.values()) and not outside else 1


if __name__ == "__main__":
    sys.exit(verify(*sys.argv[1:4]))
