#!/usr/bin/env python3
"""Build the kernel ISA emulator inventory from evidence, not from a mnemonic list.

The kernel's own isa_emu sources are compiled into a userspace harness with a
shim for the few kernel services they use, and every distinct instruction
encoding from an ISA audit is replayed through the real #UD handler.

* Encodings the host CPU can execute (AVX2, BMI2, ADX, SHA-NI, FMA) are run both
  natively and through the emulator from identical random register, memory and
  flag states, and every architecturally defined result is compared.
* VAES, VPCLMULQDQ and GFNI are not executable on every host. Their emulation
  core is checked against independent references (per-lane AES-NI and PCLMUL,
  and the GF(2^8) definition), and the encoding must also be accepted by the
  handler.
* Everything the handler declines (AVX-512) is listed as declined.

The result feeds boot28-isa-audit.py --emulator-inventory. An encoding is
"validated" only for its exact byte string.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

HOST = Path(__file__).resolve().parent / "isa-emu-host"
CORE_CHECKS = ("vaesenc", "vaesenclast", "vaesdec", "vaesdeclast", "vpclmulqdq", "vgf2p8affineqb")
SCHEMA = 1


def run(command, **kwargs):
    return subprocess.run(command, check=True, **kwargs)


def build(kernel_source: Path, inat_dir: Path, workdir: Path) -> dict[str, Path]:
    fpu = kernel_source / "arch/x86/kernel/fpu"
    flags = ["-O1", "-w", "-fno-strict-aliasing", "-I", str(HOST / "shim"), "-I", str(HOST),
             "-I", str(fpu), "-I", str(kernel_source / "tools/include"),
             "-I", str(kernel_source / "tools/arch/x86/include"),
             "-I", str(kernel_source / "tools/arch/x86/lib"), "-I", str(inat_dir)]
    sources = [str(fpu / "isa_emu_core.c"), str(kernel_source / "tools/arch/x86/lib/insn.c"),
               str(kernel_source / "tools/arch/x86/lib/inat.c")]
    out = {name: workdir / name for name in ("coverage", "diff", "refcheck")}
    run(["gcc", *flags, str(HOST / "harness.c"), *sources, "-o", str(out["coverage"])])
    run(["gcc", *flags, "-DREAL_COPY", str(HOST / "diff.c"), str(HOST / "native.S"), *sources, "-o", str(out["diff"])])
    run(["gcc", "-O2", "-w", "-maes", "-mpclmul", "-I", str(fpu), str(HOST / "refcheck.c"),
         str(fpu / "isa_emu_core.c"), "-o", str(out["refcheck"])])
    return out


def load_encodings(report: Path) -> dict[str, tuple[str, str, str]]:
    data = json.loads(report.read_text())
    found: dict[str, tuple[str, str, str]] = {}
    for record in data["binaries"].values():
        for finding in record["findings"]:
            found.setdefault(finding["encoding"]["bytes"],
                             (finding["feature"], finding["mnemonic"], finding["operands"]))
    return found


def feed(binary: Path, lines: list[str], *args: str) -> list[str]:
    done = subprocess.run([str(binary), *args], input="\n".join(lines) + "\n", text=True,
                          capture_output=True, check=True)
    return done.stdout.splitlines()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kernel-source", type=Path, required=True,
                        help="kernel tree containing arch/x86/kernel/fpu/isa_emu.c and tools/arch/x86/lib")
    parser.add_argument("--inat-dir", type=Path, required=True,
                        help="directory holding the generated arch/x86/lib/inat-tables.c")
    parser.add_argument("--report", type=Path, required=True, help="ISA audit JSON report")
    parser.add_argument("--states", type=int, default=8, help="random states per encoding")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()

    encodings = load_encodings(args.report)
    with tempfile.TemporaryDirectory() as tmp:
        tools = build(args.kernel_source, args.inat_dir, Path(tmp))
        core = subprocess.run([str(tools["refcheck"])], capture_output=True, text=True, check=True).stdout
        core_ok = all(" ok " in line for line in core.splitlines() if line.strip())
        candidates = [(raw, info) for raw, info in encodings.items() if info[0] != "AVX512"]
        keys = [raw for raw, _ in candidates]
        accepted = feed(tools["coverage"], keys)
        diff_in = [f"{raw}\t{info[1]} {info[2]}" for raw, info in candidates]
        diffed = feed(tools["diff"], diff_in, str(args.states))

    inventory: dict[str, dict] = {}
    counts: dict[str, int] = {}
    for (raw, info), cover, diff in zip(candidates, accepted, diffed):
        handled = cover.startswith("HANDLED")
        verdict = diff.split("\t")[1] if "\t" in diff else "?"
        if not handled:
            status, evidence = "declined", "handler returned false"
        elif verdict == "PASS":
            status, evidence = "validated", f"differential-vs-hardware:{args.states}-states"
        elif verdict == "NATIVE_SIGILL" and info[1] in CORE_CHECKS and core_ok:
            status, evidence = "validated", "core-reference"
        elif verdict == "MISMATCH":
            status, evidence = "mismatch", "differs from hardware"
        else:
            status, evidence = "accepted-unverified", f"differential:{verdict}"
        inventory[raw] = {"status": status, "evidence": evidence, "mnemonic": info[1]}
        counts[status] = counts.get(status, 0) + 1
    for raw, info in encodings.items():
        if info[0] == "AVX512":
            inventory[raw] = {"status": "declined", "evidence": "EVEX is not emulated", "mnemonic": info[1]}
            counts["declined"] = counts.get("declined", 0) + 1
    result = {"schema": SCHEMA, "core_references_ok": core_ok, "summary": counts, "encodings": inventory}
    args.out.write_text(json.dumps(result, sort_keys=True, separators=(",", ":")) + "\n")
    print(json.dumps({"core_references_ok": core_ok, **counts}))
    return 0 if core_ok and not counts.get("mismatch") else 1


if __name__ == "__main__":
    sys.exit(main())
