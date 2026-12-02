# BOOT28 Minigbm consumer rebuild for Jaguar

Date: 2026-12-02

## Build result

Recovered Minigbm sources and Android 17 interface definitions were used to
rebuild the two stock vendor consumers that contained Jaguar-incompatible
AVX2 instructions. The Android 17 source checkout was read at the operator's
specified path `/run/media/majorxghost/276eaec5-e001-40ca-a909-7eab06b48e7b1/android17/`; generated files and build outputs remain on healthy NVMe at
`/home/majorxghost/BOOT28-work`.

- `mapper.minigbm.so`: built for x86_64 Android API 37; SHA-256
  `d9bec9cd7f4bac131bee396134fc34fe54aac252f767327f6bc3418c0f633a54`.
- `gralloc.minigbm.so`: built for x86_64 Android API 37; SHA-256
  `ecaa1608f41b80c6b7f6e6f542b6dff931f1c00313776d412952ba3b03d1ac64`.
- Compiler baseline: `-march=btver2 -mno-avx2 -mno-fma -mno-bmi -mno-bmi2
  -mno-adx -mno-sha`.
- `mapper.minigbm.so` disassembly contains 12 YMM moves (`vmovups`) and zero
  AVX2-family or BMI instructions. `gralloc.minigbm.so` has no YMM/ZMM, AVX2,
  or BMI instructions.
- All 18 and 14 `DT_NEEDED` libraries, respectively, are present in the
  recovered Android system/vendor/APEX runtime files. The linker used
  `--no-undefined`; Android platform libc++ provides the sized/aligned
  allocation operators introduced by the target compiler.
- The rebuilt consumer DSOs are staged only in the candidate vendor overlay;
  the recovered Ruby base files are unchanged.

The final link target is Android API 37, matching the compilation target. The two rebuilt DSOs had 10/3 fewer and 17/7 more dynamic imports than the Ruby stock mapper/gralloc DSOs respectively; added imports are Android libc/libc++/libhidlbase ABI symbols.

The build used generated HIDL `android.hidl.manager@1.0` headers to satisfy
Android 17's mapper interface includes. Source warnings were limited to
`offsetof` on the legacy gralloc handle and C++ designated-initializer order.

## Remaining acceptance gates

This proves a source build, dependency-name availability, and static ISA
compatibility for these two modules. It does not prove that the PS4 loader
accepts the DSOs, that Minigbm allocations work with the DRM driver, that the
whole graphics stack reaches a hardware-accelerated desktop, or that games
run. Validate those on hardware before calling the build gaming-ready.
