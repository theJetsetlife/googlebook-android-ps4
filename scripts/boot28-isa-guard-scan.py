#!/usr/bin/env python3
"""Find Jaguar-unsupported instructions that run without a CPU feature check.

boot28-isa-audit.py reports every instruction AMD Jaguar lacks. Most of those
are harmless: libraries such as BoringSSL and OpenCV carry SHA-NI or AVX2 code
and select it at run time after testing CPUID. The dangerous case is a binary
compiled with that feature as its baseline. Its code then traps (#UD) and, on
PS4, runs in the kernel Jaguar emulator or kills the process.

Two checks, in order of confidence:

baseline
    An unsupported instruction inside an exported (dynamic-symbol) function.
    Correct runtime dispatch keeps such code in separate internal routines and
    selects them by CPUID; compiler-generated AVX2 or BMI2 inside ordinary API
    functions (BN_ucmp, BN_div, ...) means the library was built for a newer
    CPU baseline. This is the high-confidence signal.

no-local-guard
    An internal routine containing unsupported instructions whose direct call
    sites have no feature test (CPUID, or TEST/BT/AND against a narrow bit mask
    followed by a conditional branch) in the preceding instructions. Libraries
    that compute the dispatch decision once and store it, or dispatch inside
    assembly, also land here, so this list needs review rather than action.

Other routines are "guarded" (a nearby feature test exists, though the bit
itself is not checked), "address-taken" (reached through function pointers, so
selection happens elsewhere) or "unreferenced".

Example: Ruby's libcrypto.so reports hundreds of baseline functions, including
BN_ucmp with AVX2 and BN_div with AVX2/BMI2, and calls its SHA-NI SHA-256
routine after only length checks. The project's btver2 BoringSSL reports no
baseline functions and tests CPUID.7.EBX bit 29 ("test $0x20000000") before
calling the same routine.
"""

from __future__ import annotations

import argparse
import bisect
import importlib.util
import json
from pathlib import Path
import sys

import capstone
import capstone.x86_const as x86c

AUDIT_PATH = Path(__file__).with_name("boot28-isa-audit.py")
WINDOW = 24


def load_audit():
    spec = importlib.util.spec_from_file_location("boot28_isa_audit", AUDIT_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


AUDIT = load_audit()


def disassemble(elf) -> list:
    md = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_64)
    md.detail = True
    md.skipdata = True
    insns = []
    for section in elf.executable_sections():
        code = elf.data[section["offset"]:section["offset"] + section["size"]]
        # SKIPDATA placeholders (id 0) carry no instruction details.
        insns.extend(insn for insn in md.disasm(code, section["addr"]) if insn.id != 0)
    insns.sort(key=lambda insn: insn.address)
    return insns


def is_branch(insn) -> bool:
    return capstone.CS_GRP_JUMP in insn.groups or capstone.CS_GRP_CALL in insn.groups


def direct_target(insn) -> int | None:
    if not is_branch(insn) or not insn.operands:
        return None
    operand = insn.operands[0]
    return operand.imm if operand.type == x86c.X86_OP_IMM else None


def rip_reference(insn) -> int | None:
    """Address referenced by a RIP-relative LEA (function pointer taken)."""
    if insn.mnemonic != "lea":
        return None
    for operand in insn.operands:
        if operand.type == x86c.X86_OP_MEM and operand.mem.base == x86c.X86_REG_RIP:
            return insn.address + insn.size + operand.mem.disp
    return None


def is_conditional_jump(insn) -> bool:
    return (capstone.CS_GRP_JUMP in insn.groups and insn.mnemonic.startswith("j")
            and insn.mnemonic != "jmp")


def is_feature_test(insn) -> bool:
    if insn.mnemonic == "cpuid":
        return True
    if insn.mnemonic not in ("test", "bt", "and"):
        return False
    for operand in insn.operands:
        if operand.type == x86c.X86_OP_IMM:
            value = operand.imm & 0xFFFFFFFFFFFFFFFF
            # A feature test isolates one or a few CPUID bits. Exclude masks
            # that are plain alignment or size checks such as 0x3f or ~0xf.
            low_run = value & (value + 1) == 0
            return bin(value).count("1") <= 4 and not low_run
    return False


def guard_status(insns: list, index: int) -> tuple[str, str | None]:
    saw_branch_after_test = False
    for back in range(1, WINDOW + 1):
        if index - back < 0:
            break
        insn = insns[index - back]
        if insn.mnemonic in ("ret", "int3", "ud2"):
            break
        if is_conditional_jump(insn):
            saw_branch_after_test = True
            continue
        if is_feature_test(insn) and (saw_branch_after_test or insn.mnemonic == "cpuid"):
            return "guarded", f"{insn.address:#x} {insn.mnemonic} {insn.op_str}"
    return "unguarded", None


def exported_functions(elf) -> list[tuple[int, int, str]]:
    """Global and weak FUNC symbols from .dynsym that have a size."""
    result = []
    for section in elf.sections:
        if section["type"] != AUDIT.SHT_DYNSYM or section["link"] >= len(elf.sections):
            continue
        strings_sec = elf.sections[section["link"]]
        strings = elf.data[strings_sec["offset"]:strings_sec["offset"] + strings_sec["size"]]
        entsize = section["entsize"] or 24
        for i in range(section["size"] // entsize):
            name, info, _other, shndx, value, size = AUDIT.struct.unpack_from(
                "<IBBHQQ", elf.data, section["offset"] + i * entsize)
            if (info & 0xF) == AUDIT.STT_FUNC and (info >> 4) in (1, 2) and shndx and value and size:
                result.append((value, value + size, AUDIT.cstr(strings, name)))
    return sorted(result)


def routine_entries(insns: list, elf) -> list[int]:
    entries = {start for start, _end, _name in elf.functions}
    for insn in insns:
        target = direct_target(insn)
        if target is not None and capstone.CS_GRP_CALL in insn.groups:
            entries.add(target)
        ref = rip_reference(insn)
        if ref is not None:
            entries.add(ref)
    return sorted(entries)


def scan(path: Path, profile: dict) -> dict:
    elf = AUDIT.Elf64(path.read_bytes())
    if elf.decode_error:
        return {"path": str(path), "error": elf.decode_error}
    insns = disassemble(elf)
    entries = routine_entries(insns, elf)
    unsupported = set(profile["unsupported"])

    exports = exported_functions(elf)
    export_starts = [start for start, _end, _name in exports]
    baseline: dict[str, dict] = {}
    routines: dict[int, dict] = {}
    for insn in insns:
        features = [f for f in AUDIT.feature_for(insn) if f in unsupported]
        if not features:
            continue
        pos = bisect.bisect_right(export_starts, insn.address) - 1
        if pos >= 0 and insn.address < exports[pos][1]:
            item = baseline.setdefault(exports[pos][2], {"symbol": exports[pos][2],
                                                          "entry": f"{exports[pos][0]:#x}",
                                                          "features": set(), "count": 0})
            item["features"].update(features)
            item["count"] += 1
            continue
        pos = bisect.bisect_right(entries, insn.address) - 1
        entry = entries[pos] if pos >= 0 else insn.address
        record = routines.setdefault(entry, {"entry": entry, "features": set(), "count": 0})
        record["features"].update(features)
        record["count"] += 1

    callers: dict[int, list[int]] = {entry: [] for entry in routines}
    address_taken: dict[int, int] = {entry: 0 for entry in routines}
    for index, insn in enumerate(insns):
        target = direct_target(insn)
        if target in callers:
            callers[target].append(index)
        ref = rip_reference(insn)
        if ref in address_taken:
            address_taken[ref] += 1

    results = []
    for entry, record in sorted(routines.items()):
        sites = []
        for index in callers[entry]:
            status, evidence = guard_status(insns, index)
            sites.append({"site": f"{insns[index].address:#x}", "status": status,
                          "evidence": evidence})
        if any(site["status"] == "unguarded" for site in sites):
            verdict = "no-local-guard"
        elif sites:
            verdict = "guarded"
        elif address_taken[entry]:
            verdict = "address-taken"
        else:
            verdict = "unreferenced"
        name, _ = elf.function_at(entry)
        results.append({"entry": f"{entry:#x}", "symbol": name,
                        "features": sorted(record["features"]),
                        "unsupported_instructions": record["count"],
                        "verdict": verdict, "call_sites": sites,
                        "address_taken_references": address_taken[entry]})
    baseline_list = [{**item, "features": sorted(item["features"])}
                     for _name, item in sorted(baseline.items())]
    summary: dict[str, int] = {"baseline": len(baseline_list)}
    for item in results:
        summary[item["verdict"]] = summary.get(item["verdict"], 0) + 1
    return {"path": str(path), "baseline_functions": baseline_list,
            "routines": results, "summary": summary}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("elf", type=Path, nargs="+")
    parser.add_argument("--cpu-profile", type=Path,
                        help="JSON profile; defaults to the audit's Aeolia Jaguar profile")
    parser.add_argument("--json", type=Path, help="write the full report here")
    parser.add_argument("--fail-on-baseline", action="store_true",
                        help="exit 1 if any exported function contains unsupported instructions")
    parser.add_argument("--show-unguarded", action="store_true",
                        help="also list internal routines without a local feature test")
    args = parser.parse_args()

    profile = (json.loads(args.cpu_profile.read_text()) if args.cpu_profile
               else AUDIT.default_profile())
    reports = [scan(path, profile) for path in args.elf]
    baseline_total = 0
    for report in reports:
        if "error" in report:
            print(f"{report['path']}: {report['error']}")
            continue
        print(f"{report['path']}: {report['summary']}")
        for item in report["baseline_functions"]:
            baseline_total += 1
            print(f"  BASELINE {item['entry']} {item['symbol']} "
                  f"{'/'.join(item['features'])} x{item['count']}")
        if args.show_unguarded:
            for routine in report["routines"]:
                if routine["verdict"] != "no-local-guard":
                    continue
                sites = ", ".join(s["site"] for s in routine["call_sites"]
                                  if s["status"] == "unguarded")
                print(f"  no-local-guard {routine['entry']} {routine['symbol'] or ''} "
                      f"{'/'.join(routine['features'])} x{routine['unsupported_instructions']} "
                      f"called from {sites}")
    if args.json:
        args.json.write_text(json.dumps(reports, indent=2) + "\n")
    return 1 if args.fail_on_baseline and baseline_total else 0


if __name__ == "__main__":
    sys.exit(main())
