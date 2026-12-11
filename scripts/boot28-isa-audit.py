#!/usr/bin/env python3
"""Audit x86-64 Android trees, archives, EROFS images, and boot ramdisks for Jaguar ISA risk.

Capstone performs instruction-aware decoding; LLVM objdump independently
disassembles candidate findings. Results are SHA-256 cached and can be
compared against an earlier candidate report.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import lzma
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile

try:
    import capstone
    import capstone.x86_const as x86c
except ImportError as exc:  # pragma: no cover - exercised by command-line use
    raise SystemExit(
        "Capstone is required; install scripts/requirements-isa-audit.txt"
    ) from exc


SCHEMA = 11
CLOSURE_SCHEMA = 3
ELF_MAGIC = b"\x7fELF"
SHT_PROGBITS = 1
SHT_SYMTAB = 2
SHT_STRTAB = 3
SHT_RELA = 4
SHT_DYNAMIC = 6
SHT_DYNSYM = 11
SHF_EXECINSTR = 0x4
PT_LOAD = 1
PF_X = 1
STT_FUNC = 2
DT_NEEDED = 1
DT_SONAME = 14
DT_RPATH = 15
DT_RUNPATH = 29
ZIP_EXTS = {".apk", ".apex", ".capex", ".zip", ".jar"}


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def cstr(table: bytes, offset: int) -> str:
    if offset < 0 or offset >= len(table):
        return ""
    end = table.find(b"\0", offset)
    if end < 0:
        end = len(table)
    return table[offset:end].decode("utf-8", "replace")


class Elf64:
    """Small ELF64 little-endian reader for executable sections and dynamic ABI."""

    def __init__(self, data: bytes):
        self.data = data
        self.sections: list[dict] = []
        self.functions: list[tuple[int, int, str]] = []
        self.needed: list[str] = []
        self.soname: str | None = None
        self.rpath: list[str] = []
        self.runpath: list[str] = []
        self.interpreter: str | None = None
        self.machine: int | None = None
        self.elf_type: int | None = None
        self.elf_class: int | None = None
        self.decode_error: str | None = None
        self._parse()

    def _parse(self) -> None:
        d = self.data
        if len(d) < 64 or d[:4] != ELF_MAGIC:
            self.decode_error = "not_elf64"
            return
        if d[4] != 2 or d[5] != 1:
            self.decode_error = "not_elf64_little_endian"
            self.elf_class = d[4]
            return
        try:
            h = struct.unpack_from("<16sHHIQQQIHHHHHH", d, 0)
            self.elf_type, self.machine = h[1], h[2]
            self.elf_class = 64
            phoff, shoff = h[5], h[6]
            phentsize, phnum = h[9], h[10]
            shentsize, shnum, shstrndx = h[11], h[12], h[13]
            raw_sections = []
            for i in range(shnum):
                off = shoff + i * shentsize
                values = struct.unpack_from("<IIQQQQIIQQ", d, off)
                raw_sections.append(values)
            shstr = b""
            if shnum and shstrndx < len(raw_sections):
                s = raw_sections[shstrndx]
                shstr = d[s[4]:s[4] + s[5]]
            for s in raw_sections:
                self.sections.append({
                    "name": cstr(shstr, s[0]), "type": s[1], "flags": s[2],
                    "addr": s[3], "offset": s[4], "size": s[5],
                    "link": s[6], "info": s[7], "entsize": s[9],
                })
            self._parse_symbols()
            self._parse_dynamic()
            self._parse_interpreter(phoff, phentsize, phnum)
        except (IndexError, struct.error, OverflowError) as exc:
            self.decode_error = f"malformed_elf:{exc}"

    def _parse_symbols(self) -> None:
        d = self.data
        for sec in self.sections:
            if sec["type"] not in (SHT_SYMTAB, SHT_DYNSYM):
                continue
            if sec["link"] >= len(self.sections):
                continue
            strings_sec = self.sections[sec["link"]]
            strings = d[strings_sec["offset"]:strings_sec["offset"] + strings_sec["size"]]
            ent = sec["entsize"] or 24
            if ent < 24:
                continue
            count = sec["size"] // ent
            for i in range(count):
                off = sec["offset"] + i * ent
                try:
                    name, info, _other, shndx, value, size = struct.unpack_from("<IBBHQQ", d, off)
                except struct.error:
                    break
                if (info & 0xF) == STT_FUNC and value and name:
                    symbol = cstr(strings, name)
                    if symbol:
                        self.functions.append((value, value + size if size else value, symbol))
        raw_functions = sorted(self.functions, key=lambda x: (x[0], -(x[1] - x[0])))
        sized_functions = []
        executable_sections = self.executable_sections()
        next_starts: list[int | None] = [None] * len(raw_functions)
        next_start = None
        index = len(raw_functions) - 1
        while index >= 0:
            start = raw_functions[index][0]
            group_start = index
            while group_start >= 0 and raw_functions[group_start][0] == start:
                group_start -= 1
            for item in range(group_start + 1, index + 1):
                next_starts[item] = next_start
            next_start = start
            index = group_start
        for index, (start, end, name) in enumerate(raw_functions):
            if end == start:
                symbol_end = next_starts[index]
                if symbol_end is not None:
                    end = symbol_end
                else:
                    section_end = next((s["addr"] + s["size"] for s in executable_sections
                                        if s["addr"] <= start < s["addr"] + s["size"]), start)
                    end = section_end
            if end > start:
                sized_functions.append((start, end, name))
        self.functions = sized_functions

    def _parse_dynamic(self) -> None:
        d = self.data
        for sec in self.sections:
            if sec["type"] != SHT_DYNAMIC or sec["link"] >= len(self.sections):
                continue
            strsec = self.sections[sec["link"]]
            strings = d[strsec["offset"]:strsec["offset"] + strsec["size"]]
            ent = sec["entsize"] or 16
            for off in range(sec["offset"], sec["offset"] + sec["size"], ent):
                try:
                    tag, value = struct.unpack_from("<qQ", d, off)
                except struct.error:
                    break
                if tag == 0:
                    break
                value_text = cstr(strings, value)
                if tag == DT_NEEDED:
                    self.needed.append(value_text)
                elif tag == DT_SONAME:
                    self.soname = value_text
                elif tag == DT_RPATH:
                    self.rpath.extend(value_text.split(":"))
                elif tag == DT_RUNPATH:
                    self.runpath.extend(value_text.split(":"))

    def _parse_interpreter(self, phoff: int, phentsize: int, phnum: int) -> None:
        for i in range(phnum):
            off = phoff + i * phentsize
            try:
                p_type, p_flags, p_offset, _vaddr, _paddr, p_filesz, _memsz, _align = struct.unpack_from(
                    "<IIQQQQQQ", self.data, off
                )
            except struct.error:
                break
            if p_type == 3:  # PT_INTERP
                self.interpreter = self.data[p_offset:p_offset + p_filesz].split(b"\0", 1)[0].decode("utf-8", "replace")

    def executable_sections(self) -> list[dict]:
        sections = [s for s in self.sections if s["type"] == SHT_PROGBITS and s["flags"] & SHF_EXECINSTR and s["size"]]
        if sections:
            return sections
        # A few stripped vendor ELFs retain executable PT_LOAD data but no useful section table.
        result = []
        h = struct.unpack_from("<16sHHIQQQIHHHHHH", self.data, 0)
        phoff, phentsize, phnum = h[5], h[9], h[10]
        for i in range(phnum):
            off = phoff + i * phentsize
            try:
                p_type, p_flags, p_offset, p_vaddr, _paddr, p_filesz, _memsz, _align = struct.unpack_from("<IIQQQQQQ", self.data, off)
            except struct.error:
                continue
            if p_type == PT_LOAD and p_flags & PF_X and p_filesz:
                result.append({"name": f"PT_LOAD[{i}]", "addr": p_vaddr, "offset": p_offset, "size": p_filesz})
        return result

    def executable_signature(self) -> tuple[tuple[int, int, str], ...]:
        """Fingerprint executable section bytes independently of ELF symbols."""
        signature = []
        for section in self.executable_sections():
            start, end = section["offset"], section["offset"] + section["size"]
            signature.append((section["addr"], section["size"], hashlib.sha256(self.data[start:end]).hexdigest()))
        return tuple(sorted(signature))

    def function_at(self, addr: int) -> tuple[str | None, int | None]:
        best = None
        for start, end, name in self.functions:
            if start <= addr < end:
                if best is None or (end - start) < (best[1] - best[0]):
                    best = (start, end, name)
        if best:
            return best[2], addr - best[0]
        return None, None

    def file_offset(self, addr: int, section: dict | None = None) -> int | None:
        for s in ([section] if section else self.sections):
            if s and s.get("addr", 0) <= addr < s.get("addr", 0) + s.get("size", 0):
                return s["offset"] + addr - s["addr"]
        return None


def capstone_group_ids() -> dict[str, int]:
    names = (
        "ADX", "AES", "AVX", "AVX2", "AVX512", "BMI", "BMI2", "FMA", "FMA4",
        "PCLMUL", "SHA", "TBM", "XOP",
    )
    return {n: getattr(x86c, f"X86_GRP_{n}") for n in names if hasattr(x86c, f"X86_GRP_{n}")}


GROUPS = capstone_group_ids()
GROUP_FEATURES = {
    "AES": "AES", "ADX": "ADX", "AVX": "AVX", "AVX2": "AVX2", "AVX512": "AVX512",
    "BMI": "BMI1", "BMI2": "BMI2",
    "FMA": "FMA3", "FMA4": "FMA4", "SHA": "SHA_NI", "TBM": "TBM", "XOP": "XOP",
    "PCLMUL": "PCLMUL",
}
SPECIAL_MNEMONICS = {
    "GFNI": {"vgf2p8affineqb", "vgf2p8affineinvqb", "vgf2p8mulb"},
    "VAES": {"vaesenc", "vaesenclast", "vaesdec", "vaesdeclast", "vaesimc", "vaeskeygenassist"},
    "VPCLMULQDQ": {"vpclmulqdq"},
    "AVX_VNNI": {"vpdpbusd", "vpdpbusds", "vpdpwssd", "vpdpwssds"},
    "FSGSBASE": {"rdfsbase", "rdgsbase", "wrfsbase", "wrgsbase"},
    "RDSEED": {"rdseed"},
    "INVPCID": {"invpcid"},
}
SPECIAL_FEATURES = {
    "GFNI": "GFNI", "VAES": "VAES", "VPCLMULQDQ": "VPCLMULQDQ",
    "AVX_VNNI": "AVX_VNNI", "FSGSBASE": "FSGSBASE", "RDSEED": "RDSEED",
    "INVPCID": "INVPCID",
}


def default_profile() -> dict:
    # Based on the published Aeolia PS4 CPUID sample, cross-checked against
    # AMD's Jaguar feature matrix and LLVM's btver2 feature table. This is one
    # console's observed feature set, not a guarantee for every PS4 SKU.
    supported = [
        "X86_64", "SSE", "SSE2", "SSE3", "SSSE3", "SSE4_1", "SSE4_2", "AVX",
        "SSE4A", "F16C", "BMI1", "MOVBE", "POPCNT", "CRC32", "ABM",
        "XSAVE", "OSXSAVE", "XSAVEOPT", "CMPXCHG16B", "AES", "PCLMUL",
    ]
    unsupported = [
        "AVX2", "AVX512", "BMI2", "FMA3", "FMA4", "XOP", "TBM", "ADX",
        "SHA_NI", "GFNI", "VAES", "VPCLMULQDQ", "AVX_VNNI", "FSGSBASE",
        "RDSEED", "RDRAND", "INVPCID",
    ]
    unknown = ["FXSR_OPT", "OSVW", "TOPOEXT", "MISALIGNSSE"]
    return {
        "name": "amd-jaguar-aeolia-ps4-sample",
        "source": "Published Aeolia PS4 / DG1000FGF84HT Linux CPUID flags, cross-checked against AMD GDC 2024 Jaguar matrix and LLVM btver2",
        "supported": supported,
        "unsupported": unsupported,
        "unknown": unknown,
        "notes": [
            "AES and PCLMUL are observed in the published Aeolia PS4 sample and enabled by the strict Jaguar TCG profile.",
            "RDRAND is absent from the Aeolia CPUID flags and disabled by the strict Jaguar TCG profile.",
            "This profile represents one PS4 sample and does not prove identical CPUID bits across all PS4 revisions.",
            "QEMU TCG cannot model FXSR_OPT, OSVW, TOPOEXT, or MISALIGNSSE; those features remain unknown.",
        ],
    }


def load_json(path: Path | None, default):
    if path is None:
        return default
    return json.loads(path.read_text())


def feature_for(insn) -> list[str]:
    found = []
    for group, feature in GROUP_FEATURES.items():
        gid = GROUPS.get(group)
        if gid is not None and gid in insn.groups:
            found.append(feature)
    name = insn.mnemonic.lower()
    for label, names in SPECIAL_MNEMONICS.items():
        if name in names:
            found.append(SPECIAL_FEATURES[label])
    if "VAES" in found or "VPCLMULQDQ" in found:
        # Intel SDM Vol. 2: VEX.128 crypto uses AVX and the original AES or
        # PCLMULQDQ bit. VEX.256 and EVEX forms require the newer extension.
        # Capstone's opcode starts after any legacy segment/address prefix.
        wide, base = ("VAES", "AES") if "VAES" in found else ("VPCLMULQDQ", "PCLMUL")
        if insn.opcode[0] in (0xC4, 0xC5) and insn.operands[0].size == 16:
            found.remove(wide)
            found.extend(("AVX", base))
        else:
            found = [feature for feature in found if feature != base]
    # Capstone 5 does not assign distinct groups for every late vector ISA.
    # Its decoded instruction ID/name plus complete VEX/EVEX decode is used for
    # these extension-specific cases, not a byte-pattern scan.
    if insn.opcode[0] == 0x62 and "AVX512" not in found:
        found.append("AVX512")
    return sorted(set(found))


def classify_feature(feature: str, profile: dict) -> tuple[str, str]:
    if feature in profile.get("unsupported", []):
        return "incompatible", "unsupported_by_profile"
    if feature in profile.get("unknown", []):
        return "unverified", "feature_support_unverified"
    return "compatible", "supported_by_profile"


def phase_for(path: str) -> tuple[int, list[str]]:
    p = path.lower().replace("\\", "/")
    name = PurePosixPath(p.split("!/")[-1]).name
    rules = [
        (0, "first_stage_init", {"init"}),
        (1, "bootstrap_linker_bionic", {"linker64", "linker", "linkerconfig"}),
        (2, "avb_filesystem_partitions", {"avbctl", "avbtool", "fsck.erofs", "e2fsck", "snapuserd", "lpdump", "lpunpack"}),
        (3, "selinux_policy", {"secilc", "selinux_setup", "sefcontext_compile"}),
        (4, "second_stage_init", {"init"}),
        (5, "apex_and_linkerconfig", {"apexd", "linkerconfig"}),
        (6, "binder_service_managers", {"servicemanager", "hwservicemanager", "vndservicemanager"}),
        (7, "storage_security_services", {"vold", "android.hardware.keymint-service", "android.hardware.gatekeeper-service", "keystore2"}),
        (8, "art_zygote", {"app_process", "app_process64", "dex2oat", "odrefresh", "profman"}),
        (9, "system_server_framework", {"system_server"}),
        (10, "graphics_stack", {"surfaceflinger", "android.hardware.composer.hwc3-service.drm", "android.hardware.graphics.allocator-service.minigbm", "mapper.minigbm.so", "libminigbm_gralloc.so", "libgbm_mesa.so"}),
    ]
    for rank, phase, names in rules:
        if name in names:
            return rank, [phase]
    if "/priv-app/" in p or "/app/" in p or "/apk!/lib/" in p:
        return 12, ["systemui_ruby_desktop_apps"]
    if "/apex/" in p:
        return 5, ["apex_payload_or_service"]
    return 13, ["other_native_component"]


def likely_executable_path(path: str) -> bool:
    name = PurePosixPath(path.split("!/")[-1]).name.lower()
    return name in {
        "init", "secilc", "selinux_setup", "apexd", "linkerconfig", "servicemanager",
        "hwservicemanager", "vndservicemanager", "vold", "keystore2", "app_process",
        "app_process64", "system_server", "surfaceflinger", "zygote", "zygote64",
        "android.hardware.keymint-service", "android.hardware.gatekeeper-service",
        "android.hardware.graphics.allocator-service.minigbm", "android.hardware.composer.hwc3-service.drm",
        "fsck.erofs", "e2fsck", "avbctl", "snapuserd", "secilc",
    }


def parse_runtime_faults(paths: list[Path]) -> set[tuple[str, int]]:
    result: set[tuple[str, int]] = set()
    pattern = re.compile(r"in\s+([^\s\[]+)\[([0-9a-fA-F]+),")
    for path in paths:
        try:
            text = path.read_text(errors="replace")
        except OSError:
            continue
        for match in pattern.finditer(text):
            result.add((Path(match.group(1)).name, int(match.group(2), 16)))
    return result


def get_llvm_lines(path: Path, findings: list[dict], llvm_objdump: str) -> dict[int, str]:
    if not findings:
        return {}
    wanted: dict[int, str] = {}
    pattern = re.compile(r"^\s*([0-9a-fA-F]+):\s*(.*)$")
    # Full-file objdump output can be many gigabytes for large Android ELFs.
    # Start each bounded range at a Capstone-decoded instruction boundary and
    # ask LLVM to decode only the containing executable section bytes.
    max_range = 0x100000
    targets = sorted(
        (str(finding.get("section") or ""),
         int(finding["elf_virtual_address"], 16),
         int(finding.get("encoding", {}).get("size", 1)))
        for finding in findings
    )
    groups: list[tuple[str, int, int, set[int]]] = []
    for section, address, size in targets:
        if groups and groups[-1][0] == section and address < groups[-1][1] + max_range:
            old_section, start, end, addresses = groups[-1]
            addresses.add(address)
            groups[-1] = (old_section, start, max(end, address + size), addresses)
        else:
            groups.append((section, address, address + size, {address}))

    for section, start, end, addresses in groups:
        command = [llvm_objdump, "-d", "--x86-asm-syntax=intel"]
        if section:
            command.append(f"--section={section}")
        command.extend((f"--start-address=0x{start:x}", f"--stop-address=0x{end:x}", str(path)))
        try:
            proc = subprocess.run(
                command, check=False, capture_output=True, text=True,
                errors="replace", timeout=30,
            )
        except (OSError, subprocess.TimeoutExpired):
            continue
        if proc.returncode:
            continue
        for line in proc.stdout.splitlines():
            match = pattern.match(line)
            if not match:
                continue
            address = int(match.group(1), 16)
            if address in addresses:
                wanted[address] = match.group(2).strip()
    return wanted


DISASM_WINDOW = 1 << 20


def disasm_resync(md, blob: bytes, base: int, stats: dict):
    """Linear-sweep a section, resynchronising past undecodable bytes.

    Capstone's disasm() stops at the first byte it cannot decode, which is
    common for data embedded in executable sections. Stopping there would leave
    the remainder of the section unaudited, so skip one byte and continue. The
    number of skipped bytes is reported rather than hidden.
    """
    size = len(blob)
    offset = 0
    while offset < size:
        window = blob[offset:offset + DISASM_WINDOW + 16]
        limit = offset + DISASM_WINDOW
        last_end = offset
        for insn in md.disasm(window, base + offset):
            start = insn.address - base
            if start >= limit:
                break
            yield insn
            last_end = start + insn.size
        if last_end == offset:
            stats["undecodable_bytes"] = stats.get("undecodable_bytes", 0) + 1
            offset += 1
        else:
            offset = last_end


def decode_elf(data: bytes, display_path: str, profile: dict, llvm_objdump: str,
               llvm_temp_file: Path | None, runtime_faults: set[tuple[str, int]],
               emulator: dict) -> dict:
    elf = Elf64(data)
    result = {
        "sha256": sha256(data), "elf_class": elf.elf_class,
        "machine": elf.machine, "elf_type": elf.elf_type,
        "soname": elf.soname, "needed": sorted(set(elf.needed)),
        "rpath": elf.rpath, "runpath": elf.runpath,
        "interpreter": elf.interpreter, "findings": [], "unsupported_count": 0,
        "unverified_count": 0, "emulator_supported_count": 0,
        "decode_errors": [],
    }
    if elf.decode_error:
        result["decode_errors"].append(elf.decode_error)
        return result
    if elf.machine != 62 or elf.elf_class != 64:
        result["non_target_elf"] = True
        return result

    md = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_64)
    md.detail = True
    findings = []
    feature_counts: dict[str, dict[str, int]] = {}
    for section in elf.executable_sections():
        start, size = section["offset"], section["size"]
        blob = data[start:start + size]
        if len(blob) != size:
            result["decode_errors"].append(f"truncated_exec_section:{section['name']}")
            continue
        stats = result.setdefault("decode_stats", {})
        for insn in disasm_resync(md, blob, section["addr"], stats):
            features = feature_for(insn)
            for feature in features:
                status, profile_status = classify_feature(feature, profile)
                bucket = "supported" if status == "compatible" else profile_status
                counts = feature_counts.setdefault(feature, {})
                counts[bucket] = counts.get(bucket, 0) + 1
                if status == "compatible":
                    continue
                function, function_offset = elf.function_at(insn.address)
                file_offset = elf.file_offset(insn.address, section)
                # Emulator evidence is keyed by exact encoding so a validated
                # opcode form cannot accidentally bless every operand/prefix
                # form sharing a mnemonic.
                emulator_ops = None
                observed = (Path(display_path.split("!/")[-1]).name, file_offset or insn.address) in runtime_faults
                if status == "unverified":
                    category = "uncertain_reachability_requires_runtime_validation"
                    result["unverified_count"] += 1
                elif observed:
                    # This states that the instruction was reached in that run;
                    # it does not assert reachability for every input/path.
                    category = "unconditionally_reachable"
                    result["unsupported_count"] += 1
                else:
                    category = "uncertain_reachability_requires_runtime_validation"
                    result["unsupported_count"] += 1
                findings.append({
                    "category": category,
                    "profile_status": profile_status,
                    "feature": feature,
                    "mnemonic": insn.mnemonic,
                    "operands": insn.op_str,
                    "instruction_id": insn.id,
                    "encoding": {
                        "bytes": insn.bytes.hex(), "size": insn.size,
                        "vex_or_evex_prefix": bool(insn.bytes and insn.bytes[0] in (0x62, 0xC4, 0xC5, 0x8F)),
                        "operand_widths": [op.size * 8 for op in insn.operands],
                        "groups": [md.group_name(g) for g in insn.groups],
                    },
                    "section": section["name"],
                    "elf_virtual_address": f"0x{insn.address:x}",
                    "elf_file_offset": f"0x{file_offset:x}" if file_offset is not None else None,
                    "function": function,
                    "function_offset": f"0x{function_offset:x}" if function_offset is not None else None,
                    "runtime_observed": observed,
                    "emulator_status": "not_listed",
                })


    findings.sort(key=lambda f: (int(f["elf_file_offset"], 16) if f["elf_file_offset"] else 0, f["feature"]))
    result["findings"] = findings
    result["feature_counts"] = feature_counts
    # Independent LLVM decode is retained for each finding. The tool writes
    # an exact instruction line without treating objdump's mnemonic alone as
    # the feature classifier.
    llvm_path = llvm_temp_file
    created = None
    if findings and llvm_path is None:
        fd, temp_name = tempfile.mkstemp(prefix="boot28-isa-", suffix=".elf")
        os.close(fd)
        created = Path(temp_name)
        created.write_bytes(data)
        llvm_path = created
    if findings and llvm_path:
        addr_to_indices: dict[int, list[int]] = {}
        for index, finding in enumerate(findings):
            addr = int(finding["elf_virtual_address"], 16)
            addr_to_indices.setdefault(addr, []).append(index)
        decoded = get_llvm_lines(llvm_path, findings, llvm_objdump)
        for addr, indices in addr_to_indices.items():
            for index in indices:
                findings[index]["llvm_objdump"] = decoded.get(addr)
                findings[index]["llvm_crosscheck"] = "matched_address" if addr in decoded else "address_not_emitted"
    if created:
        created.unlink(missing_ok=True)
    return result


def apply_emulator_inventory(record: dict, emulator: dict) -> None:
    """Classify findings against the emulator inventory, keyed by exact encoding.

    Done after the decode cache so a changed inventory never needs a re-decode.
    A validated opcode form must not bless every operand or prefix form that
    shares its mnemonic, hence the key is the full instruction bytes.
    """
    encodings = emulator.get("encodings", {})
    unsupported = unverified = supported = 0
    for finding in record.get("findings", []):
        entry = encodings.get(finding["encoding"]["bytes"])
        if entry and entry.get("status") == "validated":
            finding["category"] = "supported_by_existing_kernel_isa_emulator"
            finding["emulator_status"] = "validated"
            supported += 1
            continue
        if finding.get("category") == "supported_by_existing_kernel_isa_emulator":
            finding["category"] = "uncertain_reachability_requires_runtime_validation"
        finding["emulator_status"] = entry.get("status", "not_listed") if entry else "not_listed"
        if finding.get("profile_status") == "feature_support_unverified":
            unverified += 1
        else:
            unsupported += 1
    record["unsupported_count"] = unsupported
    record["unverified_count"] = unverified
    record["emulator_supported_count"] = supported


def cache_key(digest: str, profile: dict) -> str:
    profile_hash = sha256(json.dumps(profile, sort_keys=True).encode())
    version = ".".join(map(str, capstone.cs_version()[:2]))
    return f"{digest}:{profile_hash}:{version}:decoder-{SCHEMA}"


class Audit:
    def __init__(self, args, profile: dict, cache: dict, runtime_faults: set[tuple[str, int]], emulator: dict):
        self.args = args
        self.profile = profile
        self.cache = cache
        self.runtime_faults = runtime_faults
        self.emulator = emulator
        self.binaries: dict[str, dict] = {}
        self.issues: list[dict] = []
        self.roots: list[dict] = []
        self.rc_seeds: list[dict] = []
        self.seen_files: set[tuple[int, int]] = set()
        self.scanned_count = 0
        self.cache_hits = 0
        self.collect_only = False
        self.pending: dict[str, tuple[bytes, str]] = {}

    def scan_bytes(self, data: bytes, display: str, component: str, file_mode: int | None = None) -> None:
        if not data.startswith(ELF_MAGIC):
            return
        digest = sha256(data)
        key = cache_key(digest, self.profile)
        cached = self.cache.get("entries", {}).get(key)
        if cached is not None and any(
            str(error).startswith("incomplete_exec_section") for error in cached.get("decode_errors", [])
        ):
            cached = None  # truncated by the old decoder; decode the whole section
        if self.collect_only:
            if cached is None and key not in self.pending:
                self.pending[key] = (data, display)
            return
        if cached is not None:
            record = dict(cached)
            record["findings"] = [dict(finding) for finding in cached.get("findings", [])]
            self.cache_hits += 1
        else:
            record = decode_elf(data, display, self.profile, self.args.llvm_objdump, None,
                                self.runtime_faults, self.emulator)
            self.cache.setdefault("entries", {})[key] = record
        rank, phases = phase_for(display)
        record = dict(record)
        record["findings"] = [dict(finding) for finding in record.get("findings", [])]
        apply_emulator_inventory(record, self.emulator)
        record.update({
            "path": display, "component": component,
            "priority": rank, "boot_phases": phases,
            "executable_file_mode": bool(file_mode is not None and file_mode & 0o111),
            "source_project": self.args.source_map.get(
                record.get("soname") or Path(display.split("!/")[-1]).name, "unknown"
            ),
        })
        symbol_source = self.args.symbol_map.get(digest)
        if symbol_source:
            try:
                symbol_elf = Elf64(Path(symbol_source).expanduser().read_bytes())
                if symbol_elf.machine != record.get("machine"):
                    raise ValueError("symbol ELF machine does not match candidate")
                candidate_elf = Elf64(data)
                if symbol_elf.executable_signature() != candidate_elf.executable_signature():
                    raise ValueError("symbol ELF executable sections do not match candidate")
                for finding in record.get("findings", []):
                    function, function_offset = symbol_elf.function_at(
                        int(finding["elf_virtual_address"], 16)
                    )
                    finding["function"] = function
                    finding["function_offset"] = f"0x{function_offset:x}" if function_offset is not None else None
                    finding["symbol_source"] = str(symbol_source)
            except (OSError, ValueError) as exc:
                self.issues.append({"path": symbol_source, "issue": f"symbol_map_error:{exc}"})
        for finding in record.get("findings", []):
            annotation_key = f"{digest}:{finding.get('elf_file_offset')}:{finding.get('feature')}"
            annotation = self.args.classification_map.get(annotation_key)
            if annotation is None:
                annotation = self.args.classification_map.get(
                    f"{digest}:{finding.get('elf_file_offset')}"
                )
            if annotation:
                finding["category"] = annotation["category"]
                finding["classification_evidence"] = annotation.get("evidence")
                if "emulator_status" in annotation:
                    finding["emulator_status"] = annotation["emulator_status"]
        self.binaries[display] = record
        self.scanned_count += 1

    def scan_archive_bytes(self, data: bytes, display: str, component: str, depth: int = 0) -> None:
        if depth > 5:
            self.issues.append({"path": display, "issue": "nested_archive_depth_limit"})
            return
        try:
            from io import BytesIO
            with zipfile.ZipFile(BytesIO(data)) as archive:
                for info in archive.infolist():
                    if info.is_dir():
                        continue
                    name = info.filename
                    child = display + "!/" + name
                    suffix = PurePosixPath(name).suffix.lower()
                    if suffix in ZIP_EXTS:
                        try:
                            self.scan_archive_bytes(archive.read(info), child, component, depth + 1)
                        except (OSError, zipfile.BadZipFile, RuntimeError) as exc:
                            self.issues.append({"path": child, "issue": f"nested_archive_error:{exc}"})
                    elif name.endswith("apex_payload.img"):
                        self.scan_payload_image(archive.read(info), child, component)
                    elif suffix == ".so":
                        self.scan_bytes(archive.read(info), child, component)
        except (zipfile.BadZipFile, OSError) as exc:
            self.issues.append({"path": display, "issue": f"zip_error:{exc}"})

    def scan_payload_image(self, data: bytes, display: str, component: str) -> None:
        with tempfile.TemporaryDirectory(prefix="boot28-apex-payload-") as td:
            image = Path(td) / "apex_payload.img"
            out = Path(td) / "root"
            image.write_bytes(data)
            magic = data[1024:1028]
            try:
                if magic == b"\xe2\xe1\xf5\xe0":
                    subprocess.run([self.args.fsck_erofs, f"--extract={out}", str(image)], check=True,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
                else:
                    debugfs = shutil.which(self.args.debugfs)
                    if not debugfs:
                        self.issues.append({"path": display, "issue": "apex_ext4_payload_requires_debugfs"})
                        return
                    out.mkdir()
                    subprocess.run([debugfs, "-R", f"rdump / {out}", str(image)], check=True,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
                self.scan_root(out, component, display + "!/payload")
            except (subprocess.CalledProcessError, OSError) as exc:
                detail = exc.stderr.strip() if isinstance(exc, subprocess.CalledProcessError) and exc.stderr else str(exc)
                self.issues.append({"path": display, "issue": f"apex_payload_extract_error:{detail}"})

    def scan_root(self, root: Path, component: str, display_root: str | None = None) -> None:
        try:
            root_real = root.resolve(strict=True)
        except OSError as exc:
            self.issues.append({"path": str(root), "issue": f"root_error:{exc}"})
            return
        label = display_root or str(root)
        self.roots.append({"component": component, "path": str(root), "display": label})
        for current, dirs, files in os.walk(root, followlinks=False, onerror=lambda e: self.issues.append({"path": e.filename, "issue": f"walk_error:{e.strerror}"})):
            cur = Path(current)
            kept_dirs = []
            for dirname in dirs:
                p = cur / dirname
                if p.is_symlink():
                    # os.walk does not recurse directory symlinks with
                    # followlinks=False; leave them out rather than implying
                    # their targets were scanned.
                    continue
                else:
                    kept_dirs.append(dirname)
            dirs[:] = kept_dirs
            for filename in files:
                path = cur / filename
                display_path = f"{label}/{path.relative_to(root)}"
                try:
                    if path.is_symlink():
                        resolved = path.resolve(strict=True)
                        if not resolved.is_file() or not resolved.is_relative_to(root_real):
                            continue
                        path = resolved
                    st = path.stat()
                    key = (hash(root_real), st.st_ino)
                    if key in self.seen_files:
                        continue
                    self.seen_files.add(key)
                    # Read the ELF magic for every file; archives are opened only
                    # by suffix to avoid treating arbitrary ZIP data as ELF.
                    with path.open("rb") as stream:
                        head = stream.read(4)
                        if head == ELF_MAGIC:
                            stream.seek(0)
                            self.scan_bytes(stream.read(), display_path, component, st.st_mode)
                            continue
                    if path.suffix.lower() in ZIP_EXTS:
                        self.scan_archive_bytes(path.read_bytes(), display_path, component)
                    if path.suffix.lower() in {".rc", ".rc.d"}:
                        self.scan_init_rc(path, display_path, component)
                except (OSError, PermissionError) as exc:
                    self.issues.append({"path": str(path), "issue": f"unreadable:{exc}"})

    def scan_init_rc(self, path: Path, display_path: str, component: str) -> None:
        try:
            text = path.read_text(errors="replace")
        except OSError:
            return
        service_pattern = re.compile(r"^\s*service\s+(\S+)\s+(/\S+)", re.M)
        exec_pattern = re.compile(r"^\s*exec(?:_background)?\s+(?:[^\n]*?\s--\s+)?(/\S+)", re.M)
        for match in service_pattern.finditer(text):
            self.rc_seeds.append({"component": component, "rc": display_path,
                                  "service": match.group(1), "executable": match.group(2)})
        for match in exec_pattern.finditer(text):
            executable = match.group(1)
            self.rc_seeds.append({"component": component, "rc": display_path,
                                  "service": Path(executable).name, "executable": executable})

    def extract_erofs(self, label: str, image: Path) -> Path:
        digest = sha256_file(image)
        dest = self.args.cache_dir / "extracted" / re.sub(r"[^A-Za-z0-9_.-]", "_", label) / digest[:20]
        marker = dest / ".boot28-isa-image.json"
        if marker.is_file():
            try:
                if json.loads(marker.read_text()).get("image_sha256") == digest:
                    return dest
            except (OSError, json.JSONDecodeError):
                pass
        if dest.exists():
            shutil.rmtree(dest)
        dest.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run([self.args.fsck_erofs, f"--extract={dest}", str(image)], check=True)
        dest.mkdir(exist_ok=True)
        marker.write_text(json.dumps({"image_sha256": digest, "source": str(image)}, indent=2) + "\n")
        return dest

    def extract_ext4(self, label: str, image: Path) -> Path:
        digest = sha256_file(image)
        dest = self.args.cache_dir / "extracted" / re.sub(r"[^A-Za-z0-9_.-]", "_", label) / digest[:20]
        marker = dest / ".boot28-isa-image.json"
        if marker.is_file():
            try:
                if json.loads(marker.read_text()).get("image_sha256") == digest:
                    return dest
            except (OSError, json.JSONDecodeError):
                pass
        if dest.exists():
            shutil.rmtree(dest)
        dest.mkdir(parents=True)
        subprocess.run([self.args.debugfs, "-R", f"rdump / {dest}", str(image)], check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        marker.write_text(json.dumps({"image_sha256": digest, "source": str(image)}, indent=2) + "\n")
        return dest

    def extract_boot(self, label: str, image: Path) -> Path:
        if not self.args.unpack_bootimg:
            raise RuntimeError("--unpack-bootimg is required for --boot-image")
        digest = sha256_file(image)
        dest = self.args.cache_dir / "boot" / re.sub(r"[^A-Za-z0-9_.-]", "_", label) / digest[:20]
        marker = dest / ".boot28-isa-image.json"
        if marker.is_file():
            try:
                if json.loads(marker.read_text()).get("image_sha256") == digest:
                    return dest
            except (OSError, json.JSONDecodeError):
                pass
        if dest.exists():
            shutil.rmtree(dest)
        dest.mkdir(parents=True)
        subprocess.run([self.args.unpack_bootimg, "--boot_img", str(image), "--out", str(dest)], check=True)
        marker.write_text(json.dumps({"image_sha256": digest, "source": str(image)}, indent=2) + "\n")
        return dest

    def scan_cpio(self, data: bytes, display: str, component: str) -> None:
        # Android ramdisks are newc/crc cpio. Decompress supported formats
        # before parsing; unknown formats remain explicit audit issues.
        try:
            if data.startswith(b"\x1f\x8b"):
                data = gzip.decompress(data)
            elif data.startswith(b"\xfd7zXZ\0"):
                data = lzma.decompress(data)
            elif data.startswith(b"\x28\xb5\x2f\xfd"):
                data = self.decompress_external("zstd", data)
            elif data.startswith(b"\x04\x22\x4d\x18"):
                data = self.decompress_external("lz4", data)
            elif data.startswith(b"\x02\x21\x4c\x18"):
                data = self.decompress_external("lz4", data)
        except (OSError, EOFError, lzma.LZMAError, RuntimeError) as exc:
            self.issues.append({"path": display, "issue": f"ramdisk_decompress_error:{exc}"})
            return
        if not (data.startswith(b"070701") or data.startswith(b"070702")):
            self.issues.append({"path": display, "issue": "unsupported_ramdisk_cpio_format"})
            return
        pos = 0
        while pos + 110 <= len(data) and data[pos:pos + 6] in (b"070701", b"070702"):
            try:
                fields = [int(data[pos + 6 + i * 8:pos + 14 + i * 8], 16) for i in range(13)]
            except ValueError:
                break
            mode, filesize, namesize = fields[1], fields[6], fields[11]
            name_start = pos + 110
            name_end = name_start + namesize
            if name_end > len(data):
                break
            name = data[name_start:name_end - 1].decode("utf-8", "replace")
            content_start = (name_end + 3) & ~3
            content_end = content_start + filesize
            if content_end > len(data):
                break
            content = data[content_start:content_end]
            child = display + "!/" + name
            if name == "TRAILER!!!":
                break
            if content.startswith(ELF_MAGIC):
                self.scan_bytes(content, child, component, mode)
            elif Path(name).suffix.lower() in ZIP_EXTS:
                self.scan_archive_bytes(content, child, component)
            pos = (content_end + 3) & ~3

    @staticmethod
    def decompress_external(tool: str, data: bytes) -> bytes:
        binary = shutil.which(tool)
        if not binary:
            raise RuntimeError(f"missing {tool} for compressed ramdisk")
        proc = subprocess.run([binary, "-d", "-c"], input=data, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)
        return proc.stdout


def parse_label_paths(values: list[str], option: str) -> list[tuple[str, Path]]:
    result = []
    for value in values:
        if "=" not in value:
            raise ValueError(f"{option} expects LABEL=PATH, got {value!r}")
        label, raw_path = value.split("=", 1)
        result.append((label, Path(raw_path).expanduser().resolve()))
    return result


def build_dependency_report(binaries: dict[str, dict], rc_seeds: list[dict]) -> dict:
    def image_path(path: str, record: dict) -> str | None:
        # Translate report display paths back to their Android mount path.
        # EROFS labels look like `system(image.img)/system/bin/init`; extracted
        # roots look like `.../<digest>/system/bin/init`.
        if "!/" in path:
            outer, inner = path.split("!/", 1)
            archive_name = Path(outer.rsplit("/", 1)[-1].split("(", 1)[0]).name
            if archive_name.endswith(".apex"):
                module = archive_name[:-5]
                inner = re.sub(r"^apex_payload\.img!/?", "", inner)
                return f"/apex/{module}/{inner.lstrip('/')}"
            return None
        component = str(record.get("component", "")).split("(", 1)[0]
        match = re.search(r"\)/((?:system|vendor|product|system_ext|odm|apex)/.*)$", path)
        if match:
            return "/" + match.group(1)
        if component in {"system", "vendor", "product", "system_ext", "odm"}:
            marker = f"/{component}/"
            offset = path.rfind(marker)
            if offset >= 0:
                return "/" + component + "/" + path[offset + len(marker):]
        return None

    def namespace_for(path: str | None, record: dict) -> str | None:
        interpreter = record.get("interpreter") or ""
        if "/bootstrap/" in interpreter or "/bootstrap/" in (path or ""):
            return "bootstrap"
        if path and path.startswith("/apex/"):
            return "apex:" + path.split("/", 3)[2]
        return None

    def library_dirs(path: str | None, record: dict, namespace: str | None) -> list[str]:
        # Android's bootstrap linker keeps the bootstrap Bionic namespace for
        # the whole dependency closure, including system libraries that
        # themselves need libc/libdl/libm. Resolve those dependencies against
        # the bootstrap copies before considering ordinary system libraries.
        if namespace == "bootstrap":
            return ["/system/lib64/bootstrap", "/system/lib64", "/system_ext/lib64", "/product/lib64"]
        if namespace and namespace.startswith("apex:"):
            module = namespace.split(":", 1)[1]
            return [f"/apex/{module}/lib64", "/system/lib64", "/system_ext/lib64"]
        if path and path.startswith("/apex/"):
            module = path.split("/", 3)[2]
            return [f"/apex/{module}/lib64", "/system/lib64", "/system_ext/lib64"]
        if "/system/lib64/bootstrap/" in (path or ""):
            return ["/system/lib64/bootstrap", "/system/lib64"]
        component = str(record.get("component", "")).split("(", 1)[0]
        order = {
            "system": ["/system/lib64", "/system_ext/lib64", "/product/lib64"],
            "system_ext": ["/system_ext/lib64", "/system/lib64", "/product/lib64"],
            "product": ["/product/lib64", "/system/lib64", "/system_ext/lib64"],
            "vendor": ["/vendor/lib64", "/odm/lib64", "/system/lib64", "/system_ext/lib64"],
            "odm": ["/odm/lib64", "/vendor/lib64", "/system/lib64", "/system_ext/lib64"],
        }
        return order.get(component, [])

    virtual_paths = {}
    sonames: dict[str, list[str]] = {}
    basename_map: dict[str, list[str]] = {}
    for path, record in binaries.items():
        if record.get("machine") != 62 or record.get("elf_class") != 64:
            continue
        virtual = image_path(path, record)
        if virtual:
            record["virtual_path"] = virtual
            virtual_paths.setdefault(virtual, []).append(path)
        for name in {record.get("soname"), Path(path.split("!/")[-1]).name}:
            if name:
                sonames.setdefault(name, []).append(path)
                basename_map.setdefault(name, []).append(path)
    seeds = {}
    for path, record in binaries.items():
        if likely_executable_path(path):
            rank, _ = phase_for(path)
            seeds[path] = {"phase_rank": rank, "reason": "boot_chain_name"}
    for seed in rc_seeds:
        basename = Path(seed["executable"]).name
        for path in basename_map.get(basename, []):
            rank, _ = phase_for(path)
            seeds[path] = {"phase_rank": min(rank, 6), "reason": f"init_rc_service:{seed['service']}"}
    closures = {}
    for seed_path, meta in sorted(seeds.items(), key=lambda item: (item[1]["phase_rank"], item[0])):
        visited, queue = set(), [seed_path]
        edges = []
        seed_namespace = namespace_for(image_path(seed_path, binaries.get(seed_path, {})),
                                      binaries.get(seed_path, {}))
        while queue:
            current = queue.pop(0)
            if current in visited:
                continue
            visited.add(current)
            record = binaries.get(current, {})
            interpreter = record.get("interpreter")
            if interpreter:
                interpreter_name = PurePosixPath(interpreter).name
                matches = sorted(set(virtual_paths.get(interpreter, [])))
                resolution = "interpreter_path"
                if not matches:
                    matches = sorted(set(basename_map.get(interpreter_name, [])))
                    resolution = "basename_fallback"
                edges.append({
                    "from": current, "kind": "elf_interpreter", "needed": interpreter,
                    "matches": matches, "resolved": len(matches) == 1,
                    "ambiguous": len(matches) > 1, "resolution": resolution,
                })
                queue.extend(matches)
            for needed in record.get("needed", []):
                candidates = sorted(set(basename_map.get(needed, [])))
                path = record.get("virtual_path") or image_path(current, record)
                selected = []
                for directory in library_dirs(path, record, seed_namespace):
                    selected = sorted(set(virtual_paths.get(f"{directory}/{needed}", [])))
                    if selected:
                        break
                resolution = "android_search_path"
                if not selected:
                    selected = candidates
                    resolution = "basename_fallback"
                edges.append({
                    "from": current, "kind": "dt_needed", "needed": needed,
                    "matches": selected, "candidates": candidates,
                    "resolved": len(selected) == 1, "ambiguous": len(selected) > 1,
                    "resolution": resolution,
                })
                queue.extend(selected)
        closures[seed_path] = {
            **meta,
            "priority": meta["phase_rank"],
            "binary_count": len(visited),
            "binaries": sorted(visited),
            "edges": edges,
        }
    return {"schema": CLOSURE_SCHEMA, "seeds": closures, "soname_index": sonames}


def compare_reports(current: dict, baseline_path: Path | None) -> dict | None:
    if not baseline_path:
        return None
    baseline = json.loads(baseline_path.read_text())
    old = baseline.get("binaries", {})
    new = current.get("binaries", {})
    old_findings = set()
    new_findings = set()
    for path, rec in old.items():
        for f in rec.get("findings", []):
            old_findings.add((path, rec.get("sha256"), f.get("elf_file_offset"), f.get("feature"), f.get("mnemonic")))
    for path, rec in new.items():
        for f in rec.get("findings", []):
            new_findings.add((path, rec.get("sha256"), f.get("elf_file_offset"), f.get("feature"), f.get("mnemonic")))
    return {
        "baseline": str(baseline_path),
        "added_findings": [list(x) for x in sorted(new_findings - old_findings)],
        "removed_findings": [list(x) for x in sorted(old_findings - new_findings)],
        "changed_binary_paths": sorted(p for p in set(old) & set(new) if old[p].get("sha256") != new[p].get("sha256")),
        "new_binary_paths": sorted(set(new) - set(old)),
        "removed_binary_paths": sorted(set(old) - set(new)),
    }


def summary_text(report: dict) -> str:
    records = list(report.get("binaries", {}).values())
    findings = [(path, rec, f) for path, rec in report.get("binaries", {}).items() for f in rec.get("findings", [])]
    unsupported = [x for x in findings if x[2]["profile_status"] == "unsupported_by_profile"]
    unknown = [x for x in findings if x[2]["profile_status"] == "feature_support_unverified"]
    by_phase: dict[str, int] = {}
    by_feature: dict[str, int] = {}
    by_category: dict[str, int] = {}
    profile_counts: dict[str, dict[str, int]] = {}
    for rec in records:
        for feature, buckets in rec.get("feature_counts", {}).items():
            aggregate = profile_counts.setdefault(feature, {})
            for bucket, count in buckets.items():
                aggregate[bucket] = aggregate.get(bucket, 0) + count
    for path, rec, f in unsupported:
        for phase in rec.get("boot_phases", []):
            by_phase[phase] = by_phase.get(phase, 0) + 1
        by_feature[f["feature"]] = by_feature.get(f["feature"], 0) + 1
    for _, _, finding in findings:
        category = finding.get("category", "uncertain_reachability_requires_runtime_validation")
        by_category[category] = by_category.get(category, 0) + 1
    lines = [
        f"# BOOT28 ISA audit: {report.get('candidate', 'candidate')}",
        "",
        f"- ELF files analyzed: {len(records)}",
        f"- SHA-256 cache hits: {report.get('cache_hits', 0)}",
        f"- Unsupported-ISA instructions: {len(unsupported)}",
        f"- Product-specific/unverified feature instructions: {len(unknown)}",
        f"- File/image scan issues: {len(report.get('issues', []))}",
        f"- ELF records with decode errors: {sum(bool(r.get('decode_errors')) for r in records)}",
        "",
        "## Unsupported instructions by feature",
        "",
    ]
    lines.extend([f"- `{k}`: {v}" for k, v in sorted(by_feature.items())] or ["- None found."])
    lines += ["", "## Profile feature counts", ""]
    lines.extend([
        f"- `{feature}`: " + ", ".join(f"{bucket}={count}" for bucket, count in sorted(counts.items()))
        for feature, counts in sorted(profile_counts.items())
    ] or ["- No profiled extension instructions decoded."])
    lines += ["", "## Finding categories", ""]
    lines.extend([f"- `{category}`: {count}" for category, count in sorted(by_category.items())]
                 or ["- No instruction findings."])
    lines += ["", "## Boot-priority distribution", ""]
    lines.extend([f"- `{k}`: {v}" for k, v in sorted(by_phase.items())] or ["- No unsupported instructions classified."])
    lines += ["", "## Highest-priority findings", ""]
    for path, rec, f in sorted(unsupported, key=lambda x: (x[1].get("priority", 99), x[0], x[2].get("elf_file_offset") or ""))[:100]:
        lines.append(
            f"- priority {rec.get('priority')} `{path}` + `{f.get('elf_file_offset')}` "
            f"{f.get('function') or '?'}: `{f['mnemonic']} {f['operands']}` ({f['feature']}; {f['category']})"
        )
    if len(unsupported) > 100:
        lines.append(f"- … {len(unsupported) - 100} additional findings are in JSON.")
    lines += ["", "Static decoding identifies feature use; absent runtime evidence, reachability remains uncertain.", ""]
    return "\n".join(lines)


_PENDING: dict[str, tuple[bytes, str]] = {}


def _decode_pending_item(task):
    key, profile, llvm_objdump, runtime_faults = task
    data, display = _PENDING[key]
    return key, decode_elf(data, display, profile, llvm_objdump, None, runtime_faults, {})


def decode_pending(collector: "Audit", cache: dict, profile: dict, runtime_faults, emulator: dict, args) -> None:
    import multiprocessing
    _PENDING.clear()
    _PENDING.update(collector.pending)
    if not _PENDING:
        return
    # Largest first keeps the pool busy to the end. Workers inherit _PENDING by fork.
    order = sorted(_PENDING, key=lambda k: -len(_PENDING[k][0]))
    tasks = [(key, profile, args.llvm_objdump, runtime_faults) for key in order]
    print(f"isa-audit: decoding {len(tasks)} uncached ELF files with {args.jobs} jobs", file=sys.stderr)
    with multiprocessing.get_context("fork").Pool(args.jobs) as pool:
        for done, (key, record) in enumerate(pool.imap_unordered(_decode_pending_item, tasks), 1):
            cache.setdefault("entries", {})[key] = record
            if done % 200 == 0 or done == len(tasks):
                print(f"isa-audit: decoded {done}/{len(tasks)}", file=sys.stderr)
    _PENDING.clear()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", default="unspecified")
    parser.add_argument("--root", action="append", default=[], metavar="LABEL=PATH")
    parser.add_argument("--erofs-image", action="append", default=[], metavar="LABEL=PATH")
    parser.add_argument("--ext4-image", action="append", default=[], metavar="LABEL=PATH")
    parser.add_argument("--archive", action="append", default=[], metavar="LABEL=PATH")
    parser.add_argument("--ramdisk", action="append", default=[], metavar="LABEL=PATH")
    parser.add_argument("--boot-image", action="append", default=[], metavar="LABEL=PATH")
    parser.add_argument("--unpack-bootimg", default="unpack_bootimg")
    parser.add_argument("--fsck-erofs", default="fsck.erofs")
    parser.add_argument("--debugfs", default="debugfs")
    parser.add_argument("--llvm-objdump", default="llvm-objdump")
    parser.add_argument("--cpu-profile", type=Path)
    parser.add_argument("--emulator-inventory", type=Path)
    parser.add_argument("--source-map", type=Path)
    parser.add_argument("--symbol-map", type=Path)
    parser.add_argument("--classification-map", type=Path)
    parser.add_argument("--runtime-log", action="append", default=[], type=Path)
    parser.add_argument("--baseline", type=Path)
    parser.add_argument("--cache-dir", type=Path, default=Path(".boot28-isa-cache"))
    parser.add_argument("--jobs", type=int, default=1,
                        help="decode ELF files that are not cached in this many processes")
    parser.add_argument("--json-out", type=Path, required=True)
    parser.add_argument("--summary-out", type=Path, required=True)
    args = parser.parse_args()
    args.cache_dir = args.cache_dir.expanduser().resolve()
    args.json_out = args.json_out.expanduser().resolve()
    args.summary_out = args.summary_out.expanduser().resolve()
    args.source_map = load_json(args.source_map, {})
    args.symbol_map = load_json(args.symbol_map, {})
    args.classification_map = load_json(args.classification_map, {})
    valid_categories = {
        "unconditionally_reachable",
        "correctly_guarded_cpu_dispatched_optimization_path",
        "incorrectly_guarded_cpu_dispatched_optimization_path",
        "supported_by_existing_kernel_isa_emulator",
        "not_supported_by_existing_kernel_isa_emulator",
        "uncertain_reachability_requires_runtime_validation",
    }
    for key, annotation in args.classification_map.items():
        if annotation.get("category") not in valid_categories:
            raise SystemExit(f"invalid category for classification {key}: {annotation.get('category')}")
    profile = load_json(args.cpu_profile, default_profile())
    emulator = load_json(args.emulator_inventory, {"instructions": {}})
    cache_path = args.cache_dir / "decode-cache.json"
    args.cache_dir.mkdir(parents=True, exist_ok=True)
    cache = load_json(cache_path if cache_path.is_file() else None, {"schema": SCHEMA, "entries": {}})
    runtime_faults = parse_runtime_faults(args.runtime_log)
    def traverse(audit: "Audit") -> None:
        for label, path in parse_label_paths(args.root, "--root"):
            audit.scan_root(path, label)
        for label, image in parse_label_paths(args.erofs_image, "--erofs-image"):
            root = audit.extract_erofs(label, image)
            audit.scan_root(root, label, f"{label}({image.name})")
        for label, image in parse_label_paths(args.ext4_image, "--ext4-image"):
            root = audit.extract_ext4(label, image)
            audit.scan_root(root, label, f"{label}({image.name})")
        for label, archive in parse_label_paths(args.archive, "--archive"):
            audit.scan_archive_bytes(archive.read_bytes(), f"{label}({archive.name})", label)
        for label, ramdisk in parse_label_paths(args.ramdisk, "--ramdisk"):
            audit.scan_cpio(ramdisk.read_bytes(), f"{label}({ramdisk.name})", label)
        for label, boot_image in parse_label_paths(args.boot_image, "--boot-image"):
            root = audit.extract_boot(label, boot_image)
            for candidate in root.rglob("*"):
                if candidate.is_file() and "ramdisk" in candidate.name.lower():
                    audit.scan_cpio(candidate.read_bytes(), f"{label}({candidate.name})", label)

    try:
        if args.jobs > 1:
            # Pass 1 walks the inputs only to find ELF files missing from the
            # cache; they are decoded in parallel and stored. Pass 2 is the
            # normal walk and finds everything cached.
            collector = Audit(args, profile, cache, runtime_faults, emulator)
            collector.collect_only = True
            traverse(collector)
            decode_pending(collector, cache, profile, runtime_faults, emulator, args)
        audit = Audit(args, profile, cache, runtime_faults, emulator)
        traverse(audit)
    except (ValueError, OSError, subprocess.CalledProcessError, RuntimeError) as exc:
        print(f"isa-audit: {exc}", file=sys.stderr)
        return 2

    report = {
        "schema": SCHEMA,
        "candidate": args.candidate,
        "cpu_profile": profile,
        "decoder": {"capstone": capstone.__version__, "llvm_objdump": args.llvm_objdump},
        "runtime_faults": [{"soname": name, "file_offset": f"0x{offset:x}"} for name, offset in sorted(runtime_faults)],
        "roots": audit.roots,
        "init_rc_seeds": audit.rc_seeds,
        "binary_count": len(audit.binaries),
        "cache_hits": audit.cache_hits,
        "binaries": audit.binaries,
        "dependency_closure": build_dependency_report(audit.binaries, audit.rc_seeds),
        "issues": audit.issues,
    }
    report["comparison"] = compare_reports(report, args.baseline)
    cache_path.write_text(json.dumps(cache, sort_keys=True, separators=(",", ":")) + "\n")
    args.json_out.parent.mkdir(parents=True, exist_ok=True)
    args.summary_out.parent.mkdir(parents=True, exist_ok=True)
    args.json_out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    args.summary_out.write_text(summary_text(report))
    print(summary_text(report))
    print(f"JSON report: {args.json_out}")
    print(f"SHA-256 cache: {cache_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
