# ARM64 translator readiness

Scope: the ARM64 translator (`libndk_translation.so`, Berberis) is wired into the image and its
wiring is checked. No ARM64 app bundle ships with the image.

## What is checked

`scripts/boot28-arm64-readiness.py --system-root <system tree>` reuses the fail-closed gate in
`scripts/build-runtime-system-candidate.py`:

* `ro.dalvik.vm.native.bridge=libndk_translation.so`, `ro.dalvik.vm.isa.arm64=x86_64`,
  `ro.berberis.is_2nd_native_bridge=true`, `ro.berberis.version=16.0.0` in the system `build.prop`.
* The guest files exist as regular files with the right ELF machine (x86-64 for the translator and
  runner, AArch64 for the guest runtime and libc) and `libndk_translation.so` exports
  `NativeBridgeItf`.
* The binfmt_misc init script is present.

The ENG candidate builder runs the same gate, so an image that fails it is not produced.

## Status

The image used for the complete ISA audit predates the gate: its system `build.prop` has
`ro.dalvik.vm.native.bridge=0`, so the checker reports it as not ready. The next candidate must
pass the gate. The translator itself has its BMI2 instructions rewritten
(`scripts/boot28_ndk_bmi2_rewrite.py`); its remaining AVX2 instructions run through the kernel
emulator (`CPU-BASELINE.md`).

## On the PS4 (not yet done)

1. `getprop ro.product.cpu.abilist` includes `arm64-v8a`.
2. Install a small ARM64 test app built from source with the NDK; the package manager selects
   `arm64-v8a`.
3. The app runs; the kernel log has no `jaguar_isa: unhandled` line and there is no tombstone from
   the bridge.

Open items for this document are tracked in the register in `PLAN-platform-stability.md` section 7c.
