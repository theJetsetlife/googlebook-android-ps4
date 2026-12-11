#!/usr/bin/env python3
"""Differential test: every generated stub must equal the real BMI2 instruction, bit for bit.

Runs each original instruction and its stub on identical random register/flag/memory state and
compares all 16 GPRs, RFLAGS, and the red zone. Needs a BMI2-capable host CPU and clang.
  --quick   about 3,400 configurations; default is exhaustive (about 44,000)."""
import ctypes, itertools, os, random, re, subprocess, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import boot28_ndk_bmi2_stubs as S

HERE = os.path.dirname(os.path.abspath(__file__))
HARNESS = r'''    .text
    .globl run
    .globl H_ret
    .bss
    .align 8
saved_rsp: .quad 0
blk:       .quad 0
inp:       .quad 0
outp:      .quad 0
tmpv:      .quad 0
    .text
# run(block, in, out): in/out = 18 qwords: regs (R64 order, [4] rsp), [16]=rflags, [17]=redzone-bad
run:
    push %rbx
    push %rbp
    push %r12
    push %r13
    push %r14
    push %r15
    mov %rsp, saved_rsp(%rip)
    mov %rdi, blk(%rip)
    mov %rsi, inp(%rip)
    mov %rdx, outp(%rip)
    movabs $0xA5A5A5A5A5A5A5A5, %rax
    .irp i,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16
    mov %rax, -8*\i(%rsp)
    .endr
    mov inp(%rip), %rax
    pushq 128(%rax)
    popfq
    mov 8(%rax), %rcx
    mov 16(%rax), %rdx
    mov 24(%rax), %rbx
    mov 40(%rax), %rbp
    mov 48(%rax), %rsi
    mov 56(%rax), %rdi
    mov 64(%rax), %r8
    mov 72(%rax), %r9
    mov 80(%rax), %r10
    mov 88(%rax), %r11
    mov 96(%rax), %r12
    mov 104(%rax), %r13
    mov 112(%rax), %r14
    mov 120(%rax), %r15
    mov 0(%rax), %rax
    jmp *blk(%rip)
H_ret:
    mov %rax, tmpv(%rip)
    mov outp(%rip), %rax
    mov %rcx, 8(%rax)
    mov %rdx, 16(%rax)
    mov %rbx, 24(%rax)
    mov %rsp, 32(%rax)
    mov %rbp, 40(%rax)
    mov %rsi, 48(%rax)
    mov %rdi, 56(%rax)
    mov %r8, 64(%rax)
    mov %r9, 72(%rax)
    mov %r10, 80(%rax)
    mov %r11, 88(%rax)
    mov %r12, 96(%rax)
    mov %r13, 104(%rax)
    mov %r14, 112(%rax)
    mov %r15, 120(%rax)
    mov tmpv(%rip), %rcx
    mov %rcx, 0(%rax)
    lea -512(%rsp), %rsp
    pushfq
    pop %rcx
    mov %rcx, 128(%rax)
    lea 512(%rsp), %rsp
    movabs $0xA5A5A5A5A5A5A5A5, %rdx
    xor %ebx, %ebx
    .irp i,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16
    cmp %rdx, -8*\i(%rsp)
    setne %cl
    or %cl, %bl
    .endr
    movzbl %bl, %ebx
    mov %rbx, 136(%rax)
    cld
    mov saved_rsp(%rip), %rsp
    pop %r15
    pop %r14
    pop %r13
    pop %r12
    pop %rbp
    pop %rbx
    ret
'''
REGS = [r for r in S.R64 if r != "rsp"]
N32 = {"rax": "eax", "rcx": "ecx", "rdx": "edx", "rbx": "ebx", "rbp": "ebp", "rsi": "esi", "rdi": "edi"}
for i in range(8, 16):
    N32["r%d" % i] = "r%dd" % i


def name(r, w):
    return "%" + (r if w == 64 else N32[r])


def configs(quick):
    rnd = random.Random(1)
    for op in ("shlx", "shrx", "sarx"):
        for w in (32, 64):
            if quick:
                trio = [(rnd.choice(REGS), rnd.choice(REGS), rnd.choice(REGS)) for _ in range(300)]
                trio += [("rax", "rcx", "rax"), ("rcx", "rax", "rcx"), ("rax", "rax", "rax"), ("rcx", "rcx", "rcx")]
            else:
                trio = list(itertools.product(REGS, REGS, REGS))
            for c, s, d in trio:
                yield ("reg", op, w, [name(c, w), name(s, w), name(d, w)], None)
    for w in (32, 64):
        for s, d in itertools.product(REGS, REGS):
            for imm in ((3,) if quick else (0, 1, 7, 31, 32, 63, 255)):
                yield ("reg", "rorx", w, ["$%d" % imm, name(s, w), name(d, w)], None)
    for op in ("bzhi",):
        for w in (32, 64):
            trio = ([(rnd.choice(REGS), rnd.choice(REGS), rnd.choice(REGS)) for _ in range(300)] + [("rax", "rcx", "rax"), ("rcx", "rax", "rcx"), ("rdx", "rdx", "rdx"), ("rcx", "rcx", "rcx")]) if quick else list(itertools.product(REGS, REGS, REGS))
            for c, s_, d in trio:
                yield ("reg", op, w, [name(c, w), name(s_, w), name(d, w)], None)
    trio = ([(rnd.choice(REGS), rnd.choice(REGS), rnd.choice(REGS)) for _ in range(300)] + [("rcx", "rcx", "rcx"), ("rax", "rax", "rax"), ("rdi", "rax", "rax"), ("rax", "r8", "r8"), ("rax", "rax", "rdx"), ("rdx", "rdx", "rax")]) if quick else list(itertools.product(REGS, REGS, REGS))
    for s_, l, h in trio:
        yield ("reg", "mulx", 64, [name(s_, 64), name(l, 64), name(h, 64)], None)
    mems = [("(%r14)", "r14"), ("0x8(%r14)", "r14"), ("0x8(%rdx)", "rdx"), ("(%rbx,%rsi,4)", "rbx"),
            ("0x10(%r8,%r9,8)", "r8"), ("-0x1c(%rsp)", None),
            ("(%rax)", "rax"), ("0x8(%rcx)", "rcx"), ("0x10(%rax)", "rax"), ("(%rdx)", "rdx"),
            ("(%rbx,%rax,4)", "rbx"), ("0x20(%rdi,%rcx,2)", "rdi")]
    for op in ("shlx", "shrx", "sarx", "bzhi"):
        for w in (32, 64):
            for m, base in mems:
                for c, d in ([("rax", "r12"), ("rcx", "rax"), ("r10", "rcx"), ("rdi", "rdi")] if quick else
                             list(itertools.product(REGS, REGS))):
                    yield ("mem", op, w, [name(c, w), m, name(d, w)], base)
    for m, base in mems:
        for lo, hi in ([("rax", "rdx"), ("rcx", "rcx"), ("r10", "rax"), ("rdx", "rdx")] if quick else
                       list(itertools.product(REGS, REGS))):
            yield ("mem", "mulx", 64, [m, name(lo, 64), name(hi, 64)], base)


def build(cfgs, outdir):
    open(os.path.join(outdir, "harness.S"), "w").write(HARNESS)
    asm = [".text"]
    skipped = 0
    keep = []
    for i, (kind, op, w, ops, base) in enumerate(cfgs):
        try:
            stub = S.gen_any(op, ops)
        except S.Unsupported:
            skipped += 1
            continue
        k = len(keep)
        keep.append((kind, op, w, ops, base))
        asm.append("o%d:\n  %s %s\n  jmp H_ret" % (k, op, ",".join(ops)))
        asm.append("s%d:\n  %s\n  jmp H_ret" % (k, "\n  ".join(stub)))
    asm.append(".data\n.globl table\n.align 8\ntable:")
    for k in range(len(keep)):
        asm.append("  .quad o%d, s%d" % (k, k))
    open(os.path.join(outdir, "tests.S"), "w").write("\n".join(asm) + "\n")
    so = os.path.join(outdir, "t.so")
    subprocess.run(["clang", "-shared", "-fPIC", "-nostdlib", "-Wl,-z,noexecstack", "-o", so,
                    os.path.join(outdir, "harness.S"), os.path.join(outdir, "tests.S")], check=True)
    return keep, skipped, so


def main():
    quick = "--quick" in sys.argv
    vectors = 8 if quick else 12
    out = tempfile.mkdtemp(prefix="bmi2test.")
    keep, skipped, so = build(list(configs(quick)), out)
    lib = ctypes.CDLL(so)
    run = lib.run
    run.argtypes = [ctypes.c_void_p] * 3
    table = (ctypes.c_uint64 * (2 * len(keep))).in_dll(lib, "table")
    buf = ctypes.create_string_buffer(os.urandom(256) * 4, 1024)
    bufaddr = ctypes.addressof(buf) + 256
    rnd = random.Random(2)
    edge = [0, 1, 2, 7, 8, 15, 16, 31, 32, 33, 63, 64, 65, 127, 128, 255, 256, 0xFFFFFFFF, 0x80000000, 2**63, 2**64 - 1]
    bad = 0
    total = 0
    for k, (kind, op, w, ops, base) in enumerate(keep):
        for v in range(vectors):
            ins = (ctypes.c_uint64 * 18)()
            for i in range(16):
                x = rnd.getrandbits(64)
                r = rnd.random()
                if r < 0.5:
                    x = (x & ~0xFFFFFFFF) | rnd.choice(edge) & 0xFFFFFFFF
                ins[i] = x
            ins[16] = 0x2 | (rnd.getrandbits(12) & 0x8D5) | (0x400 if rnd.random() < 0.3 else 0)
            if kind == "mem":
                if base:
                    ins[S.R64.index(base)] = bufaddr
                memtext = next(o for o in ops if "(" in o)
                index = re.search(r",%(\w+),", memtext)
                for r in ("rsi", "r9") + ((index.group(1),) if index else ()):
                    if r != base:
                        ins[S.R64.index(r)] = rnd.randrange(0, 8)
            a = (ctypes.c_uint64 * 18)()
            b = (ctypes.c_uint64 * 18)()
            run(table[2 * k], ctypes.addressof(ins), ctypes.addressof(a))
            run(table[2 * k + 1], ctypes.addressof(ins), ctypes.addressof(b))
            total += 1
            if op == "bzhi":
                a[16] &= ~0x14; b[16] &= ~0x14  # AF and PF are architecturally undefined for bzhi
            if list(a) != list(b):
                bad += 1
                if bad <= 8:
                    diff = [i for i in range(18) if a[i] != b[i]]
                    print("MISMATCH", op, w, ops, "idx", diff, [hex(a[i]) for i in diff], [hex(b[i]) for i in diff])
    print("configs=%d skipped=%d vectors=%d mismatches=%d" % (len(keep), skipped, total, bad))
    sys.exit(1 if bad else 0)


main()
