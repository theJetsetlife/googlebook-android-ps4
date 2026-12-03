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

REA/Ghidra analysis of the containing function is running separately; no
function behavior is inferred from the pending analysis. The original binary
and service remain preserved.
