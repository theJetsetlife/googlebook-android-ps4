# PS4 Android Gaming Compatibility Plan

Gaming is an end-of-build acceptance requirement for the Android 17 PS4 image. A desktop boot or game launch alone does not establish gaming compatibility. The complete path must work on PS4 hardware: Android app/runtime, Jaguar CPU, graphics driver, buffer allocation and presentation, input, and audio.

## Findings from recovered Android 17 components

- The recovered Ruby image is Android 17 / API 37 and x86_64. Its ABI properties advertise ARM64 and configure `libhoudini.so` as the native bridge; `libndk_translation.so` is also present.
- The recovered Ruby `libhoudini.so` contains AVX2 instructions (`vpbroadcastb`). The stock bridge is therefore not a Jaguar-compatible prebuilt. ARM32/ARM64 game support is unproven until a Jaguar-safe bridge is built or another supported translation path is demonstrated.
- The recovered Ruby HWC3 service contains AVX2 instructions as well. It cannot be reused for Jaguar. The PS4 image needs the source-built Jaguar-targeted composer and matching graphics stack.
- Ruby's Intel Vulkan/GLES feature declarations and advertised API levels do not describe the PS4. Only capabilities reported by the actual PS4 Mesa drivers may be exposed or claimed.
- The recovered HWC3 build's 51 selected C++ translation units and the 94 generated Composer3/common/DRM AIDL translation units compiled for Android API 37 x86_64 with `-march=btver2` and warnings as errors. These compile results do not prove that the service links, runs, presents GPU frames, or supports games.
- No game has yet been installed or tested on PS4 hardware. There are no measured PS4 game frame rates or compatibility results yet.
- A standalone API 37 HWC3 service link now succeeds with 51/51 Jaguar-targeted source files, but its recovered system/vendor dependency closure contains AVX2 in several shared libraries. The kernel ISA emulator coverage and resulting gaming performance are not yet verified; see [the HWC3 link report](BOOT28-HWC3-LINK-REPORT.md).

## Compatibility targets

### CPU and ABI

Native x86_64 Android games are the primary target. Audit game native libraries and all image-provided native code for Jaguar-safe instructions; unsupported AVX/AVX2 requirements are incompatible. ARM32/ARM64 packages stay outside the guaranteed support claim until a Jaguar-safe translator is demonstrated end to end.

### Graphics and presentation

Use the PS4 AMDGPU kernel driver and built Mesa stack. Record the actual OpenGL ES and Vulkan versions and extensions exposed by the drivers. For games using an exposed API, verify GPU rendering through RadeonSI or RADV, Minigbm buffer allocation, HWC3 import/present and fences, and display scanout. Software rendering or successful app startup does not pass this gate. Do not publish capabilities copied from the Ruby Intel device profile.

### Android runtime and distribution

Verify package installation, x86_64 linker and library resolution, app startup, permissions, and framework services needed by each test title. Record dependencies on Google Play services, Play licensing or Integrity, DRM, and other proprietary services separately; APK launch does not establish those services work. Record whether each test was sideloaded or installed from a store, and use legally obtained titles.

### Input, audio, and sustained play

Validate the selected PS4 controller connection path, Android gamepad detection, button/stick/trigger mappings, hot-plug and reconnect. Verify game audio, latency and glitches under load, and recovery after suspend/resume where supported. Exercise 1920x1080 at 60 Hz, check frame pacing during actual play, and record sustained frame-time/frame-rate behavior and thermal effects. Do not promise 60 fps for every title.

## End-of-build acceptance run

On PS4 hardware:

1. Install and play at least one legally obtained native x86_64 Android game.
2. Include a GLES game and a Vulkan game when those APIs are actually exposed by the built drivers; record unsupported API paths explicitly.
3. Test an ARM64 game only after a Jaguar-safe native bridge is demonstrated, and report it separately from native x86_64 results.
4. For each title, record package ABI, CPU compatibility evidence, graphics API and renderer, install source, required Android/proprietary services, controller behavior, audio behavior, resolution, sustained frame pacing, and failures.
5. Distinguish app installation, successful launch, GPU-accelerated rendering, and sustained playable performance as separate results.

The build is not gaming-ready until these tests pass. Results must describe tested titles and conditions rather than claim universal Android game compatibility.
