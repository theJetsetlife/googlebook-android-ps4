# jaguar-cpu-probe

Static x86-64 program that reports CPUID identity and feature leaves, XCR0,
the XSAVE layout and address sizes, then executes individual instructions
(as raw bytes) and reports `executed` (with a correctness check where one is
implemented) or `sigill`. Output is JSON lines.

Build with the x86-64 baseline so the probe itself runs on Jaguar:

```fish
cc -O2 -static -march=x86-64 -Wall -Wextra -o jaguar-cpu-probe tools/jaguar-cpu-probe/jaguar-cpu-probe.c
```

Uses:

- **PS4 under the build-17 recovery kernel:** copy it over SSH and run it. Commit
  the output under `docs/BOOT28/validation/cpuid/` (for example
  `ps4-slim-baikal.jsonl`). This is the physical evidence the strict QEMU
  profile and the ISA audit profile still need for AES, PCLMULQDQ and RDRAND.
- **Android guest:** `adb push jaguar-cpu-probe /data/local/tmp/` and run it.
  With the BOOT28 kernel and `jaguar_isa=1` on a family 0x16 CPU, AVX2/BMI2
  entries should report `executed` and `correct` with a high
  `median_tsc_cycles` (trap and emulate) instead of `sigill`.
- **Bare QEMU check:** pack it as `/init` with `/dev/console` in an initramfs
  and boot any x86-64 kernel with `console=ttyS0 panic=-1`.

On real hardware, `median_tsc_cycles` separates native execution (tens of
cycles) from kernel emulation (thousands). Under TCG the cycle counts are not
meaningful.
