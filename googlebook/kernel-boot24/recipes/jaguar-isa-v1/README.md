# GB01 Jaguar ISA v1

Experimental system-wide **64-bit userspace** #UD fallback for AMD family 16h with AVX and XSAVE. Opt-in via `jaguar_isa=1`. The upstream GPL-2.0 implementation is retrieved at commit 59c7c309ed28dd03a4a1aa3947645f4ef2891cb7 from linuxkid473/gbos-x86, with Git blob digest checks. No CPUID spoofing. No changes to verified Android partitions, loader, or storage firmware.

Local additions: BMI1/2 arithmetic and shifts, packed AVX2 arithmetic and logic, selected broadcasts, integer lane extract/insert/permute, mask extraction, dword variable shifts. Register-form VEXTRACTI128 matches J7 fault bytes c4 e3 7d 39 c0 01. Upstream includes SHA, GFNI, VNNI, ADX, VAES, VPCLMULQDQ and IFMA. Not full AVX2 or x86-64-v3 support: gathers, masked memory operations, many packed forms, FMA and silent TZCNT fallback remain outside v1. No AVX-512, EVEX or kernel-mode emulation. Software crypto timing and exact exception/fault semantics require review before production use.

`install.py` checks source anchors, backs up originals and writes a source integration. It requires the configured 6.18 source tree and network access to pinned upstream files (or a populated `upstream` cache). `--check-only` does not edit kernel source. The local pure operation test passed 114688 native comparisons on an AVX2/BMI2 host; the kernel glue and upstream emulation have not been compiled or tested here on ACK 6.18.21. Preserve the #17 image and J7 set as rollback. `prepare-boot.py` makes a distinct boot set with J7 initramfs and the new kernel.

Host arithmetic test: `gcc -O2 -Wall -Wextra -Werror -mavx2 -mbmi2 test_ops.c -o test_ops` then `./test_ops` (AVX2/BMI2 host only).
