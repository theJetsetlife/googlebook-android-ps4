#!/usr/bin/env python3
"""Build AOSP's zlib (external/zlib) as a Jaguar-compatible /system/lib64/libz.so.

Ruby's libz.so was compiled for a CPU with AVX-VNNI. zlib's Adler-32 routine is
written with SSSE3 intrinsics and runs only after a CPUID test for SSSE3, which
Jaguar passes, but Ruby's compiler fused those intrinsics into AVX-VNNI
`vpdpwssd` instructions. On Jaguar each one traps into the kernel's instruction
emulator. Decoding the default wallpaper PNG then took minutes inside
`adler32_simd_` while holding WallpaperManagerService's lock, and the
system_server watchdog killed the process (strict Jaguar QEMU TCG, candidate
024q-virgl-003).

This script compiles the same sources with the same definitions as
external/zlib/Android.bp (x86_64 device variant) using the NDK for API 37 and
-march=btver2, then checks the result:

* SONAME, DT_NEEDED and the exported dynamic symbols match the reference
  (Ruby's) libz.so, so every consumer resolves exactly as before;
* no instruction outside the Jaguar set appears in the code (checked with the
  NDK's llvm-objdump for 256-bit registers, AVX2, FMA, BMI, AVX-VNNI,
  AVX-512, SHA and similar mnemonics).

    build-jaguar-libz.py --zlib-src AOSP/external/zlib --ndk NDK_r30 \
        --reference ruby/system/lib64/libz.so --output OUT_DIR

The output directory receives libz.so and libz-build.json (inputs, flags,
hashes and check results). The build is deterministic for a given NDK.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys

API = 37

# external/zlib/Android.bp: cflags_shared + cflags_x86 + cflags_lp64 and the
# linux_glibc/android X86_NOT_WINDOWS definition.
CFLAGS = [
    "-DHAVE_HIDDEN", "-DZLIB_CONST", "-DCHROMIUM_ZLIB_NO_CASTAGNOLI",
    "-O3", "-Wall", "-Werror", "-Wno-deprecated-non-prototype", "-Wno-unused",
    "-Wno-unused-parameter",
    "-DADLER32_SIMD_SSSE3", "-DCRC32_SIMD_SSE42_PCLMUL",
    "-DDEFLATE_CHUNK_WRITE_64LE", "-DINFLATE_CHUNK_READ_64LE",
    "-DX86_NOT_WINDOWS",
]

SOURCES = [
    "adler32.c", "adler32_simd.c", "compress.c", "cpu_features.c", "crc32.c",
    "crc32_simd.c", "crc_folding.c", "deflate.c", "gzclose.c", "gzlib.c",
    "gzread.c", "gzwrite.c", "infback.c", "inffast.c", "inflate.c",
    "inftrees.c", "trees.c", "uncompr.c", "zutil.c",
]

# Mnemonics Jaguar (family 16h, btver2) does not implement. Jaguar has SSE4.2,
# PCLMUL, AES, AVX (128- and 256-bit floating point), F16C, MOVBE, BMI1 and
# LZCNT; it lacks AVX2, FMA, BMI2, AVX-VNNI, AVX-512 and SHA.
FORBIDDEN = re.compile(
    r"\b(vpdpb|vpdpw|vfmadd|vfmsub|vfnmadd|vfnmsub|vpermq|vpermd|vperm2i128|"
    r"vinserti128|vextracti128|vpbroadcast[bwdq]|vpgather|vgather|vpmaskmov|"
    r"vpsllv|vpsrlv|vpsrav|vpblendd|sha1|sha256|pdep|pext|bzhi|mulx|rorx|"
    r"sarx|shlx|shrx|adcx|adox)\w*")
ZMM_OR_MASK = re.compile(r"%zmm|%k[0-7]\b")
# 256-bit integer operations need AVX2; Jaguar's AVX covers 256-bit only for
# floating point. Any ymm use is reported and must be a floating-point op.
YMM = re.compile(r"%ymm")
YMM_FP_OK = re.compile(r"^\s*v(movap|movup|add|sub|mul|div|and|or|xor|max|min|"
                       r"sqrt|blend|shuf|unpck|perm2f128|insertf128|extractf128|"
                       r"broadcastss|broadcastsd|broadcastf128|cvt|round|cmp|"
                       r"hadd|hsub|dp|movntp|zeroupper|zeroall|test)")


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(cmd, **kw):
    return subprocess.run([str(c) for c in cmd], check=True, text=True,
                          capture_output=True, **kw).stdout


def dynamic_info(readelf: Path, nm: Path, lib: Path) -> dict:
    dyn = run([readelf, "-d", lib])
    needed = re.findall(r"\(NEEDED\)\s+Shared library: \[([^\]]+)\]", dyn)
    soname = re.findall(r"\(SONAME\)\s+Library soname: \[([^\]]+)\]", dyn)
    exports = sorted(line.split()[-1] for line in
                     run([nm, "-D", "--defined-only", lib]).splitlines()
                     if line.strip())
    return {"soname": soname[0] if soname else None, "needed": needed,
            "exports": exports}


def isa_check(objdump: Path, lib: Path) -> dict:
    text = run([objdump, "-d", "--no-show-raw-insn", lib])
    bad = []
    for line in text.splitlines():
        parts = line.split("\t", 1)
        if len(parts) != 2:
            continue
        insn = parts[1].strip()
        if (FORBIDDEN.search(insn) or ZMM_OR_MASK.search(insn)
                or (YMM.search(insn) and not YMM_FP_OK.match(insn))):
            bad.append(line.strip())
    return {"non_jaguar_instructions": len(bad), "examples": bad[:20]}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--zlib-src", type=Path, required=True,
                        help="AOSP external/zlib checkout")
    parser.add_argument("--ndk", type=Path, required=True, help="Android NDK r30 root")
    parser.add_argument("--reference", type=Path, required=True,
                        help="the libz.so being replaced (Ruby /system/lib64/libz.so)")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    src = args.zlib_src.resolve(strict=True)
    bin_dir = args.ndk.resolve(strict=True) / "toolchains/llvm/prebuilt/linux-x86_64/bin"
    clang = bin_dir / "clang"
    tools = {name: bin_dir / f"llvm-{name}" for name in ("readelf", "nm", "objdump")}
    for tool in [clang, *tools.values()]:
        if not tool.is_file():
            raise SystemExit(f"Missing NDK tool: {tool}")
    out = args.output.resolve()
    if out.exists():
        raise SystemExit(f"Refusing to overwrite existing output: {out}")
    obj_dir = out / "obj"
    obj_dir.mkdir(parents=True)

    target = [f"--target=x86_64-linux-android{API}", "-march=btver2", "-fPIC",
              f"-ffile-prefix-map={src}=external/zlib", "-I", str(src)]
    objects = []
    for name in SOURCES:
        obj = obj_dir / (Path(name).stem + ".o")
        run([clang, *target, *CFLAGS, "-c", src / name, "-o", obj])
        objects.append(obj)
    lib = out / "libz.so"
    run([clang, *target, "-shared", "-nostdlib++", "-Wl,-soname,libz.so",
         "-Wl,-z,now", "-Wl,--build-id=sha1", "-Wl,--hash-style=gnu",
         "-o", lib, *objects, "-lm", "-ldl"])
    shutil.rmtree(obj_dir)

    reference = dynamic_info(tools["readelf"], tools["nm"], args.reference)
    built = dynamic_info(tools["readelf"], tools["nm"], lib)
    # __llvm_* symbols are compiler markers (for example the flow-sensitive
    # discriminator variable of profile-guided builds), not zlib API.
    missing = sorted(name for name in set(reference["exports"]) - set(built["exports"])
                     if not name.startswith("__llvm_"))
    extra = sorted(set(built["exports"]) - set(reference["exports"]))
    isa = isa_check(tools["objdump"], lib)
    reference_isa = isa_check(tools["objdump"], args.reference)

    problems = []
    if built["soname"] != reference["soname"]:
        problems.append(f"SONAME {built['soname']} != {reference['soname']}")
    if sorted(built["needed"]) != sorted(reference["needed"]):
        problems.append(f"DT_NEEDED {built['needed']} != {reference['needed']}")
    if missing:
        problems.append(f"missing exports: {missing}")
    if isa["non_jaguar_instructions"]:
        problems.append(f"{isa['non_jaguar_instructions']} non-Jaguar instructions")

    ndk_props = (args.ndk / "source.properties").read_text()
    revision = run(["git", "-C", src, "rev-parse", "HEAD"]).strip() \
        if (src / ".git").exists() else None
    report = {
        "format": "BOOT28-jaguar-libz",
        "zlib_source_revision": revision,
        "ndk_revision": re.search(r"Pkg.Revision\s*=\s*(\S+)", ndk_props).group(1),
        "target": target[:2], "cflags": CFLAGS, "sources": SOURCES,
        "libz_sha256": sha256(lib),
        "reference_sha256": sha256(args.reference),
        "soname": built["soname"], "needed": built["needed"],
        "exports": len(built["exports"]), "extra_exports": extra,
        "isa": isa,
        "reference_non_jaguar_instructions": reference_isa["non_jaguar_instructions"],
        "reference_examples": reference_isa["examples"][:5],
        "problems": problems,
        "install": {"path": "/system/lib64/libz.so", "uid": 0, "gid": 0,
                    "mode": "0644", "selinux_label": "u:object_r:system_lib_file:s0"},
    }
    (out / "libz-build.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({k: report[k] for k in ("libz_sha256", "exports", "extra_exports",
                                             "problems")}, indent=2))
    print(f"reference: {reference_isa['non_jaguar_instructions']} non-Jaguar instructions; "
          f"built: {isa['non_jaguar_instructions']}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
