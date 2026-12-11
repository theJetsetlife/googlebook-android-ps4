#!/usr/bin/env python3
"""Structural verification of a rewritten library: usage ndk_bmi2_verify.py ORIG NEW REPORT.json"""
import json, re, subprocess, sys
from capstone import Cs, CS_ARCH_X86, CS_MODE_64
orig_p, new_p, rep_p = sys.argv[1:4]
orig, new = open(orig_p, "rb").read(), open(new_p, "rb").read()
rep = json.load(open(rep_p))
sv = int(rep["stub_segment"]["vaddr"], 16); so = int(rep["stub_segment"]["file_offset"], 16); ss = rep["stub_segment"]["size"]
md = Cs(CS_ARCH_X86, CS_MODE_64)
out = subprocess.run(["objdump", "-d", "-w", orig_p], capture_output=True, text=True, check=True).stdout
sites = []
for l in out.splitlines():
    m = re.match(r"^\s*([0-9a-f]+):\t((?:[0-9a-f]{2} )+)\s*\t(shlx|shrx|sarx|rorx|bzhi|mulx)\s", l)
    if m:
        sites.append((int(m.group(1), 16), len(bytes.fromhex(m.group(2).replace(" ", "")))))
fail = {"not_jmp": 0, "target_outside": 0, "pad": 0, "return_wrong": 0}
stubs = new[so:so + ss]
for a, ln in sites:
    i = next(md.disasm(new[a:a + 16], a))
    if i.mnemonic != "jmp" or i.size != 5: fail["not_jmp"] += 1; continue
    tgt = int(i.op_str, 16)
    if not (sv <= tgt < sv + ss): fail["target_outside"] += 1; continue
    if new[a + 5:a + ln] != b"\x90" * (ln - 5): fail["pad"] += 1; continue
    end = None
    for ins in md.disasm(stubs[tgt - sv:tgt - sv + 400], tgt):
        if ins.mnemonic == "jmp" and ins.size == 5:
            end = int(ins.op_str, 16); break
    if end != a + ln: fail["return_wrong"] += 1
site_bytes = set()
for a, ln in sites: site_bytes.update(range(a, a + ln))
outside = [i for i in range(len(orig)) if orig[i] != new[i] and i not in site_bytes]
phdr_only = all(0x238 <= i < 0x238 + 56 for i in outside)
res = {"sites": len(sites), "failures": fail, "changed_bytes_outside_sites": len(outside),
       "outside_changes_confined_to_one_program_header": phdr_only, "appended_only": len(new) >= len(orig)}
print(json.dumps(res))
sys.exit(0 if not any(fail.values()) and phdr_only else 1)
