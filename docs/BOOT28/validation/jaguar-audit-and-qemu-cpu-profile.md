# Jaguar ISA audit corrections and strict QEMU CPU profile

Test branch `boot28-test-jaguar-audit-qemu`, based on `experimental` at
`f00e31a`. Host-side and QEMU evidence only; nothing here was run on a PS4, and
no candidate image was built, changed or booted.

## 1. ISA audit classification errors (scripts/boot28-isa-audit.py)

**Observed.** `feature_for()` mapped every `vaesenc`/`vaesdec`/`vaesimc`/
`vaeskeygenassist` to VAES and every `vpclmulqdq` to VPCLMULQDQ by mnemonic,
whatever the vector width.

**Cause.** The VEX.128 forms are the AVX encodings of AES-NI and PCLMULQDQ and
require AES (or PCLMULQDQ) plus AVX. The VAES and VPCLMULQDQ CPUID features
cover only the VEX.256 and EVEX forms. `clang -O2 -march=btver2` compiles
`_mm_aesenc_si128` to `c4 e2 79 dc` (`vaesenc xmm`) and `_mm_clmulepi64_si128` to
`c4 e3 79 44` (`vpclmulqdq xmm`); that is normal AVX lowering, not a compiler
defect. Capstone 5.0 tags the VEX.128 forms with `avx`+`aes` / `avx`+`pclmul`
and the wider forms with no group.

A sweep of extension instructions through the classifier found further gaps.
Capstone 5.0 gives these no feature group and the script had no mnemonic rule,
so each was reported **compatible**:

| Instruction class | Jaguar | Previously reported |
|---|---|---|
| FMA3 (`vfmadd231ps` and all 132/213/231 forms) | unsupported | compatible |
| XOP (`vpcmov`, `vprot*`, ...) | unsupported | compatible |
| RDRAND | not in LLVM btver2; PS4 unverified | compatible |
| CLFLUSHOPT, CLWB, RDPID | unsupported | compatible |

The default profile also listed RDRAND as supported.

**Change.** VEX.128 AES/CLMUL forms are classified as AES/PCLMUL + AVX; VEX.256
and EVEX forms remain VAES/VPCLMULQDQ. FMA3, XOP, RDRAND, CLFLUSHOPT, CLWB and
RDPID are detected. RDRAND moves to `unknown` (with AES and PCLMUL) until PS4
CPUID evidence exists. `SCHEMA` is 11, so cached decode results from schema 10
are not reused.

**Verification.** `tests/isa-audit/test_feature_classification.py`: 28/28 pass
with the change; 15/28 pass on the original script (all FMA3, XOP, RDRAND,
CLFLUSHOPT, CLWB, RDPID and VEX.128 AES/CLMUL cases fail). An end-to-end audit
of a `-march=btver2` shared library reports its intrinsics as AES/PCLMUL
(unverified), and of a test library reports `vaesenc ymm` as VAES, `vfmadd231ps`
as FMA3 and `rdrand` as RDRAND.

**Consequences for existing records (not changed on this branch).**
- Patches 0008, 0009 and 0010 replace VEX.128 AES/CLMUL encodings with legacy
  SSE encodings. Both encodings have the same CPU requirement on Jaguar (AES or
  PCLMULQDQ, with AVX present). The patches are functionally harmless; 0009 also
  switches Abseil to its slower portable hash. Their stated reason no longer
  holds; they are not reverted here.
- VAES/VPCLMULQDQ counts in the committed classification JSON (for example the
  80 VAES sites in liblzma) include VEX.128 sites. Re-run the audit with schema
  11 to obtain corrected counts.
- Previously committed reports could not have flagged FMA3, XOP, CLFLUSHOPT,
  CLWB or RDPID in Ruby binaries. Re-scan the boot-critical set; FMA3 is only
  partially covered by the kernel emulator (finite inputs, see BOOT22 notes).

## 2. QEMU CPU fidelity

**Observed.** `run-boot28-qemu-probe.py` used `-cpu max` minus ten features.
`query-cpu-model-expansion` (QEMU 8.2.2, TCG) shows that model still exposes,
among others: RDRAND, RDSEED, FSGSBASE, CLFLUSHOPT, CLWB, RDPID, ERMS, FSRM,
SMEP, SMAP, PKU, LA57, UMIP, MPX, 3DNow!/3DNowExt and the hypervisor bit.

**Change.** `scripts/qemu/jaguar-cpu-profiles.json` defines a CPU built up from
`qemu64` with an explicit Jaguar feature list and a `must_be_absent` list.
`run-boot28-qemu-probe.py` gains `--profile`:

- `legacy-max` (default): the original command, byte-for-byte (checked with
  `--dry-run`).
- `jaguar-strict`: TCG only, strict CPU, 8 cores, 1 socket, no SMT.
- `fast`: KVM with the host CPU when `/dev/kvm` is usable (explicitly not
  Jaguar-faithful), otherwise TCG with the strict CPU.

Diagnostics for any profile: `--qmp` (UNIX socket in the run directory),
`--gdb PORT` (127.0.0.1), `--adb-port PORT` (restricted user networking; only
127.0.0.1:PORT -> guest 5555 is reachable and the guest has no other network),
`--virtio-gpu`, `--qemu-module-dir`, `--dry-run`. `invocation.json` records the
profile, accelerator, CPU string and whether the run is Jaguar-faithful.

Guest adbd must listen on TCP 5555 for `--adb-port` to be useful; that is a
property of the development image, not of this harness.

**Verification.** `tools/jaguar-cpu-probe` was booted as `/init` under an Ubuntu
6.8.0-151 kernel (vmlinuz SHA-256 `fc6f2a37...53be`) on QEMU 8.2.2
`q35,accel=tcg`, 8 vCPUs, with each CPU. Raw output:
`cpuid/qemu-8.2.2-tcg-system-strict.jsonl` and `...-max.jsonl`.

| Value | Strict profile | Current `max` profile | PS4 Slim (handoff report) |
|---|---|---|---|
| Family / model | 0x16 / 0 | 0x16 / 0 | 0x16 |
| XCR0 | 0x7 | 0x21f | 0x7 |
| XSAVE area (0xD.0 EBX) | 832 | 2696 | 832 |
| YMM offset / size (0xD.2) | 576 / 256 | 576 / 256 | 576 / 256 |
| Physical / virtual bits | 40 / 48 | 40 / 57 | 40 / 48 |
| AVX ymm, VEX.128 AES, VEX.128 CLMUL, F16C, BMI1, MOVBE, POPCNT | execute | execute | — |
| AVX2, BMI2, FMA3, SHA, VAES ymm, VPCLMULQDQ ymm, GFNI, ADX | SIGILL | SIGILL | — |
| RDRAND, RDSEED, CLFLUSHOPT, RDFSBASE | SIGILL | **execute** | — |
| RDPID | executes (TCG quirk) | executes | — |

TCG delivers #UD for instructions whose CPUID feature is absent (it does not
just hide the bit), so the strict profile exercises the kernel ISA emulator
path. Two QEMU 8.2.2 TCG limitations: RDPID executes with the feature absent,
and the XOP test byte sequence raises SIGSEGV instead of SIGILL. Re-check both
on the operator's QEMU 11.1.3.

The PS4 Slim column is the report quoted in the operator handoff, not a dump
recorded in this repository. The strict profile's AES and PCLMULQDQ remain
unverified for the PS4 until `tools/jaguar-cpu-probe` output from each console
is recorded under `cpuid/`.

## 3. OpenCV camera-provider failure

Under both profiles, CPUID reports AVX and OSXSAVE, XCR0 enables YMM state, and
a 256-bit AVX instruction executes with the correct result. An OpenCV baseline
of AVX alone therefore should be satisfied in this QEMU configuration. This
makes it likely that Ruby's `libcros_ml_core_internal.so` was built with a
baseline including AVX2 and/or FMA3, in which case its rejection on a Jaguar
CPU model is correct. Not yet verified: run
`strings libcros_ml_core_internal.so | grep -i -A3 baseline` on the extracted
library, and run `jaguar-cpu-probe` inside the Android guest to confirm the
values under the BOOT28 kernel.

## Not established

No Android candidate was booted with the new profiles. No PS4 hardware was
used. The kernel ISA emulator's behaviour under the strict profile still needs
a BOOT28-kernel guest run (`jaguar_isa=1`, family 0x16): there, AVX2/BMI2
probe entries should report `executed`/`correct` with high cycle counts instead
of `sigill`.
