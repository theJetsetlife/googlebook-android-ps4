# BOOT28 Mesa 26.3.1 provenance

## Result status

The local Mesa 26.3.1 source archive and the two PS4 patches used by the recorded builds are identified and preserved in this repository. The historical API 35 build compiled and installed RadeonSI, RADV, EGL/GLES, Mesa GBM, and DRI GBM, then stopped in its integrated graphics staging step with `Missing or ambiguous Android RADV HAL`. A separate Android API 37 build using verified NDK r30 has now completed all 1,589 Ninja actions and produced a normalized, hash-recorded graphics candidate on the project HDD.

These are compiled and installed Android x86_64 host artifacts. They are not QEMU runtime results or PS4 hardware results. No successful Android Vulkan registration, Liverpool rendering, HDMI presentation, Ruby desktop session, or frame-rate measurement is established by these artifacts.

## Upstream source

The source is the official Mesa 26.3.1 release archive from [`archive.mesa3d.org`](https://archive.mesa3d.org/mesa-26.3.1.tar.xz). Its SHA-256 and SHA-512 match the checksums in the [Mesa 26.3.1 release notes](https://docs.mesa3d.org/relnotes/26.3.1.html):

| Input | Value |
|---|---|
| Upstream repository | `https://gitlab.freedesktop.org/mesa/mesa.git` |
| Release tag | `mesa-26.3.1` |
| Annotated tag object | `ba2f95e9c2f0973096cbe5c241e234e101b97922` |
| Peeled source commit | [`fec8830e9c94b1d67f3d8469467d5529fb2978cd`](https://gitlab.freedesktop.org/mesa/mesa/-/commit/fec8830e9c94b1d67f3d8469467d5529fb2978cd) |
| Archive size | 91,661,844 bytes |
| Archive SHA-256 | `4e4e438eac7b840a9383988cbb7c08dad8041da544b9319fc26d319fa7348961` |
| Archive SHA-512 | `9d56fe98a0b3199f671363c1e3c195eaf5a7465cff6b4fddf6663ca2272537f950b666c466468f5e94318d660f6ef503c4e523feda42c0d1ef89b31392a26272` |

The recorded extracted source did not contain Git metadata. A read-only content comparison against the verified release tarball found all 12,911 upstream regular files, no missing files, matching targets for all 13 upstream symlinks, and exactly 12 regular source files changed by the logged PS4 patches. The other 23 local regular-file extras were generated Python bytecode. No other source-tree content differences were found.

## PS4 patch snapshots

These are byte-for-byte copies of the two patches applied by the recorded build log. Their hashes are recorded in [`mesa/26.3.1/SHA256SUMS`](../../mesa/26.3.1/SHA256SUMS).

| Patch | SHA-256 | Source files changed |
|---|---|---:|
| [`ps4-mesa-gpu.patch`](../../mesa/26.3.1/ps4-mesa-gpu.patch) | `cf8acb3d9fd32a845e0fc48a488ebd0f152cef882ee4b06223c2c68baf88d671` | 5 |
| [`ps4-vertex-fetch.patch`](../../mesa/26.3.1/ps4-vertex-fetch.patch) | `6a74f04c55a2b325a6f2f6f125d4cf85d8702f164fc7d3a03e08360c19991df2` | 8 |

The union touches 12 files because `src/amd/common/ac_gpu_info.c` appears in both patches:

- `src/amd/addrlib/src/amdgpu_asic_addr.h`
- `src/amd/common/ac_gpu_info.c`
- `src/amd/common/ac_gpu_info.h`
- `src/amd/common/ac_shader_util.c`
- `src/amd/common/ac_shader_util.h`
- `src/amd/common/amd_family.c`
- `src/amd/common/amd_family.h`
- `src/amd/compiler/aco_ir.cpp`
- `src/amd/compiler/aco_ir.h`
- `src/amd/compiler/instruction_selection/aco_select_nir_intrinsics.cpp`
- `src/amd/llvm/ac_llvm_build.c`
- `src/gallium/winsys/radeon/drm/radeon_surface.c`

The source snapshots under `mesa/experimental/` are patch inputs, not byte-identical copies of the applied patches. The existing portable builder pins those source blobs and applies its documented Mesa 26.3.1 filtering/rebase procedure. The snapshots above preserve the exact patch bytes from the successful compile log for audit and comparison.

## Recorded build configuration

The evidence is the host-local `GB01/desktop25/build-graphics.log` and its `mesa-build` and `mesa-install` directories. Those large build outputs and logs are not committed.

| Setting | Recorded value |
|---|---|
| Target | Android x86_64, NDK target `x86_64-linux-android35` |
| NDK | r28c, revision `28.2.13676358`; archive SHA-256 `dfb20d396df28ca02a8c708314b814a4d961dc9074f9a161932746f815aa552f` |
| NDK Clang / LLD | Clang 19.0.1 / LLD 19.0.1; LLVM source revision `97a699bf4812a18fb657c2779f5296a4ab2694d2` |
| CPU target | `btver2` (Jaguar) |
| C and C++ CPU flags | `-march=btver2 -mno-avx2 -mno-fma -mno-bmi -mno-bmi2 -mno-adx -mno-sha` |
| Meson | 1.12.1 |
| Python | 3.14.10 |
| Python build packages | Mako 1.4.3, MarkupSafe 3.0.4, PyYAML 6.0.4, PLY 3.11, packaging 26.4 |
| Target libdrm | 2.4.133; source archive SHA-256 `fc68f9d0ba2ea63c9432a299e14fea09fad7a8a66e8039fcd7802ca59f77b4f5` |
| Build concurrency | Ninja `-j2` |
| Mesa version | 26.3.1 |
| Build type | `release`, `b_ndebug=true` |
| Gallium drivers | `radeonsi,softpipe` |
| Vulkan drivers | `amd` (RADV) |
| LLVM for Mesa drivers | Disabled: `llvm=disabled`, `amd-use-llvm=false` |
| Platforms and Android stubs | `platforms=android`, `android-stub=true`, `android-strict=true`, `android-libbacktrace=disabled` |
| EGL/GLES/GBM | EGL, GLES1, GLES2, and GBM enabled; EGL/GLES suffix `_mesa` |
| Disabled options | GLX, VA, codecs, XML config, expat, zstd, valgrind, libunwind, lm-sensors, tests, and Meson tools |

The compiler target is Jaguar-aware, but the flags also disable BMI1 through `-mno-bmi`. This is more conservative than the PS4 CPU feature inventory and should be reviewed before treating the compiler profile as the final performance profile. The flags do explicitly exclude AVX2, FMA3, BMI2, ADX, and SHA extensions.

**The recorded historical build targets Android API 35. BOOT28 targets Android 17/API 37.** A separate API 37 build profile now uses NDK r30; its output will be tracked separately from the API 35 artifacts below.

## API 37 build profile

The historical API 35 build uses NDK r28c (`28.2.13676358`). A separate API 37 mode uses stable NDK r30 (`30.0.16248370`). The [official NDK r30 release notes](https://github.com/android/ndk/releases/tag/r30) state that the maximum sysroot API was upgraded to 37; the [Android NDK downloads page](https://developer.android.com/ndk/downloads) publishes the Linux archive size and SHA-1.

The r30 archive installed on the project HDD is 738,633,529 bytes, SHA-1 `5107f898313790e449e87eee2183d9a20602dee9`, SHA-256 `753611f410d002cfcd3f3dc2ef49aad532089d3180b436c060a90bf0fcb64df2`. Its `source.properties` identifies revision `30.0.16248370`; its metadata advertises max API 37; the x86_64 API 37 compiler wrappers and sysroot directory are present. The observed compiler is Clang 21.0.0, LLVM revision `9f872551d3c681d06fd303b36f16ed5c274735eb`.

The pinned builder accepts an explicit `--api-level 37 --ndk <r30-path>` pair. API 35 remains the default. API 37 uses a separate `portable-v1-api37/native` build directory and a distinct `candidate-api37` output, so it does not reuse or replace the historical API 35 result. The dedicated wrapper is [`scripts/build-boot28-mesa-api37.sh`](../../scripts/build-boot28-mesa-api37.sh); it verifies the NDK archive hashes, r30 revision, API 37 metadata, wrapper, sysroot, and patch snapshots before starting.

The API 37 build completed successfully with exit code 0 and 1,589/1,589 Ninja actions using two jobs. On the current host, the workspace is `$BOOT28_BUILD_ROOT/builds/mesa-api37`, the normalized candidate is `$BOOT28_BUILD_ROOT/candidates/mesa-api37`, and the build log is `$BOOT28_BUILD_ROOT/reports/mesa-api37-build.log`. `BOOT28_BUILD_ROOT` currently resolves to `$BOOT28_BUILD_ROOT` on `/dev/sdc1` (ext4); the project HDD had 476 GiB available before compilation. The candidate has 11 files totaling 49,129,013 bytes, including its manifest and local Ruby `build.prop`. Its `manifest.json` SHA-256 is `57fc1190cfe2af3237519c9d6246c0085c435f6dac4c0ca6f19f4ae3421eff37`; the build log SHA-256 is `e5ff2b2fc09cb5ba9fc43106397558a5cafcdea5a906dedd2e3e5a97c6343455`. Mesa sources, dependencies, and compiled artifacts are kept under this API 37 workspace; the AOSP source tree and historical API 35 output are separate.

Meson records `platform-sdk-version=37`, `ANDROID_API_LEVEL=37`, `x86_64-linux-android37-clang`, release mode, and the pinned Jaguar target flags in both C and C++ options. The configuration builds Gallium `radeonsi,softpipe` and Vulkan `amd` (RADV), with LLVM disabled for the Mesa drivers. The exact options and direct ELF dependencies are also preserved in the output `manifest.json`. The profile keeps the prior conservative `-mno-bmi` setting, which disables BMI1 even though Jaguar supports it; treat it as a conservative compile profile, not a performance-tuned final profile.

## Historical API 35 compiled artifacts

Hashes below are from the historical API 35 Meson install tree. The same hashes were found for the corresponding Mesa libraries in `vendor-stage-native`, except the RADV HAL file, which was normalized for Android staging.

| Installed artifact | Size | SHA-256 |
|---|---:|---|
| `vendor/lib64/libvulkan_radeon.so` | 21,658,432 | `9276b96d1d7758ff23ebb3634f16cba55b9bd2aaf334bc3a0992a26281175330` |
| `vendor/etc/vulkan/icd.d/radeon_icd.btver2.json` | 182 | `a19ab984c81d936eeaab8aa47bf3de5c3df2e2d3f301c197c09b13494923f75a` |
| `vendor/lib64/libgallium_dri.so` | 29,379,560 | `b84710adb25fb3afcd07361ed0075a4bc1792c30e394bcfcd66aaefa9931c1d7` |
| `vendor/lib64/libEGL_mesa.so` | 494,296 | `fcab94ef0a3b5b47892482fa7b63e9f19ba2b9dd59ea41a04fd9ad1bd65fd791` |
| `vendor/lib64/libGLESv1_CM_mesa.so` | 33,424 | `76e8a8d3a44abc422a2921fb0ee6cf16182482829f5b5a8a3c53b5c2c823d5e4` |
| `vendor/lib64/libGLESv2_mesa.so` | 81,696 | `a51842ed6e07f3d75dd21cc6cd63a38ccc55077447506095e46ee077fedecf51` |
| `vendor/lib64/libgbm_mesa.so` | 88,224 | `c15d047e9ac75aba7eecab9a671731b29994097210714de265e3d821a25c7235` |
| `vendor/lib64/gbm/dri_gbm.so` | 213,736 | `1dc392d552fc84df3b7aeb5f06dba7f64a7209abb929fad44ed50ca382cad9f4` |

The build log records `gbm_dri.c.o` compilation and links `src/gbm/backends/dri/dri_gbm.so`; `dri_gbm.so` is therefore present in the installed result. This confirms compilation, not Android runtime allocator use.

For the historical API 35 output, the Android stage normalizer in [`stage_graphics.py`](../../googlebook/boot25/stage_graphics.py) maps the raw `lib64/libvulkan_radeon.so` into `lib64/hw/vulkan.radeon.so`, updates its SONAME, verifies dependencies, and requires the defined Android HAL object `HMI`. The raw installed library exports `HMI`; the normalized host-staged library has SONAME `vulkan.radeon.so` and SHA-256 `900244f2047665cb3807e2aa729449be03092fbb2a19206d5e97ff8f08a4cb2d`. This path normalization is packaging work, not evidence of Vulkan service registration or RADV operation on Liverpool.

## API 37 compiled candidate

The API 37 wrapper completed the complete targeted build and Android staging normalization. It compiled and linked `dri_gbm.so` from `gbm_dri.c` and staged it directly as `lib64/gbm/dri_gbm.so`. The RADV object was normalized from `lib64/libvulkan_radeon.so` to `lib64/hw/vulkan.radeon.so`; its normalized SONAME is `vulkan.radeon.so`, and the object exports `HMI`. All listed ELF outputs are ELF64 x86-64. The candidate manifest records each output's direct `DT_NEEDED` dependencies and SONAME, but Android linker namespace loading, service registration, policy integration, and runtime behavior remain untested.

| Candidate artifact | Bytes | SHA-256 |
|---|---:|---|
| `lib64/egl/libEGL_mesa.so` | 431,072 | `1dc4746095bc407a7b20eda0e3d563f4c943e4f0e80c261b8f2974d397b40af6` |
| `lib64/egl/libGLESv1_CM_mesa.so` | 33,376 | `c4027e9e15619516872f15418c2a8e6c8de4b0d57ba8362589c6014d46de46d7` |
| `lib64/egl/libGLESv2_mesa.so` | 81,648 | `5e91b3a8b4b2254b24f09c1ed932660273c31e4993922732acf05cacfb6a7a57` |
| `lib64/gbm/dri_gbm.so` | 180,248 | `acd256d219db9bd6a240f5c0610fd2d8fa88631b959e3978360431cfca736fe3` |
| `lib64/hw/vulkan.radeon.so` (RADV) | 20,256,089 | `495a94a6c46de1eaf188ffe7f2a46b6e2df86370a5d3ce925790e7a5629b0e45` |
| `lib64/libgallium_dri.so` | 27,682,936 | `e8c50c319b0e962bfcada528f324fbf1b6e84c6cd7519f2c8e78e059e33dd12f` |
| `lib64/libgbm.so` (Minigbm) | 162,120 | `56b4b512c0c0818c0f2c7b42af71ffe93a08683a4ad0c3be95ae52bf564c3bcd` |
| `lib64/libgbm_mesa.so` | 86,344 | `af1fcb2a33b49f701f697a8660ae6f338a422e202474be4a12ade31ef5c54e09` |
| `lib64/libminigbm_gralloc.so` | 198,968 | `d40b316f95a98cbccadce8dc9525ff50ec7172425c25e057900f2c1f1763e374` |
| `build.prop` (host-local Ruby input) | 7,094 | `2cb03e59575270be7db26193073212c9e6871f10999464b095c9917a060d6008` |
| `manifest.json` | 9,118 | `57fc1190cfe2af3237519c9d6246c0085c435f6dac4c0ca6f19f4ae3421eff37` |

These hashes identify a build candidate, not an Android system image. The bundle includes the original Ruby `build.prop` and the locally built Minigbm pair alongside Mesa libraries. Proprietary inputs and generated outputs remain outside Git.

## Vendor integration for the ENG image

Ruby ships no Mesa: its vendor partition selects ANGLE on the Intel Vulkan driver, neither of which can run on the PS4 GPU. Without an EGL driver SurfaceFlinger aborts at start ("couldn't find an OpenGL ES implementation"), which is what the first ENG hardware boots showed. The ENG image therefore adds seven Mesa libraries to both vendor partitions:

| Vendor path | Role |
|---|---|
| `lib64/egl/libEGL_mesa.so`, `libGLESv1_CM_mesa.so`, `libGLESv2_mesa.so` | EGL and GLES, selected by `ro.hardware.egl=mesa` |
| `lib64/libgallium_dri.so` | RadeonSI Gallium driver |
| `lib64/libgbm_mesa.so`, `lib64/gbm/dri_gbm.so` | GBM, loaded by minigbm's amdgpu backend for tiled allocations |
| `lib64/hw/vulkan.radeon.so` | RADV, selected by `ro.hardware.vulkan=radeon` |

The libraries come from `scripts/build-boot28-mesa-api37.sh`, which now accepts the Ruby 17068098 vendor `build.prop` as a second reviewed release (the graphics properties and the minigbm/GBM libraries the builder checks are identical in both releases). Their SHA-256 values are pinned in [`mesa/26.3.1/aosp/prebuilts.json`](../../mesa/26.3.1/aosp/prebuilts.json). `scripts/stage-boot28-mesa-prebuilts.py stage` copies the pinned files and [`Android.bp`](../../mesa/26.3.1/aosp/Android.bp) to `vendor/boot28/mesa` in the AOSP tree, where they become vendor modules installed unmodified; the G01 preflight runs `check` before and after compilation, and the vendor component policy requires all seven on both vendor partitions. `device/sony/ps4/device.mk` sets the EGL and Vulkan selections, GLES 3.2 and the GL RenderEngine backend; HWUI stays on GL (`TARGET_USES_VULKAN := false`) until RADV is verified on the PS4 GPU.

Five of the seven files are byte-identical to the API 37 candidate above. `libgallium_dri.so` and `vulkan.radeon.so` differ because they embed elfutils source paths that include the build work directory; a prefix map would make them independent of it.

Ruby's vendor file contexts label the EGL, GLES and Gallium paths `same_process_hal_file`. `libgbm_mesa.so`, `gbm/dri_gbm.so` and `vulkan.radeon.so` have no specific label yet; per the device policy notes, labels are added from observed AVC records.

## Firmware and local-only inputs

The Mesa compile and install contain no GPU firmware. The inspected `vendor-stage-native/firmware` tree also had no files named for AMDGPU, Liverpool, or Gladius. PS4 AMDGPU firmware is a separate kernel/runtime input and must be supplied from an authorized local source; its exact payloads and hashes are not established by this Mesa report.

The complete graphics staging build also consumes the original Ruby 16452207 vendor tree. Keep that tree, proprietary Googlebook binaries, PS4 firmware, user data, generated images, and development or production signing keys outside Git. The Mesa build does not require AVB private keys.

## Reproduce the existing pinned build

The entry point below delegates to the existing [`build-graphics.py`](../../googlebook/boot25/build-graphics.py) builder. The historical wrapper uses its API 35 default. The API 37 wrapper passes r30 and API 37 explicitly, uses a separate profile directory, and calls the same Android layout normalizer. Both verify the preserved historical patch snapshots before starting. Neither modifies a physical device or the input vendor tree.

Set paths to user-owned locations. The build script rejects whitespace in its workspace, vendor, NDK, or output paths. The vendor tree is proprietary and must remain local.

```fish
set -gx PROJECT_ROOT (git rev-parse --show-toplevel)
set -gx BOOT28_MESA_WORK /path/on/project-hdd/boot28-mesa-work
set -gx BOOT28_MESA_VENDOR /path/to/local/ruby-16452207/vendor
set -gx BOOT28_MESA_OUT /path/on/project-hdd/boot28-mesa-candidate
set -gx BOOT28_MESA_JOBS 2
# Optional, when NDK r28c is already installed at a user-owned path:
# set -gx BOOT28_MESA_NDK /path/to/android-ndk-r28c
bash "$PROJECT_ROOT/scripts/build-boot28-mesa.sh"
```

For the API 37 profile, point at the verified r30 install and set fresh HDD work/output paths:

```fish
set -gx PROJECT_ROOT (git rev-parse --show-toplevel)
set -gx BOOT28_BUILD_ROOT /path/to/project-hdd/BOOT28_BUILD
set -gx BOOT28_MESA_API37_WORK $BOOT28_BUILD_ROOT/builds/mesa-api37
set -gx BOOT28_MESA_API37_VENDOR /path/to/local/ruby-16452207/vendor
set -gx BOOT28_MESA_API37_OUT $BOOT28_BUILD_ROOT/candidates/mesa-api37
set -gx BOOT28_MESA_API37_NDK /path/to/android-ndk-r30
set -gx BOOT28_MESA_API37_NDK_ARCHIVE /path/to/android-ndk-r30-linux.zip
set -gx BOOT28_MESA_API37_JOBS 2
bash "$PROJECT_ROOT/scripts/build-boot28-mesa-api37.sh"
```

The recorded API 37 run used these paths on the project HDD:

```fish
set -gx BOOT28_BUILD_ROOT $BOOT28_BUILD_ROOT
set -gx BOOT28_MESA_API37_WORK $BOOT28_BUILD_ROOT/builds/mesa-api37
set -gx BOOT28_MESA_API37_VENDOR $GB01_ROOT/desktop25/vendor-build
set -gx BOOT28_MESA_API37_OUT $BOOT28_BUILD_ROOT/candidates/mesa-api37
set -gx BOOT28_MESA_API37_NDK $BOOT28_BUILD_ROOT/toolchains/android-ndk-r30
set -gx BOOT28_MESA_API37_NDK_ARCHIVE $BOOT28_BUILD_ROOT/toolchains/android-ndk-r30-linux.zip
set -gx BOOT28_MESA_API37_JOBS 2
bash "$PROJECT_ROOT/scripts/build-boot28-mesa-api37.sh"
```

The checked output manifest and builder input fingerprints are required for reuse. On another machine, verify and provide the local Ruby tree and NDK archive separately; the cleanroom repository intentionally does not contain either one.

The existing builder records its inputs in `build-inputs.json`, validates cached stages by hashes, and will reject an existing output that belongs to different inputs. Do not remove the old Mesa 24.0.9 output as part of this build. Do not interpret the API 35 Mesa build as API 37 validation.

## Remaining validation

- Confirm SurfaceFlinger loads `libEGL_mesa.so` on the PS4 and validate the Android linker namespace of the Mesa libraries on hardware.
- Validate DMA-BUF allocation, RadeonSI GLES rendering, RADV device initialization, HWC3 legacy KMS presentation, fences, and recovery in QEMU.
- Validate physical Liverpool/Gladius rendering, HDMI scanout, Ruby desktop startup, and frame pacing on PS4 hardware.

No compilation, patch application, runtime retest, or physical hardware test was performed while recording this provenance report or checking API 37 feasibility.
