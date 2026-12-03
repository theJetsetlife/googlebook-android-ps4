# Desktop configuration SIGILL dispatch regression

Candidate 010's proprietary `desktop_init_dev_config` SHA-256 is
`26b63e2a30bfa0eda4a639a53f5eb8a545ea6ac76e6ea346f5e3c09fb18bdeb5`.
LLVM disassembly at ELF virtual address `0x27902` identifies bytes
`c4 e3 fd 01 c0 c4`: `vpermpd ymm0, ymm0, 0xc4`.

The existing Jaguar v3 `jaguar_more.h` dispatch accepts map 3, prefix 66,
W=1, L=1, reserved vvvv, opcode 01 and an immediate. Its `jag_imm3`
implementation permutes four 64-bit lanes. The exact crashing encoding is
now exercised by `test_dispatch.c`, comparing 512 inputs with native AVX2,
including source/destination aliasing, preservation of other vector registers
and EFLAGS, and advancement from `0x27902` to `0x27908`.

Validation: `gcc -O2 -mavx2 -mbmi2 test_dispatch.c -o /tmp/boot28-test-dispatch-desktop-001`
followed by that executable passes 3,586 dispatch/register/memory tests.
This harness supplies a mock decoder, FPU state and user-access implementation.
It does not validate actual Linux instruction decoding or #UD handling.

Candidate 010's serial log reports `jaguar_isa=1` and the emulator request at
boot, yet this instruction faults. The next necessary investigation is the
compiled kernel's decode, eligibility and exception dispatch path. Adding a
duplicate arithmetic implementation would not address that evidence.

REA/Ghidra analysis completed with parent Evidence ID
`ev_782c719c6807b5af7a4652629a3707710861bc39ba84a5c1e426ac4b7e475d38`.
Ghidra loads this ELF at base `0x100000`; the crash address is `0x127902`
in that analysis coordinate system. The complete local bundle is
`android17-generated/desktop-init-rea-crash-function-003.json`.
Its decompilation remains to be reviewed; static analysis does not establish
runtime behavior. The original binary and service remain preserved.

## QEMU family mismatch found

The candidate 010 invocation uses `family=16`, and its serial log explicitly
reports family `0x10`. The kernel source snapshot's
`arch/x86/kernel/fpu/isa_emu.c:368` requires AMD family `0x16` before decoding.
The emulator request message only acknowledges the boot parameter; it does
not prove eligibility or successful emulation. The QEMU harness now uses
decimal family 22 and model 0. It also disables BMI2 and FMA, which the
previous `max` profile left exposed for this compatibility test.

A fresh candidate 010 overlay test was run at
`/tmp/boot28-qemu-probe-candidate-010-family22` with the existing image,
kernel and probe initramfs. No repack was required. QEMU exited with status 0
before emitting any serial output; this is not a successful boot. The revised
CPU profile needs early reset/firmware diagnosis before it supplies runtime
evidence. The known crash cannot yet be attributed to missing VPERMPD semantics.
The synthetic CPU profile remains a test approximation, not physical PS4
CPUID or XSTATE validation.

The first revised probe also disabled BMI1. QEMU instruction and exception
traces identify an early CPL0 `BEXTR` at physical PC `0x04cd628f`, followed
by #GP, #DF and a triple fault. The saved head64 compiler command includes
`-march=btver2`; Clang defines `__BMI__` for that target. LLVM's
[Jaguar feature definition](https://llvm.googlesource.com/llvm-project/+/a87d8e944257812ed537115c58e39dbaeb7b2cc1/llvm/lib/Target/X86/X86.td)
includes BMI1. Therefore disabling BMI1 was an overly restrictive test
configuration, not evidence of a kernel compiler defect. BMI1 is restored;
BMI2 and FMA remain disabled. A fresh overlay probe is running at
`/tmp/boot28-qemu-probe-candidate-010-family22-bmi1`. Physical PS4 CPUID must
still corroborate the compiler profile before hardware acceptance.
