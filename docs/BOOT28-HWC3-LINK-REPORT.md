# BOOT28 HWC3 Android 17 Link Report

Updated 2026-12-02. This report records a standalone Android HWC3 service link experiment for the PS4 Android 17 integration. It is not a Soong product build, image release, or physical-device result.

## Build result

- Compiled the 51 C++ translation units selected by the recovered `drm_hwcomposer` Android.bp with Android API 37 headers, x86_64 `-march=btver2`, `-fno-rtti`, `-fno-exceptions`, and warnings as errors. All 51 compiled.
- Matched the Android platform libc++ ABI (`std::__1`). An earlier NDK-default object set used `std::__ndk1`; that ABI does not match the recovered Android platform/vendor libraries and is not part of the linked service.
- Built the Android 17 `libdisplay_info` C archive, the platform-ABI `libaidlcommonsupport` archive, and the no-op atom reporter DSO selected for this configuration. The Qualcomm SDM backend and Chromebook desktop atom reporter are not enabled.
- Linked `android.hardware.composer.hwc3-service.drm` with `--no-undefined` against the recovered Android 17 Composer3 V5 AIDL interface and the matching x86_64 system/vendor/runtime libraries. The result is an x86_64 PIE using `/system/bin/linker64`.
- The service ELF hash is `9d7ebf6900eb2618b71abd7b1046d082759108a6fe8ea3cb39c46ca3211d33d4`. The atom reporter ELF hash is `a2283dd020caddbe0bd3df3531b2b49f492d92892838babe51240c203e2d1a5d`.
- The binary's NDK CRT advertises minimum API 35; its service translation units use API 37 headers and link to API 37 interfaces/runtime components. Replace this manual link with the Android product's Soong build before release.

## Dependency and ISA findings

- Recursive `DT_NEEDED` inspection resolved 38 x86_64 ELF objects across the service, reporter, recovered vendor/system partitions, and extracted runtime APEX. No dependency name was unresolved in that closure.
- This is a file-level closure check only. It does not validate Android linker namespaces, VINTF, SELinux, service registration, graphics allocation, scanout, or runtime behavior.
- The service itself was compiled for Jaguar's `btver2` target without AVX2 code generation. Several recovered platform dependencies, including `libbase`, `libui`, Bionic `libc`, and graphics/AIDL libraries, contain AVX2 instructions. The existing Jaguar user-mode ISA emulator handles selected unsupported instructions, but complete coverage and performance for this closure remain to be demonstrated.
- Do not infer gaming readiness from the successful link. Physical PS4 validation must still measure game startup, GPU rendering, input, audio, frame pacing, and sustained performance. See [Gaming Compatibility](GAMING-COMPATIBILITY.md).

## Not yet proven

No PS4 runtime launch, HWC3 registration, KMS presentation, physical HDMI output, app/game launch, or gaming benchmark has been performed with this linked artifact. VINTF and enforcing SELinux validation against the final install layout are still required.
