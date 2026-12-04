#!/usr/bin/env python3
"""Regression checks for scripts/boot28-isa-audit.py feature classification.

Run: python3 tests/isa-audit/test_feature_classification.py
Requires the pinned Capstone from scripts/requirements-isa-audit.txt.

The encodings are fixed bytes, so the test does not depend on the host CPU.
"""
import importlib.util
import pathlib
import sys

import capstone

ROOT = pathlib.Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("isa_audit", ROOT / "scripts" / "boot28-isa-audit.py")
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)

PROFILE = audit.default_profile()

# name: (bytes, expected feature set, expected worst classification)
CASES = {
    # AES-NI / PCLMULQDQ, legacy SSE encodings.
    "aesenc xmm (legacy)": ("660f38dcc1", {"AES"}, "unverified"),
    "pclmulqdq xmm (legacy)": ("660f3a44c100", {"PCLMUL"}, "unverified"),
    # VEX.128: what clang -march=btver2 emits for the 128-bit intrinsics.
    # Requires AES/PCLMUL + AVX, not VAES/VPCLMULQDQ.
    "vaesenc xmm (VEX.128)": ("c4e279dcc1", {"AES", "AVX"}, "unverified"),
    "vaesenc xmm, m128 (VEX.128)": ("c4e279dc07", {"AES", "AVX"}, "unverified"),
    "vaesimc xmm (VEX.128)": ("c4e279dbc1", {"AES", "AVX"}, "unverified"),
    "vaeskeygenassist xmm (VEX.128)": ("c4e379dfc101", {"AES", "AVX"}, "unverified"),
    "vpclmulqdq xmm (VEX.128)": ("c4e37944c100", {"PCLMUL", "AVX"}, "unverified"),
    # VEX.256 / EVEX: these genuinely require VAES / VPCLMULQDQ.
    "vaesenc ymm (VEX.256)": ("c4e27ddcc1", {"VAES"}, "incompatible"),
    "vaesenc ymm, m256 (VEX.256)": ("c4e27ddc07", {"VAES"}, "incompatible"),
    "vpclmulqdq ymm (VEX.256)": ("c4e37d44c100", {"VPCLMULQDQ"}, "incompatible"),
    "vaesenc zmm (EVEX)": ("62f27548dcc1", {"VAES", "AVX512"}, "incompatible"),
    # Other profile checks.
    "rdrand eax": ("0fc7f0", {"RDRAND"}, "unverified"),
    "rdseed eax": ("0fc7f8", {"RDSEED"}, "incompatible"),
    "vpbroadcastd ymm (AVX2)": ("c4e27d58c1", {"AVX2"}, "incompatible"),
    "andn (BMI1)": ("c4e278f2c1", {"BMI1"}, "compatible"),
    # Capstone 5 gives FMA3, XOP, CLFLUSHOPT, CLWB and RDPID no feature group;
    # before schema 11 all of these were reported as compatible.
    "vfmadd231ps (FMA3)": ("c4e271b8c2", {"FMA3"}, "incompatible"),
    "vfmadd132sd (FMA3)": ("c4e2f199c2", {"FMA3"}, "incompatible"),
    "vfnmsub213pd ymm (FMA3)": ("c4e2f5aec2", {"FMA3"}, "incompatible"),
    "vfmaddsub231ps ymm (FMA3)": ("c4e275b6c2", {"FMA3"}, "incompatible"),
    "vfmaddps (FMA4)": ("c4e3f168c320", {"FMA4"}, "incompatible"),
    "vpcmov (XOP)": ("8fe870a2c230", {"XOP"}, "incompatible"),
    "clflushopt": ("660fae38", {"CLFLUSHOPT"}, "incompatible"),
    "clwb": ("660fae30", {"CLWB"}, "incompatible"),
    "rdpid": ("f30fc7f8", {"RDPID"}, "incompatible"),
    # AVX1 forms that Jaguar runs natively must stay compatible.
    "vpaddd xmm (AVX)": ("c5f1fec2", {"AVX"}, "compatible"),
    "vbroadcastss ymm, m32 (AVX)": ("c4e27d1800", {"AVX"}, "compatible"),
    "vbroadcastss ymm, xmm (AVX2)": ("c4e27d18c1", {"AVX2"}, "incompatible"),
    "vpaddd ymm (AVX2)": ("c5f5fec2", {"AVX2"}, "incompatible"),
}

RANK = {"compatible": 0, "unverified": 1, "incompatible": 2}


def main() -> int:
    md = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_64)
    md.detail = True
    failures = 0
    for name, (hexbytes, expected, worst_expected) in CASES.items():
        insns = list(md.disasm(bytes.fromhex(hexbytes), 0x1000))
        if len(insns) != 1 or insns[0].size != len(hexbytes) // 2:
            print(f"FAIL {name}: did not decode as one instruction")
            failures += 1
            continue
        insn = insns[0]
        features = set(audit.feature_for(insn))
        worst = max((audit.classify_feature(f, PROFILE)[0] for f in features),
                    key=RANK.__getitem__, default="compatible")
        ok = features == expected and worst == worst_expected
        status = "ok  " if ok else "FAIL"
        print(f"{status} {name:34} {insn.mnemonic} {insn.op_str:30} -> {sorted(features)} {worst}")
        if not ok:
            print(f"     expected {sorted(expected)} {worst_expected}")
            failures += 1
    print(f"{len(CASES) - failures}/{len(CASES)} passed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
