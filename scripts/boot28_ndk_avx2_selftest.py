#!/usr/bin/env python3
"""Differential test: every generated AVX2 stub must equal the real AVX2 instruction, bit for bit.

For each (instruction, register assignment, operand form) the original instruction and its stub run on
identical random state: all sixteen ymm registers, a memory block (addressed through r8, an indexed form
and the stack pointer), the flags, and a red-zone sentinel. The outputs, including the flags and the
untouched red zone, must be identical. Needs an AVX2 host CPU and llvm-mc.
  --quick   few register assignments per form; default is the exhaustive set.
Prints a summary line and exits non-zero on any mismatch."""
import ctypes
import mmap
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import boot28_ndk_avx2_stubs as S  # noqa: E402

YMM_BYTES = 16 * 32
MEM_OFFSET = YMM_BYTES
MEM_BYTES = 128
IN_BYTES = YMM_BYTES + MEM_BYTES
OUT_BYTES = YMM_BYTES + 8 + 16 * 8 + 128 + 128

LANE3 = sorted(S.LANEWISE - {"vpshufd", "vpshuflw", "vpshufhw", "vpslldq", "vpsrldq", "vpalignr",
                             "vpblendw", "vpabsb", "vpabsw", "vpabsd"} - S.COUNT_SHIFTS)
IMM_UNARY = ["vpshufd", "vpshuflw", "vpshufhw", "vpslldq", "vpsrldq"]
IMM_SHIFT = sorted(S.COUNT_SHIFTS)
IMM3 = ["vpalignr", "vpblendw"]
ABS = ["vpabsb", "vpabsw", "vpabsd"]
MEMS = ["(%r8)", "0x20(%r8)", "0x10(%r8,%r9,2)", "0x10(%rsp)"]


def regs(rng, count, quick):
    """Register assignments including the aliasing cases that matter."""
    out = []
    for _ in range(3 if quick else 14):
        out.append([rng.randrange(16) for _ in range(count)])
    out.append([0] * count)
    out.append([15] * count)
    out.append(list(range(count)))
    out.append(list(range(15, 15 - count, -1)))
    if count >= 3:
        out.append([5, 5, 9][:count])
        out.append([9, 5, 5][:count])
        out.append([5, 9, 5][:count])
    return out


def cases(quick):
    rng = random.Random(0xAB12)
    out = []
    for op in LANE3:
        for a, b, d in regs(rng, 3, quick):
            out.append((op, ["%%ymm%d" % b, "%%ymm%d" % a, "%%ymm%d" % d]))
        for mem in MEMS if not quick else MEMS[:2] + MEMS[3:]:
            for a, d, _ in regs(rng, 3, quick)[:4]:
                out.append((op, [mem, "%%ymm%d" % a, "%%ymm%d" % d]))
    for op in IMM_UNARY:
        for imm in ([0, 1, 0x1b, 0xe4, 0xff] if not quick else [0x1b, 0xe4]):
            if op in ("vpslldq", "vpsrldq"):
                imm = imm % 17
            for s, d, _ in regs(rng, 3, quick):
                out.append((op, ["$0x%x" % imm, "%%ymm%d" % s, "%%ymm%d" % d]))
    for op in IMM_SHIFT:
        for imm in (0, 1, 7, 15, 31, 33, 63, 64, 200):
            for s, d, _ in regs(rng, 3, True):
                out.append((op, ["$0x%x" % imm, "%%ymm%d" % s, "%%ymm%d" % d]))
        for c, s, d in regs(rng, 3, quick):
            out.append((op, ["%%xmm%d" % c, "%%ymm%d" % s, "%%ymm%d" % d]))
        for mem in MEMS:
            out.append((op, [mem, "%ymm3", "%ymm4"]))
            out.append((op, [mem, "%ymm6", "%ymm6"]))
    for op in IMM3:
        for imm in ([0, 0x5a, 0xff, 3] if not quick else [0x5a]):
            if op == "vpalignr":
                imm = imm % 34
            for b, a, d in regs(rng, 3, quick):
                out.append((op, ["$0x%x" % imm, "%%ymm%d" % b, "%%ymm%d" % a, "%%ymm%d" % d]))
            for mem in MEMS:
                out.append((op, ["$0x%x" % imm, mem, "%ymm2", "%ymm3"]))
    for imm in range(0, 256, 1 if not quick else 37):
        for a, b, d in regs(rng, 3, True):
            out.append(("vpblendd", ["$0x%x" % imm, "%%ymm%d" % b, "%%ymm%d" % a, "%%ymm%d" % d]))
        for mem in MEMS:
            out.append(("vpblendd", ["$0x%x" % imm, mem, "%ymm10", "%ymm11"]))
    for op in ABS:
        for s, d, _ in regs(rng, 3, quick):
            out.append((op, ["%%ymm%d" % s, "%%ymm%d" % d]))
        for mem in MEMS:
            out.append((op, [mem, "%ymm8"]))
    for op in sorted(S.WIDEN):
        for s, d, _ in regs(rng, 3, quick):
            out.append((op, ["%%xmm%d" % s, "%%ymm%d" % d]))
        for mem in MEMS:
            out.append((op, [mem, "%ymm5"]))
    for op in sorted(S.BROADCAST):
        for s, d, _ in regs(rng, 3, quick):
            out.append((op, ["%%xmm%d" % s, "%%ymm%d" % d]))
            out.append((op, ["%%xmm%d" % s, "%%xmm%d" % d]))
        for mem in MEMS:
            out.append((op, [mem, "%ymm7"]))
            out.append((op, [mem, "%xmm7"]))
    for imm in range(256 if not quick else 0):
        for s, d, _ in regs(rng, 3, True)[:5]:
            for op in ("vpermq", "vpermpd"):
                out.append((op, ["$0x%x" % imm, "%%ymm%d" % s, "%%ymm%d" % d]))
    for imm in ([0x4e, 0xb1, 0x1b, 0xe4, 0x00, 0xff, 0x93] if quick else []):
        for s, d, _ in regs(rng, 3, True)[:5]:
            out.append(("vpermq", ["$0x%x" % imm, "%%ymm%d" % s, "%%ymm%d" % d]))
    for imm in (0x4e, 0x1b, 0x93, 0xe4, 0x00, 0xff, 0xb1, 0x39):
        for mem in MEMS:
            out.append(("vpermq", ["$0x%x" % imm, mem, "%ymm6"]))
            out.append(("vpermpd", ["$0x%x" % imm, mem, "%ymm14"]))
    for op in ("vpermd", "vpermps", "vpsllvd", "vpsrlvd", "vpsravd", "vpsllvq", "vpsrlvq"):
        for a, b, d in regs(rng, 3, quick):
            out.append((op, ["%%ymm%d" % b, "%%ymm%d" % a, "%%ymm%d" % d]))
        for mem in MEMS:
            out.append((op, [mem, "%ymm3", "%ymm4"]))
            out.append((op, [mem, "%ymm6", "%ymm6"]))
        out.append((op, ["RIP+0", "%ymm3", "%ymm5"]))
        out.append((op, ["0x10(%r10)", "%ymm3", "%ymm5"]))
        # memory addressed through the registers the stub saves and computes with
        out.append((op, ["(%rax)", "%ymm2", "%ymm3"]))
        out.append((op, ["0x18(%rax)", "%ymm1", "%ymm8"]))
        out.append((op, ["(%rax,%rcx,2)", "%ymm2", "%ymm3"]))
        out.append((op, ["(%rdx,%rcx,2)", "%ymm4", "%ymm4"]))
    for op in ("vpmaskmovd", "vpmaskmovq"):
        for m, d in ((2, 3), (4, 4), (9, 1), (15, 0)):
            for mem in MEMS:
                out.append((op, [mem, "%%ymm%d" % m, "%%ymm%d" % d]))
        for src, m in ((3, 2), (5, 5), (9, 1), (0, 14)):
            for mem in ("0x20(%rsp)", "(%rsp)", "0x30(%rsp)"):
                out.append((op, ["%%ymm%d" % src, "%%ymm%d" % m, mem]))
        out.append((op, ["(%rax)", "%ymm2", "%ymm3"]))
        out.append((op, ["(%rax,%rcx,2)", "%ymm2", "%ymm3"]))
    for g in ("%eax", "%ecx", "%edx", "%ebx", "%r11d", "%r15d", "%ebp"):
        for s in (0, 3, 15):
            out.append(("vpmovmskb", ["%%ymm%d" % s, g]))
    for m, b, a, d in [(9, 3, 4, 5), (1, 2, 1, 0), (7, 7, 7, 7), (12, 13, 14, 15), (0, 15, 0, 15)]:
        out.append(("vpblendvb", ["%%ymm%d" % m, "%%ymm%d" % b, "%%ymm%d" % a, "%%ymm%d" % d]))
        out.append(("vpblendvb", ["%%ymm%d" % m, "(%r8)", "%%ymm%d" % a, "%%ymm%d" % d]))
    for op in LANE3[::3] + sorted(S.WIDEN)[::2] + ["vpbroadcastd", "vpbroadcastq", "vpbroadcastb", "vpbroadcastw"]:
        for off in (0, 16, 40):
            out.append((op, ["RIP+%d" % off, "%ymm2", "%ymm3"] if op in LANE3 else ["RIP+%d" % off, "%ymm5"]))
    for op in IMM_SHIFT[::2]:
        out.append((op, ["RIP+8", "%ymm2", "%ymm3"]))
    out.append(("vpblendvb", ["%ymm9", "RIP+16", "%ymm4", "%ymm5"]))
    out.append(("vpblendd", ["$0x5a", "RIP+16", "%ymm4", "%ymm5"]))
    return out + INPLACE_CASES


INPLACE_CASES = []
for _op in ("vpand", "vpandn", "vpor", "vpxor", "vpunpckldq", "vpunpckhdq", "vpunpcklqdq", "vpunpckhqdq"):
    for _a, _b, _d in ((1, 2, 3), (9, 4, 15), (0, 0, 0), (7, 12, 7), (5, 5, 2)):
        INPLACE_CASES.append((_op, ["%%ymm%d" % _b, "%%ymm%d" % _a, "%%ymm%d" % _d]))
    for _m in MEMS:
        INPLACE_CASES.append((_op, [_m, "%ymm3", "%ymm6"]))
        INPLACE_CASES.append((_op, [_m, "%ymm12", "%ymm1"]))
for _imm in range(0, 256, 5):
    INPLACE_CASES.append(("vpblendd", ["$0x%x" % _imm, "%ymm1", "%ymm2", "%ymm3"]))
    INPLACE_CASES.append(("vpblendd", ["$0x%x" % _imm, "%ymm9", "%ymm8", "%ymm15"]))
    INPLACE_CASES.append(("vpblendd", ["$0x%x" % (_imm & 15), "%xmm1", "%xmm2", "%xmm3"]))
    INPLACE_CASES.append(("vpblendd", ["$0x%x" % _imm, "(%r8)", "%ymm2", "%ymm3"]))
for _imm in (0, 1, 0x20, 0x31, 0x13, 0x02):
    INPLACE_CASES.append(("vperm2i128", ["$0x%x" % _imm, "%ymm1", "%ymm2", "%ymm3"]))
    INPLACE_CASES.append(("vperm2i128", ["$0x%x" % _imm, "0x20(%r8)", "%ymm2", "%ymm3"]))
    INPLACE_CASES.append(("vperm2i128", ["$0x%x" % _imm, "%ymm9", "%ymm10", "%ymm11"]))
for _imm in (0, 1):
    for _a, _b, _d in ((1, 2, 3), (9, 10, 11), (0, 5, 0), (15, 3, 3)):
        INPLACE_CASES.append(("vinserti128", ["$%d" % _imm, "%%xmm%d" % _b, "%%ymm%d" % _a, "%%ymm%d" % _d]))
        INPLACE_CASES.append(("vextracti128", ["$%d" % _imm, "%%ymm%d" % _a, "%%xmm%d" % _d]))
    INPLACE_CASES.append(("vinserti128", ["$%d" % _imm, "(%r8)", "%ymm4", "%ymm5"]))
    INPLACE_CASES.append(("vextracti128", ["$%d" % _imm, "%ymm6", "0x20(%rsp)"]))
INPLACE_CASES += [("vbroadcasti128", [_m, "%%ymm%d" % _d]) for _m in MEMS for _d in (0, 7, 13)]
INPLACE_CASES += [("vpbroadcastd", [_m, "%%ymm%d" % _d]) for _m in MEMS for _d in (0, 7, 13)]
INPLACE_CASES += [("vpbroadcastd", [_m, "%%xmm%d" % _d]) for _m in MEMS for _d in (0, 7, 13)]
INPLACE_CASES += [("vpbroadcastq", [_m, "%%ymm%d" % _d]) for _m in MEMS for _d in (0, 7, 13)]

PROLOGUE = r"""
.macro LOADALL
    .irp i,0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15
    vmovups 32*\i(%rdi),%ymm\i
    .endr
.endm
.macro STOREALL
    .irp i,0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15
    vmovups %ymm\i,32*\i(%rsi)
    .endr
.endm
.macro HARNESS name, body
    .globl \name
\name:
    push %rbx
    push %rbp
    push %r12
    push %r13
    push %r14
    push %r15
    lea 512(%rdi),%r8
    xor %r9d,%r9d
    mov $4,%r9d
    sub $0x80,%rsp
    xor %r10d,%r10d
    .irp k,0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15
    mov %r10,8*\k(%rsp)
    .endr
    mov 0(%r8),%rax
    mov 8(%r8),%rcx
    mov 16(%r8),%rdx
    mov 24(%r8),%rbx
    mov 32(%r8),%rbp
    mov 40(%r8),%r11
    mov 48(%r8),%r12
    mov 56(%r8),%r13
    mov 64(%r8),%r14
    mov 72(%r8),%r15
    # data block at 0x10(%rsp): 96 bytes copied from the memory block
    .irp k,0,1,2,3,4,5,6,7,8,9,10,11
    mov 8*\k(%r8),%r10
    mov %r10,0x10+8*\k(%rsp)
    .endr
    movabs $0xA5A5A5A5A5A5A5A5,%r10
    .irp k,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16
    mov %r10,-8*\k(%rsp)
    .endr
    LOADALL
    mov $0x8d5,%r10d
    push %r10
    popfq
    \body
    pushfq
    pop %r10
    mov %r10,512(%rsi)
    STOREALL
    mov %rax,520(%rsi)
    mov %rcx,528(%rsi)
    mov %rdx,536(%rsi)
    mov %rbx,544(%rsi)
    mov %rbp,552(%rsi)
    mov %rsi,560(%rsi)
    mov %rdi,568(%rsi)
    mov %r11,576(%rsi)
    mov %r12,584(%rsi)
    mov %r13,592(%rsi)
    mov %r14,600(%rsi)
    mov %r15,608(%rsi)
    # red zone and the stack data block
    .irp k,0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15
    mov -8*(\k+1)(%rsp),%r10
    mov %r10,648+8*\k(%rsi)
    .endr
    .irp k,0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15
    mov 8*\k(%rsp),%r10
    mov %r10,776+8*\k(%rsi)
    .endr
    add $0x80,%rsp
    pop %r15
    pop %r14
    pop %r13
    pop %r12
    pop %rbp
    pop %rbx
    ret
.endm
    .text
"""
DATA = "\n.balign 16\n.Ldata:\n" + "\n".join(
    "    .byte " + ",".join(str((i * 37 + j * 11 + 5) % 256) for j in range(16)) for i in range(12)) + "\n"
RIP = re.compile(r"^RIP\+(\d+)$")


def reg_names_hit(operands):
    return set(re.findall(r"%(?:r|e)?(?:[a-ds][xil]|[sb]p|r\d+d?)\b", " ".join(operands)))


def encode(lines, workdir):
    """Machine code of each instruction, assembled by llvm-mc."""
    path = os.path.join(workdir, "enc.S")
    with open(path, "w") as stream:
        stream.write("\n".join(lines) + "\n")
    out = subprocess.run(["llvm-mc", "-triple=x86_64-linux-gnu", "-mattr=+avx2", "-show-encoding", path],
                         capture_output=True, text=True, check=True).stdout
    return [bytes(int(x, 16) for x in m.group(1).split(",")) for m in
            re.finditer(r"# encoding: \[([^\]]*)\]", out)]


def build(tests, workdir):
    asm = [PROLOGUE]
    names = []
    def concrete(operands):
        return [RIP.sub(lambda m: ".Ldata+%s(%%rip)" % m.group(1), o) for o in operands]

    def objdump_style(operands):
        return [RIP.sub("0x0(%rip)", o) for o in operands]

    def target_of(operands):
        for o in operands:
            m = RIP.match(o)
            if m:
                return int(m.group(1))
        return None

    encodings = encode([".Ldata:"] + ["%s %s" % (op, ",".join(concrete(o))) for op, o in tests], workdir)
    for k, (op, operands) in enumerate(tests):
        original = "%s %s" % (op, ",".join(concrete(operands)))
        patched = S.inplace_patch(encodings[k], op, objdump_style(operands))
        if patched is not None and target_of(operands) is not None:
            names.append(None)  # a patched rip-relative instruction cannot be relocated into the harness
            continue
        try:
            if patched is not None:
                stub = ".byte " + ",".join("0x%02x" % b for b in patched)
            else:
                stub = "\n    ".join(S.gen_any(op, objdump_style(operands), target_of(operands)))
                stub = re.sub(r"\{RIP:(\d+):\w+\}", lambda m: "%s+.Ldata(%%rip)" % m.group(1), stub)
        except S.Unsupported:
            names.append(None)
            continue
        joined = " ".join(operands)
        prefix = ""
        if re.search(r"%rax\b", joined):
            prefix += "mov %r8,%rax;"
        if re.search(r"%r10\b", joined):
            prefix += "mov %r8,%r10;"
        if re.search(r"%rdx\b", joined):
            prefix += "mov %r8,%rdx;"
        if re.search(r"%rcx\b", joined):
            prefix += "mov $4,%ecx;"
        asm.append("HARNESS t%d_o, \"%s%s\"" % (k, prefix, original))
        asm.append("HARNESS t%d_s, \"%s%s\"" % (k, prefix, stub.replace("\n", ";")))
        names.append(k)
    src = os.path.join(workdir, "t.S")
    with open(src, "w") as stream:
        stream.write("\n".join(asm) + DATA + "\n")
    obj = os.path.join(workdir, "t.o")
    subprocess.run(["llvm-mc", "-triple=x86_64-linux-gnu", "-filetype=obj", "-mattr=+avx2", "-o", obj, src],
                   check=True)
    binary = os.path.join(workdir, "t.bin")
    subprocess.run(["llvm-objcopy", "-O", "binary", "--only-section=.text", obj, binary], check=True)
    symbols = {}
    for line in subprocess.run(["llvm-nm", obj], capture_output=True, text=True, check=True).stdout.splitlines():
        parts = line.split()
        if len(parts) == 3:
            symbols[parts[2]] = int(parts[0], 16)
    return names, open(binary, "rb").read(), symbols


def vectors(rng, count):
    out = []
    specials = [b"\x00", b"\xff", b"\x80", b"\x7f", b"\x01", b"\xfe"]
    for v in range(count):
        data = bytearray(rng.getrandbits(8) for _ in range(IN_BYTES))
        if v % 4 == 1:
            for i in range(0, len(data), 7):
                data[i:i + 1] = rng.choice(specials)
        if v % 4 == 2:
            for i in range(0, YMM_BYTES, 4):
                data[i:i + 4] = rng.choice([b"\x00\x00\x00\x00", b"\xff\xff\xff\xff", b"\x00\x00\x00\x80",
                                            b"\xff\xff\xff\x7f", data[i:i + 4]])
        if v % 4 == 3:
            for i in range(0, YMM_BYTES, 4):
                if rng.random() < 0.7:
                    data[i:i + 4] = bytes([rng.randrange(0, 70), 0, 0, 0])
                elif rng.random() < 0.5:
                    data[i:i + 4] = bytes([rng.randrange(0, 8), 0, 0, 0xff])
        out.append(bytes(data))
    return out


def main():
    quick = "--quick" in sys.argv
    if "avx2" not in open("/proc/cpuinfo").read():
        raise SystemExit("this self-test needs an AVX2-capable CPU")
    rng = random.Random(7)
    tests = cases(quick)
    work = tempfile.mkdtemp(prefix="avx2st.")
    try:
        names, blob, symbols = build(tests, work)
        mem = mmap.mmap(-1, (len(blob) + 4095) // 4096 * 4096,
                        prot=mmap.PROT_READ | mmap.PROT_WRITE | mmap.PROT_EXEC)
        mem.write(blob)
        base = ctypes.addressof(ctypes.c_char.from_buffer(mem))
        fn = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p)
        bad = skipped = vecs = 0
        for k, name in enumerate(names):
            if name is None:
                skipped += 1
                continue
            orig = fn(base + symbols["t%d_o" % k])
            stub = fn(base + symbols["t%d_s" % k])
            for data in vectors(rng, 4 if quick else 8):
                inb = ctypes.create_string_buffer(data, IN_BYTES)
                a = ctypes.create_string_buffer(OUT_BYTES)
                b = ctypes.create_string_buffer(OUT_BYTES)
                orig(ctypes.addressof(inb), ctypes.addressof(a))
                stub(ctypes.addressof(inb), ctypes.addressof(b))
                vecs += 1
                x, y = bytes(a.raw), bytes(b.raw)
                # rsi and rdi in the dump are the buffer addresses themselves; blank them
                x = x[:560] + b"\0" * 16 + x[576:]
                y = y[:560] + b"\0" * 16 + y[576:]
                if x != y:
                    bad += 1
                    if bad <= 12:
                        diff = [i for i in range(len(x)) if x[i] != y[i]][:6]
                        print("MISMATCH %s %s at offsets %s" % (tests[k][0], ",".join(tests[k][1]), diff))
                    break
        print("configs=%d skipped=%d vectors=%d mismatches=%d" % (len(tests), skipped, vecs, bad))
        return 1 if bad else 0
    finally:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
