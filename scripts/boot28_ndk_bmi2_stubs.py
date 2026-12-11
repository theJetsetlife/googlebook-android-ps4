"""Stub generator: replaces BMI2 shlx/shrx/sarx/rorx/bzhi/mulx with legacy x86-64 sequences.

The Jaguar CPU (AMD family 16h) has no BMI2. shlx/shrx/sarx/rorx/mulx keep every flag, bzhi sets
CF/ZF/SF/OF and leaves AF/PF undefined, and each stub below preserves exactly those semantics.

Each stub is entered by a 5-byte `jmp rel32` written over the original instruction and ends with a
jump back to the next instruction. The stub skips the 128-byte red zone, preserves RFLAGS, rax, rcx
and every other register, and never calls out.
"""
import re

R64 = ["rax", "rcx", "rdx", "rbx", "rsp", "rbp", "rsi", "rdi"] + ["r%d" % i for i in range(8, 16)]
_TAB = {r: (r, 64) for r in R64}
for _i, _n in enumerate(["eax", "ecx", "edx", "ebx", "esp", "ebp", "esi", "edi"]):
    _TAB[_n] = (R64[_i], 32)
for _i in range(8, 16):
    _TAB["r%dd" % _i] = ("r%d" % _i, 32)

SLOT = {"rax": "0(%rsp)", "rcx": "8(%rsp)"}
FRAME = 128 + 8 * 3  # red zone + flags + rcx + rax
LEGACY = {"shlx": "shl", "shrx": "shr", "sarx": "sar", "rorx": "ror"}


class Unsupported(Exception):
    pass


def parse_reg(tok):
    key = tok.strip().lstrip("%")
    if key not in _TAB:
        raise Unsupported("register " + tok)
    return _TAB[key]


_MEM = re.compile(r"^(-?0x[0-9a-f]+|-?\d+)?\((%\w+)(?:,(%\w+),(\d))?\)$")


def adjust_mem(text, slots=None, frame=None, target=None):
    slots = SLOT if slots is None else slots
    frame = FRAME if frame is None else frame
    m = _MEM.match(text.strip())
    if not m:
        raise Unsupported("memory operand " + text)
    disp, base, index, scale = m.groups()
    if base == "%rip":
        # rip-relative: the stub sits in another segment, so the operand is re-expressed against the original
        # target address (resolved by the rewriter into a displacement relative to the stub's own rip)
        if index or target is None:
            raise Unsupported("rip-relative operand without a target: " + text)
        return "{RIP:%d:r}" % target
    b64, _ = parse_reg(base)
    i64 = parse_reg(index)[0] if index else None
    if b64 in slots or i64 in slots or i64 == "rsp":
        raise Unsupported("memory operand uses a spilled register: " + text)
    d = int(disp, 0) if disp else 0
    if b64 == "rsp":
        d += frame
    out = ("%d" % d if d else "") + "(%" + b64
    if index:
        out += ",%" + i64 + "," + scale
    return out + ")"


def split_operands(text):
    return [x.strip() for x in re.split(r",(?![^()]*\))", text.strip())]


def gen(op, operands, target=None):
    """Return the instruction lines (AT&T) replacing `op operands`, excluding the final jump."""
    if op == "rorx":
        imm, src, dst = operands
        cnt = None
    else:
        cnt, src, dst = operands
    d64, width = parse_reg(dst)
    if d64 == "rsp":
        raise Unsupported("rsp destination")
    acc = "%eax" if width == 32 else "%rax"
    L = ["lea -128(%rsp),%rsp", "pushfq", "push %rcx", "push %rax"]
    if "(" in src:
        L.append("mov %s,%s" % (adjust_mem(src, {}, None, target), acc))  # registers are still intact right after the pushes
    else:
        s64, _ = parse_reg(src)
        if s64 == "rsp":
            raise Unsupported("rsp source")
        L.append("mov %s,%%rax" % (SLOT[s64] if s64 in SLOT else "%" + s64))
    if cnt is not None:
        c64, _ = parse_reg(cnt)
        if c64 == "rsp":
            raise Unsupported("rsp count")
        L.append("mov %s,%%rcx" % (SLOT[c64] if c64 in SLOT else "%" + c64))
        L.append("%s %%cl,%s" % (LEGACY[op], acc))
    else:
        L.append("%s %s,%s" % (LEGACY[op], imm, acc))
    L.append("mov %%rax,%s" % (SLOT[d64] if d64 in SLOT else "%" + d64))
    L += ["pop %rax", "pop %rcx", "popfq", "lea 128(%rsp),%rsp"]
    return L


# ---- bzhi / mulx: spill set rax, rcx, rdx ------------------------------------------------------
SLOT3 = {"rdx": "0(%rsp)", "rax": "8(%rsp)", "rcx": "16(%rsp)"}
FRAME3 = 128 + 8 * 4  # red zone + rdx + rax + rcx + flags


def _loc3(r64):
    return SLOT3[r64] if r64 in SLOT3 else "%" + r64


def gen2(op, operands, target=None):
    """bzhi / mulx. bzhi sets CF/ZF/SF/OF itself (AF/PF are architecturally undefined); mulx keeps every flag."""
    pre = ["lea -128(%rsp),%rsp", "pushfq", "push %rcx", "push %rax", "push %rdx"]
    if op == "bzhi":
        idx, src, dst = operands
        d64, width = parse_reg(dst)
        if d64 == "rsp":
            raise Unsupported("rsp destination")
        acc = "%eax" if width == 32 else "%rax"
        mask = "%edx" if width == 32 else "%rdx"
        L = list(pre)
        if "(" in src:
            L.append("mov %s,%s" % (adjust_mem(src, {}, FRAME3, target), acc))
        else:
            s64, _ = parse_reg(src)
            if s64 == "rsp":
                raise Unsupported("rsp source")
            L.append("mov %s,%%rax" % _loc3(s64))
        i64, _ = parse_reg(idx)
        if i64 == "rsp":
            raise Unsupported("rsp index")
        L.append("mov %s,%%rcx" % _loc3(i64))
        L += ["movzbl %cl,%ecx", "cmp $%d,%%ecx" % width, "jae 1f",
              "mov $1,%edx", "shl %cl,%rdx", "dec %rdx", "and " + mask + "," + acc, "jmp 2f",
              "1:", "test %s,%s" % (acc, acc), "stc", "2:"]
        if width == 32:
            L.append("mov %eax,%eax")  # zero-extend; mov leaves the flags alone
        L += ["mov %%rax,%s" % _loc3(d64),
              "pop %rdx", "pop %rax", "pop %rcx", "lea 136(%rsp),%rsp"]
        return L
    if op == "mulx":
        src, lo, hi = operands
        l64, width = parse_reg(lo)
        h64, w2 = parse_reg(hi)
        if "rsp" in (l64, h64) or width != w2 or width != 64:
            raise Unsupported("mulx: only 64-bit forms with non-rsp destinations")
        L = list(pre)
        if "(" in src:
            L.append("mov %s,%s" % (adjust_mem(src, {}, FRAME3, target), "%rcx"))
        else:
            s64, _ = parse_reg(src)
            if s64 == "rsp":
                raise Unsupported("rsp source")
            L.append("mov %s,%%rcx" % _loc3(s64))
        L.append("mov 0(%rsp),%rax")
        L.append("mul %rcx")
        # store lo, then hi (hi wins when both name the same register)
        L.append("mov %%rax,%s" % _loc3(l64))
        L.append("mov %%rdx,%s" % _loc3(h64))
        L += ["pop %rdx", "pop %rax", "pop %rcx", "popfq", "lea 128(%rsp),%rsp"]
        return L
    raise Unsupported(op)


def gen_any(op, operands, target=None):
    return gen2(op, operands, target) if op in ("bzhi", "mulx") else gen(op, operands, target)
