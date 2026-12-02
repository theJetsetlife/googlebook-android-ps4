# BOOT28 task ledger

Updated 2026-12-02. This ledger tracks the Android 17 Googlebook/PS4 target. It does not treat the repository slug as the product identity.

## Complete

- Removed the legacy ChromeOS/OpenFyde boot, installer, image-preparation and kernel-profile implementation from the active worktree. Earlier release material remains archived in `LEGACY-PS4-CHROMEOS.md`.
- Moved obsolete ChromeOS/OpenFyde project documentation into `docs/legacy/` and replaced the old `googlebook/README.md` with the Android 17 target overview.
- Updated the root README and active initramfs comments to describe the Android target.
- Recovered the HWC3 legacy-KMS integration package and verified its source/AIDL hashes against the Android 17 checkout. Applied it to the clean checkout; host regression tests pass for mode setting, fences, page flips, framebuffer lifetime, timeout quarantine and disable recovery. This remains mock-based validation, not DRM hardware validation.
- Added an Android Soong x86_64 `jaguar` arch variant using LLVM `-march=btver2` and Rust `-C target-cpu=btver2`. The Cuttlefish build context keeps Android's runtime CPU variant generic. `lunch` reports `TARGET_ARCH_VARIANT=jaguar` and `TARGET_CPU_VARIANT=generic`; generated Ninja config contains both Jaguar flags.
- Pinned the currently synchronized partial source set in `docs/BOOT28/aosp/manifests/clean-android17-release.xml`; reproducible patch files are under `patches/aosp17/`.
- Built `android.hardware.composer.hwc3-service.drm` successfully in the independent Android 17 checkout after syncing only the manifest's `external/rust/cxx` project to satisfy the `cxx-bridge-header` dependency. The installed target is an Android 37 x86_64 ELF; SHA-256 `fc7d59376880350c6a67e464d83b5e81d316ce85fc8cede76ab813c2dad23b5e`. This is compile validation in the Cuttlefish build context, not PS4 deployment or hardware validation.
- Built ACK 6.18.21 kernel iteration 28 with the BOOT28 AMDGPU bridge changes. Candidate `bzImage` SHA-256: `ef6b74b24cd516eaaa04b80f08f1fe1c99d8ff1fbda67ba9a6e853d2282c07eb`.
- Prepared a kernel-only diagnostic bundle at `~/GB01/boot-jaguar-boot28-kernel-probe`, inheriting the BOOT27 diagnostic initramfs and updating the build tag. It is not a complete Android image and has not been boot-tested.
- Ran a QEMU/KVM host smoke boot of the BOOT28 kernel and initramfs. The kernel started and parsed netconsole arguments; Android first-stage init then failed because the VM did not provide the configured boot partition UUID. This is not PS4 hardware validation. Full log: `~/BOOT28-work/android17-generated/kernel-build-boot28/qemu-smoke.log`.

## Active

- The independent `~/GB01/aosp17-clean` Repo workspace uses `android17-release` and blobless partial cloning; its build output is `~/GB01/aosp17-clean-out` through a relative `out` symlink. The prior incomplete 47 GiB directory is preserved separately and is not used by the build.
- The clean Android 17 source workspace is partially synchronized; it now includes targeted dependencies `external/fmtlib`, `external/jsoncpp` and `external/rust/cxx`. Rebuilds use the retained output directory and relative `out` symlink.
- Project integration patches are saved in `patches/aosp17/`. The runtime APEX protobuf availability fix is a local AOSP patch included in the successful HWC3 dependency build; Android image/runtime validation remains outstanding.

## Hardware validation pending

- The BOOT28 kernel probe on USB remains intact and its recorded checksums passed. QEMU smoke boot reached Android first-stage init but stopped because the VM had no boot partition; this does not constitute PS4 validation.
- Physical PS4 boot, Android service startup, display output, GPU acceleration and game performance still require testing on the console. No successful hardware result is claimed.

## Remaining

- Finish the Jaguar HWC3 target build and verify the resulting ELF architecture, linker dependencies and compiled CPU flags.
- Build the selected runtime and security HAL components; validate VINTF, SELinux and runtime/APEX dependencies.
- Validate HWC3, runtime/crypto, security HAL registration, VINTF, SELinux and runtime dependencies.
- Assemble an independent BOOT28 candidate and record manifests, hashes and host preflight results.
- Validate gaming with both OpenGL/RadeonSI and Vulkan/RADV on Jaguar, including representative Android game launch/render tests, input, shader-cache behavior and sustained 1080p frame pacing.
- Assemble an independent BOOT28 image using the existing Ruby image and metadata-aware tooling; record its manifest, hashes and preflight report.
- Perform hardware boot, HDMI scanout, Android services, Ruby desktop, GPU acceleration, input, network, audio and frame-pacing tests. No BOOT28 userspace build or hardware acceptance is claimed.
