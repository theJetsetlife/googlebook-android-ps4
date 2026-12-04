# Googlebook Android 17 on PS4

This directory tracks the Googlebook Android port for PlayStation 4. The GitHub
repository slug is historical; it does not identify the operating system.

## Current target

- Android 17, API 37, `userdebug`
- PS4 ACK 6.18.21 kernel with AMD Jaguar compatibility and the Liverpool GPU
- Android Composer3 HWC3 with a PS4-specific legacy KMS presentation path
- Mesa/RadeonSI/RADV and Minigbm for the PS4 graphics stack
- Ruby desktop integration, USB input, networking and audio
- 1080p60 as the performance target; it is not yet a measured result

## Development status

The BOOT28 kernel probe is prepared separately from the Android userspace build.
The clean Android 17 source workspace and output live on healthy NVMe storage.
The HWC3 host mock regression suite passes, and the Jaguar-specific Soong target
flags are in place. The Android 17 `android.hardware.composer.hwc3-service.drm`
module now builds successfully for the x86_64 Jaguar compiler target. This is a
Cuttlefish build context for compile validation; PS4 product integration and
hardware validation remain in progress.

The current task ledger is [BOOT28-TASK-LEDGER.md](../docs/BOOT28-TASK-LEDGER.md).
The partial pinned source set is
[clean-android17-release.xml](../docs/BOOT28/aosp/manifests/clean-android17-release.xml).
The source patches and their application notes are in
[`patches/aosp17`](../patches/aosp17/README.md).

## Build the HWC3 module

From Fish, with the clean Android 17 workspace already synchronized at `~/BOOT28/aosp-source/android17-full`:

```fish
cd "$HOME/BOOT28/aosp-source/android17-full"
set -gx OUT_DIR out
set -gx SOONG_NINJA ninja
set -gx ALLOW_MISSING_DEPENDENCIES true
bash -c 'source build/envsetup.sh && lunch aosp_cf_x86_64_pc-cp2a-userdebug && m -j6 android.hardware.composer.hwc3-service.drm'
```

The same targeted build can be launched directly from Bash:

```bash
cd "$HOME/BOOT28/aosp-source/android17-full"
export OUT_DIR=out
export SOONG_NINJA=ninja
export ALLOW_MISSING_DEPENDENCIES=true
bash -c 'source build/envsetup.sh && lunch aosp_cf_x86_64_pc-cp2a-userdebug && m -j6 android.hardware.composer.hwc3-service.drm'
```

The Cuttlefish product here supplies Android build definitions only. Its BoardConfig
selects the Jaguar `btver2` compiler target while retaining generic runtime CPU
dispatch; it is not the PS4 product image. Do not install its vendor binaries into
Ruby without checking ELF dependencies, linker namespaces, VINTF and SELinux.

Legacy ChromeOS/OpenFyde implementation and release material is archived under
[`docs/legacy`](../docs/legacy/); it is not part of the active Android build.
