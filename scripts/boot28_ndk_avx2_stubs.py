"""Stub generator: replaces AVX2 integer instructions with AVX sequences for the Jaguar CPU.

Jaguar (AMD family 16h) executes 256-bit AVX but has no AVX2, so every 256-bit integer instruction
raises #UD. A 256-bit integer operation that works lane by lane is the same operation applied to
each 128-bit half, and the 128-bit VEX forms are plain AVX. Each stub below therefore:

  * skips the 128-byte red zone and spills the temporary vector registers it needs,
  * extracts the high half of every 256-bit source into a temporary (`vextractf128`),
  * runs the 128-bit form on the high halves, then on the low halves in place (the VEX.128 write
    zeroes the high half of the destination),
  * inserts the high result (`vinsertf128`), restores the temporaries and the stack pointer.

Only `lea` adjusts the stack pointer, so RFLAGS and every general register stay untouched, except
for vpmovmskb whose stub saves and restores the flags and one scratch register.

Instructions with a bit-identical AVX form need no stub (`inplace_patch`): vextracti128, vinserti128,
vperm2i128, vbroadcasti128, vpbroadcastd/q loads, vpblendd, the bitwise vpand/vpandn/vpor/vpxor (vandps...)
and the vpunpck{l,h}{dq,qdq} interleaves (vunpck{l,h}{ps,pd}) differ from an AVX instruction only in the
opcode byte and the pp bits, so those sites are patched in place at any length.
"""
import re

from boot28_ndk_bmi2_stubs import Unsupported, split_operands

LANEWISE = frozenset("""
vpaddb vpaddw vpaddd vpaddq vpaddsb vpaddsw vpaddusb vpaddusw
vpsubb vpsubw vpsubd vpsubq vpsubsb vpsubsw vpsubusb vpsubusw
vpand vpandn vpor vpxor
vpcmpeqb vpcmpeqw vpcmpeqd vpcmpeqq vpcmpgtb vpcmpgtw vpcmpgtd vpcmpgtq
vpminsb vpminsw vpminsd vpminub vpminuw vpminud vpmaxsb vpmaxsw vpmaxsd vpmaxub vpmaxuw vpmaxud
vpmullw vpmulld vpmulhw vpmulhuw vpmulhrsw vpmuludq vpmuldq vpmaddwd vpmaddubsw vpsadbw
vpavgb vpavgw vpshufb vpsignb vpsignw vpsignd
vpacksswb vpackssdw vpackuswb vpackusdw
vpunpcklbw vpunpcklwd vpunpckldq vpunpcklqdq vpunpckhbw vpunpckhwd vpunpckhdq vpunpckhqdq
vphaddw vphaddd vphaddsw vphsubw vphsubd vphsubsw
vpsllw vpslld vpsllq vpsrlw vpsrld vpsrlq vpsraw vpsrad
vpabsb vpabsw vpabsd
vpshufd vpshuflw vpshufhw vpslldq vpsrldq vpalignr vpblendw
""".split())

# widening moves: source element bytes consumed by each 128-bit half of the result
WIDEN = {
    "vpmovsxbw": 8, "vpmovzxbw": 8, "vpmovsxbd": 4, "vpmovzxbd": 4, "vpmovsxbq": 2, "vpmovzxbq": 2,
    "vpmovsxwd": 8, "vpmovzxwd": 8, "vpmovsxwq": 4, "vpmovzxwq": 4, "vpmovsxdq": 8, "vpmovzxdq": 8,
}
COUNT_SHIFTS = frozenset("vpsllw vpslld vpsllq vpsrlw vpsrld vpsrlq vpsraw vpsrad".split())
BROADCAST = frozenset("vpbroadcastb vpbroadcastw vpbroadcastd vpbroadcastq".split())
# Bit-identical AVX encodings: mnemonic -> (opcode map, old pp, old opcode, new pp, new opcode, kinds)
# kinds: "y" = only when a ymm register is involved, "ym" = only the ymm or memory-source form
INPLACE = {
    "vextracti128": (3, 1, 0x39, 1, 0x19, "any"),
    "vinserti128": (3, 1, 0x38, 1, 0x18, "any"),
    "vperm2i128": (3, 1, 0x46, 1, 0x06, "any"),
    "vbroadcasti128": (2, 1, 0x5A, 1, 0x1A, "any"),
    "vpblendd": (3, 1, 0x02, 1, 0x0C, "any"),
    "vpand": (1, 1, 0xDB, 0, 0x54, "y"),
    "vpandn": (1, 1, 0xDF, 0, 0x55, "y"),
    "vpor": (1, 1, 0xEB, 0, 0x56, "y"),
    "vpxor": (1, 1, 0xEF, 0, 0x57, "y"),
    "vpunpckldq": (1, 1, 0x62, 0, 0x14, "y"),
    "vpunpckhdq": (1, 1, 0x6A, 0, 0x15, "y"),
    "vpunpcklqdq": (1, 1, 0x6C, 1, 0x14, "y"),
    "vpunpckhqdq": (1, 1, 0x6D, 1, 0x15, "y"),
    "vpbroadcastd": (2, 1, 0x58, 1, 0x18, "mem"),
    "vpbroadcastq": (2, 1, 0x59, 1, 0x19, "mem-ymm"),
}

_MEM = re.compile(r"^(-?0x[0-9a-f]+|-?\d+)?\((%\w+)(?:,(%\w+),(\d))?\)$")
_RIP = re.compile(r"^(-?0x[0-9a-f]+|-?\d+)\(%rip\)$")
GPR64 = re.compile(r"^%(r[abcd]x|r[sd]i|r[sb]p|r(?:8|9|1[0-5]))$")
_YMM = re.compile(r"^%ymm(\d+)$")
_XMM = re.compile(r"^%xmm(\d+)$")
_GPR32 = re.compile(r"^%(e[a-ds][xip]|e[sb]p|r\d+d)$")
SPILL = 32
MAX_TEMPS = 4
FRAME = 128 + SPILL * MAX_TEMPS
RAW = re.compile(r"^(?:[0-9a-f]{2} )+$")


def inplace_patch(raw, op, operands):
    """Return the bytes of a bit-identical AVX instruction, or None when the site needs a stub."""
    entry = INPLACE.get(op)
    if entry is None:
        return None
    mapping, old_pp, old_op, new_pp, new_op, kind = entry
    text = " ".join(operands)
    has_ymm = "%ymm" in text
    has_mem = "(" in operands[0]
    if kind == "y" and not has_ymm:
        return None
    if kind == "mem" and not has_mem:
        return None
    if kind == "mem-ymm" and not (has_mem and "%ymm" in operands[-1]):
        return None
    out = bytearray(raw)
    if raw[0] == 0xC5:
        payload, index, op_index, m = 1, 1, 2, 1
    elif raw[0] == 0xC4:
        payload, index, op_index, m = 2, 2, 3, raw[1] & 0x1F
    else:
        return None
    if m != mapping or raw[op_index] != old_op or (raw[payload] & 3) != old_pp:
        return None
    out[op_index] = new_op
    out[payload] = (raw[payload] & ~3) | new_pp
    return bytes(out)


class Mem:
    """A memory operand that is addressed from the stub, possibly displaced by `extra` bytes."""

    def __init__(self, text, target=None):
        self.text = text.strip()
        self.target = target
        self.frame = FRAME
        m = _RIP.match(self.text)
        self.rip = bool(m)
        if self.rip:
            if target is None:
                raise Unsupported("rip-relative operand without a target")
            self.parts = None
            return
        m = _MEM.match(self.text)
        if not m:
            raise Unsupported("memory operand " + text)
        disp, base, index, scale = m.groups()
        for reg in (base, index):
            if reg and not GPR64.match(reg):
                raise Unsupported("memory operand " + text)
        if index == "%rsp":
            raise Unsupported("memory operand " + text)
        self.parts = (int(disp, 0) if disp else 0, base, index, scale)

    def at(self, extra=0, key=None):
        """Operand text. rip-relative operands become a placeholder resolved after layout."""
        if self.rip:
            return "{RIP:%d:%s}" % (self.target + extra, key or "k")
        disp, base, index, scale = self.parts
        d = disp + extra + (self.frame if base == "%rsp" else 0)
        out = ("%d" % d if d else "") + "(" + base
        if index:
            out += "," + index + "," + scale
        return out + ")"


def parse(op, operands, target=None):
    """Classify operands (AT&T order: [imm] sources... destination)."""
    items = []
    for text in operands:
        t = text.strip()
        if t.startswith("$"):
            items.append(("imm", t))
        elif _YMM.match(t) or _XMM.match(t):
            m = _YMM.match(t) or _XMM.match(t)
            if int(m.group(1)) > 15:
                raise Unsupported("EVEX-only register " + t)
            items.append(("ymm" if t.startswith("%ymm") else "xmm", int(m.group(1))))
        elif _GPR32.match(t):
            items.append(("gpr", t))
        elif "(" in t:
            items.append(("mem", Mem(t, target)))
        else:
            raise Unsupported("operand " + t)
    return items


def pick_temps(used, count):
    free = [i for i in range(16) if i not in used]
    if len(free) < count:
        raise Unsupported("no free vector register")
    return free[:count]


def wrap(temps, body):
    """Spill the temporaries below the red zone, run `body`, restore."""
    if len(temps) > MAX_TEMPS:
        raise Unsupported("too many temporaries")
    out = ["lea -128(%rsp),%rsp", "lea -%d(%%rsp),%%rsp" % (SPILL * MAX_TEMPS)]
    for k, t in enumerate(temps):
        out.append("vmovups %%ymm%d,%d(%%rsp)" % (t, k * SPILL))
    out += body
    for k, t in enumerate(temps):
        out.append("vmovups %d(%%rsp),%%ymm%d" % (k * SPILL, t))
    out.append("lea %d(%%rsp),%%rsp" % FRAME)
    return out


def gen_lanewise(op, operands, target):
    items = parse(op, operands, target)
    if items[-1][0] != "ymm":
        raise Unsupported("destination is not a ymm register")
    dst = items[-1][1]
    srcs = items[:-1]
    imm = [x for x in srcs if x[0] == "imm"]
    srcs = [x for x in srcs if x[0] != "imm"]
    ymm_regs = []
    for kind, val in srcs:
        if kind == "ymm" and val not in ymm_regs:
            ymm_regs.append(val)
    used = set(ymm_regs) | {dst} | {v for k, v in srcs if k in ("xmm",)}
    temps = pick_temps(used, max(len(ymm_regs), 1))
    tmp_of = dict(zip(ymm_regs, temps))
    body = []
    for r in ymm_regs:
        body.append("vextractf128 $1,%%ymm%d,%%xmm%d" % (r, tmp_of[r]))
    imm_text = (imm[0][1] + ",") if imm else ""
    hi_src, lo_src = [], []
    for kind, val in srcs:
        if kind == "ymm":
            hi_src.append("%%xmm%d" % tmp_of[val])
            lo_src.append("%%xmm%d" % val)
        elif kind == "xmm":
            hi_src.append("%%xmm%d" % val)
            lo_src.append("%%xmm%d" % val)
        elif kind == "mem":
            # a shift count is a 128-bit memory operand shared by both halves
            hi_src.append(val.at(0 if op in COUNT_SHIFTS else 16, "h"))
            lo_src.append(val.at(0, "l"))
        else:
            raise Unsupported("source operand")
    # the high result overwrites the temporary that holds the first ymm source's high half
    res = tmp_of[next(v for k, v in srcs if k == "ymm")] if ymm_regs else temps[0]
    body.append("%s %s%s,%%xmm%d" % (op, imm_text, ",".join(hi_src), res))
    body.append("%s %s%s,%%xmm%d" % (op, imm_text, ",".join(lo_src), dst))
    body.append("vinsertf128 $1,%%xmm%d,%%ymm%d,%%ymm%d" % (res, dst, dst))
    return wrap(temps, body)


def gen_blend(op, operands, target):
    """vpblendd with a ymm destination: the 8-bit immediate splits into two 4-bit halves."""
    items = parse(op, operands, target)
    imm, src2, src1, dst = items
    if imm[0] != "imm" or dst[0] != "ymm" or src1[0] != "ymm":
        raise Unsupported("vpblendd form")
    value = int(imm[1][1:], 0)
    lo_imm, hi_imm = "$0x%x" % (value & 0xF), "$0x%x" % (value >> 4)
    temps = pick_temps({dst[1], src1[1]} | ({src2[1]} if src2[0] == "ymm" else set()),
                       2 if src2[0] == "ymm" else 1)
    body = ["vextractf128 $1,%%ymm%d,%%xmm%d" % (src1[1], temps[0])]
    if src2[0] == "ymm":
        body.append("vextractf128 $1,%%ymm%d,%%xmm%d" % (src2[1], temps[1]))
        hi, lo = "%%xmm%d" % temps[1], "%%xmm%d" % src2[1]
    else:
        hi, lo = src2[1].at(16, "h"), src2[1].at(0, "l")
    body.append("vpblendd %s,%s,%%xmm%d,%%xmm%d" % (hi_imm, hi, temps[0], temps[0]))
    body.append("vpblendd %s,%s,%%xmm%d,%%xmm%d" % (lo_imm, lo, src1[1], dst[1]))
    body.append("vinsertf128 $1,%%xmm%d,%%ymm%d,%%ymm%d" % (temps[0], dst[1], dst[1]))
    return wrap(temps, body)


def gen_blendv(op, operands, target):
    """vpblendvb ymm: four operands, the mask register splits as well."""
    items = parse(op, operands, target)
    mask, src2, src1, dst = items
    if not (mask[0] == "ymm" and dst[0] == "ymm" and src1[0] == "ymm"):
        raise Unsupported("vpblendvb form")
    regs = [src1[1], mask[1]] + ([src2[1]] if src2[0] == "ymm" else [])
    temps = pick_temps(set(regs) | {dst[1]}, len(set(regs)))
    tmp_of = {}
    for r, t in zip(dict.fromkeys(regs), temps):
        tmp_of[r] = t
    body = ["vextractf128 $1,%%ymm%d,%%xmm%d" % (r, t) for r, t in tmp_of.items()]
    hi2 = "%%xmm%d" % tmp_of[src2[1]] if src2[0] == "ymm" else src2[1].at(16, "h")
    lo2 = "%%xmm%d" % src2[1] if src2[0] == "ymm" else src2[1].at(0, "l")
    res = tmp_of[src1[1]]
    body.append("vpblendvb %%xmm%d,%s,%%xmm%d,%%xmm%d" % (tmp_of[mask[1]], hi2, res, res))
    body.append("vpblendvb %%xmm%d,%s,%%xmm%d,%%xmm%d" % (mask[1], lo2, src1[1], dst[1]))
    body.append("vinsertf128 $1,%%xmm%d,%%ymm%d,%%ymm%d" % (res, dst[1], dst[1]))
    return wrap(list(tmp_of.values()), body)


def gen_widen(op, operands, target):
    items = parse(op, operands, target)
    src, dst = items
    if dst[0] != "ymm":
        raise Unsupported("destination is not a ymm register")
    half = WIDEN[op]
    temps = pick_temps({dst[1]} | ({src[1]} if src[0] in ("xmm", "ymm") else set()), 1)
    t = temps[0]
    if src[0] == "xmm":
        # the register form with a full xmm source: the high half starts `half` bytes up
        body = ["vpsrldq $%d,%%xmm%d,%%xmm%d" % (half, src[1], t),
                "%s %%xmm%d,%%xmm%d" % (op, t, t),
                "%s %%xmm%d,%%xmm%d" % (op, src[1], dst[1])]
    elif src[0] == "mem":
        body = ["%s %s,%%xmm%d" % (op, src[1].at(half, "h"), t),
                "%s %s,%%xmm%d" % (op, src[1].at(0, "l"), dst[1])]
    else:
        raise Unsupported("widening source")
    body.append("vinsertf128 $1,%%xmm%d,%%ymm%d,%%ymm%d" % (t, dst[1], dst[1]))
    return wrap(temps, body)


def gen_broadcast(op, operands, target):
    src, dst = parse(op, operands, target)
    if dst[0] not in ("ymm", "xmm"):
        raise Unsupported("broadcast destination")
    wide = dst[0] == "ymm"
    d = dst[1]
    size = op[-1]
    if src[0] == "mem" and size in "dq":
        if size == "d":
            line = "vbroadcastss %s,%%%smm%d" % (src[1].at(0, "l"), "y" if wide else "x", d)
        elif wide:
            line = "vbroadcastsd %s,%%ymm%d" % (src[1].at(0, "l"), d)
        else:
            line = "vmovddup %s,%%xmm%d" % (src[1].at(0, "l"), d)
        return wrap([], [line]) if "(%rsp" in line else [line]
    if src[0] not in ("mem", "xmm"):
        raise Unsupported("broadcast source")
    t = pick_temps({d} | ({src[1]} if src[0] == "xmm" else set()), 1)[0]
    body = []
    if src[0] == "mem":
        ins = "vpinsrb" if size == "b" else "vpinsrw"
        body += ["vpxor %%xmm%d,%%xmm%d,%%xmm%d" % (t, t, t),
                 "%s $0,%s,%%xmm%d,%%xmm%d" % (ins, src[1].at(0, "l"), t, t)]
        base = t
    else:
        base = src[1]
    if size == "d":
        body.append("vpshufd $0,%%xmm%d,%%xmm%d" % (base, t))
    elif size == "q":
        body.append("vpshufd $0x44,%%xmm%d,%%xmm%d" % (base, t))
    elif size == "w":
        body += ["vpshuflw $0,%%xmm%d,%%xmm%d" % (base, t), "vpshufd $0,%%xmm%d,%%xmm%d" % (t, t)]
    else:
        body += ["vpunpcklbw %%xmm%d,%%xmm%d,%%xmm%d" % (base, base, t),
                 "vpshuflw $0,%%xmm%d,%%xmm%d" % (t, t), "vpshufd $0,%%xmm%d,%%xmm%d" % (t, t)]
    if wide:
        body.append("vinsertf128 $1,%%xmm%d,%%ymm%d,%%ymm%d" % (t, t, d))
    else:
        body.append("vmovdqa %%xmm%d,%%xmm%d" % (t, d))
    return wrap([t], body)


def gen_perm(op, operands, target):
    """vpermq / vpermpd with an immediate: pick quadwords across the two 128-bit halves."""
    items = parse(op, operands, target)
    imm, src, dst = items
    if imm[0] != "imm" or dst[0] != "ymm" or src[0] not in ("ymm", "mem"):
        raise Unsupported("permute form")
    value = int(imm[1][1:], 0)
    sel = [(value >> (2 * i)) & 3 for i in range(4)]
    t = pick_temps({dst[1]} | ({src[1]} if src[0] == "ymm" else set()), 3 if src[0] == "ymm" else 4)
    swap, a, b = t[:3]
    body = []
    if src[0] == "mem":
        s = t[3]
        body.append("vmovups %s,%%ymm%d" % (src[1].at(0, "l"), s))
    else:
        s = src[1]
    # swapped = [H0,H1,L0,L1]; lane 0 of the result takes quadwords sel0, sel1; lane 1 takes sel2, sel3.
    body.append("vperm2f128 $1,%%ymm%d,%%ymm%d,%%ymm%d" % (s, s, swap))

    def pick(lane, element):
        q = sel[2 * lane + element]
        from_swap = (q >= 2) if lane == 0 else (q < 2)
        return from_swap, q & 1

    # a supplies element 0 of each lane, b supplies element 1; blend per lane from src or swap
    for reg, element in ((a, 0), (b, 1)):
        f0, _ = pick(0, element)
        f1, _ = pick(1, element)
        # vblendpd takes the second source (the swapped copy) for every set bit; a lane is two qwords
        mask = (3 if f0 else 0) | (12 if f1 else 0)
        body.append("vblendpd $%d,%%ymm%d,%%ymm%d,%%ymm%d" % (mask, swap, s, reg))
    shuf = 0
    for lane in (0, 1):
        for element in (0, 1):
            _, idx = pick(lane, element)
            shuf |= idx << (2 * lane + element)
    body.append("vshufpd $%d,%%ymm%d,%%ymm%d,%%ymm%d" % (shuf, b, a, dst[1]))
    return wrap(t, body)


def gen_movmsk(op, operands, target):
    src, dst = parse(op, operands, target)
    if src[0] != "ymm" or dst[0] != "gpr":
        raise Unsupported("vpmovmskb form")
    reg = dst[1].lstrip("%")
    if reg in ("esp",):
        raise Unsupported("rsp destination")
    d32 = "%" + reg
    scratch64, scratch32 = ("rax", "eax") if reg != "eax" else ("rcx", "ecx")
    t = pick_temps({src[1]}, 1)[0]
    return ["lea -128(%rsp),%rsp", "pushfq", "push %" + scratch64,
            "lea -32(%rsp),%rsp", "vmovups %%ymm%d,0(%%rsp)" % t,
            "vextractf128 $1,%%ymm%d,%%xmm%d" % (src[1], t),
            "vpmovmskb %%xmm%d,%s" % (t, d32),
            "shl $16,%s" % d32,
            "vpmovmskb %%xmm%d,%%%s" % (src[1], scratch32),
            "or %%%s,%s" % (scratch32, d32),
            "vmovups 0(%%rsp),%%ymm%d" % t, "lea 32(%rsp),%rsp",
            "pop %" + scratch64, "popfq", "lea 128(%rsp),%rsp"]


# ---- scalar emulation of the remaining AVX2 forms: spill to the stack, loop over the elements -------------
SCALAR_FRAME = 160
SCALAR_SHIFT = 128 + SCALAR_FRAME  # what an rsp-based memory operand moves by
R32 = {"rax": "eax", "rcx": "ecx", "rdx": "edx", "rsi": "esi", "rdi": "edi", "r8": "r8d", "r9": "r9d",
       "r10": "r10d", "r11": "r11d"}
VARSHIFT = {  # op -> (element bytes, kind)
    "vpsllvd": (4, "shl"), "vpsrlvd": (4, "shr"), "vpsravd": (4, "sar"),
    "vpsllvq": (8, "shl"), "vpsrlvq": (8, "shr"),
}
MASKMOV = {"vpmaskmovd": 4, "vpmaskmovq": 8}
PERM_ELEMENT = frozenset(["vpermd", "vpermps"])


def _regs_used(text):
    return {r for r in R32 if re.search(r"%%%s\b" % r, text)}


def scalar_prologue(saved):
    out = ["lea -128(%rsp),%rsp", "lea -%d(%%rsp),%%rsp" % SCALAR_FRAME]
    for k, reg in enumerate(saved):
        out.append("mov %%%s,%d(%%rsp)" % (reg, 96 + 8 * k))
    out += ["pushfq", "pop %%%s" % saved[0], "mov %%%s,%d(%%rsp)" % (saved[0], 96 + 8 * len(saved))]
    return out


def scalar_epilogue(saved):
    first = saved[0]
    out = ["mov %d(%%rsp),%%%s" % (96 + 8 * len(saved), first), "push %%%s" % first, "popfq"]
    for k, reg in enumerate(saved):
        out.append("mov %d(%%rsp),%%%s" % (96 + 8 * k, reg))
    out.append("lea %d(%%rsp),%%rsp" % SCALAR_SHIFT)
    return out


def _spill(operand, offset, scratch, lines):
    """Copy a ymm register or a 32-byte memory operand to `offset`(%rsp)."""
    kind, value = operand
    if kind == "ymm":
        lines.append("vmovups %%ymm%d,%d(%%rsp)" % (value, offset))
    elif kind == "mem":
        value.frame = SCALAR_SHIFT
        for k in range(4):
            lines.append("mov %s,%%%s" % (value.at(8 * k, "q%d" % k), scratch))
            lines.append("mov %%%s,%d(%%rsp)" % (scratch, offset + 8 * k))
    else:
        raise Unsupported("scalar operand")


def gen_scalar(op, operands, target):
    items = parse(op, operands, target)
    if len(items) != 3 or items[2][0] != "ymm":
        raise Unsupported("scalar form")
    src2, src1, dst = items
    if src1[0] != "ymm":
        raise Unsupported("scalar form")
    mem_text = src2[1].text if src2[0] == "mem" else ""
    taken = _regs_used(mem_text)
    scratch = next((r for r in ("r10", "r11", "r9", "r8") if r not in taken), None)
    if scratch is None:
        raise Unsupported("no scratch register")
    # The prologue parks the flags in saved[0] before the memory operand is read, so saved[0] must be a
    # register the operand does not use: the scratch. rax, rcx and rdx keep their values until the spill.
    saved = [scratch, "rax", "rcx", "rdx"]
    lines = scalar_prologue(saved)
    if op in PERM_ELEMENT:
        idx, data = src1, src2
        _spill(data, 0, scratch, lines)
        _spill(idx, 32, scratch, lines)
        for i in range(8):
            lines += ["mov %d(%%rsp),%%ecx" % (32 + 4 * i), "and $7,%ecx",
                      "mov (%rsp,%rcx,4),%eax", "mov %%eax,%d(%%rsp)" % (64 + 4 * i)]
    else:
        width, kind = VARSHIFT[op]
        data, counts = src1, src2
        _spill(data, 0, scratch, lines)
        _spill(counts, 32, scratch, lines)
        a, c, d, bits = ("eax", "ecx", "edx", 32) if width == 4 else ("rax", "rcx", "rdx", 64)
        mv = "mov"
        for i in range(32 // width):
            lines += ["%s %d(%%rsp),%%%s" % (mv, width * i, a), "%s %d(%%rsp),%%%s" % (mv, 32 + width * i, c)]
            if kind == "sar":
                lines += ["mov $%d,%%%s" % (bits - 1, d), "cmp %%%s,%%%s" % (d, c), "cmova %%%s,%%%s" % (d, c),
                          "sar %%cl,%%%s" % a]
            else:
                lines += ["cmp $%d,%%%s" % (bits, c), "sbb %%%s,%%%s" % (d, d), "%s %%cl,%%%s" % (kind, a),
                          "and %%%s,%%%s" % (d, a)]
            lines.append("mov %%%s,%d(%%rsp)" % (a, 64 + width * i))
    lines.append("vmovups 64(%%rsp),%%ymm%d" % dst[1])
    return lines + scalar_epilogue(saved)


def gen_maskmov(op, operands, target):
    width = MASKMOV[op]
    items = parse(op, operands, target)
    if len(items) != 3:
        raise Unsupported("maskmov form")
    first, mask, last = items
    if mask[0] != "ymm":
        raise Unsupported("maskmov form")
    load = first[0] == "mem" and last[0] == "ymm"
    store = first[0] == "ymm" and last[0] == "mem"
    if not (load or store):
        raise Unsupported("maskmov form")
    mem = first[1] if load else last[1]
    taken = _regs_used(mem.text)
    free = [r for r in ("rax", "rcx", "rdx", "r10", "r11", "r9", "r8", "rsi", "rdi") if r not in taken]
    if len(free) < 2:
        raise Unsupported("no scratch registers")
    saved = free[:2]
    v, m = saved
    names = (R32[v], R32[m]) if width == 4 else (v, m)
    mem.frame = SCALAR_SHIFT
    lines = scalar_prologue(saved)
    lines.append("vmovups %%ymm%d,32(%%rsp)" % mask[1])
    if load:
        for i in range(0, 32, 8):
            lines.append("movq $0,%d(%%rsp)" % (64 + i))
        for i in range(32 // width):
            lines += ["mov %d(%%rsp),%%%s" % (32 + width * i, names[1]),
                      "test %%%s,%%%s" % (names[1], names[1]), "jns 1f",
                      "mov %s,%%%s" % (mem.at(width * i, "m%d" % i), names[0]),
                      "mov %%%s,%d(%%rsp)" % (names[0], 64 + width * i), "1:"]
        lines.append("vmovups 64(%%rsp),%%ymm%d" % last[1])
    else:
        lines.append("vmovups %%ymm%d,0(%%rsp)" % first[1])
        for i in range(32 // width):
            lines += ["mov %d(%%rsp),%%%s" % (32 + width * i, names[1]),
                      "test %%%s,%%%s" % (names[1], names[1]), "jns 1f",
                      "mov %d(%%rsp),%%%s" % (width * i, names[0]),
                      "mov %%%s,%s" % (names[0], mem.at(width * i, "m%d" % i)), "1:"]
    return lines + scalar_epilogue(saved)


def gen_any(op, operands, target=None):
    if op in LANEWISE:
        return gen_lanewise(op, operands, target)
    if op == "vpblendd":
        return gen_blend(op, operands, target)
    if op == "vpblendvb":
        return gen_blendv(op, operands, target)
    if op in WIDEN:
        return gen_widen(op, operands, target)
    if op in BROADCAST:
        return gen_broadcast(op, operands, target)
    if op in ("vpermq", "vpermpd"):
        return gen_perm(op, operands, target)
    if op == "vpmovmskb":
        return gen_movmsk(op, operands, target)
    if op in VARSHIFT or op in PERM_ELEMENT:
        return gen_scalar(op, operands, target)
    if op in MASKMOV:
        return gen_maskmov(op, operands, target)
    raise Unsupported("no AVX2 stub for " + op)
