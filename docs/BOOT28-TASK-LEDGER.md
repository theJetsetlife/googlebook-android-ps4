# BOOT28 task ledger

Updated 2026-12-04. This ledger tracks the Android 17 Googlebook/PS4 target. It does not treat the repository slug as the product identity.

## Complete

- Removed the legacy ChromeOS/OpenFyde boot, installer, image-preparation and kernel-profile implementation from the active worktree. Earlier release material remains archived in `LEGACY-PS4-CHROMEOS.md`.
- Moved obsolete ChromeOS/OpenFyde project documentation into `docs/legacy/` and replaced the old `googlebook/README.md` with the Android 17 target overview.
- Updated the root README and active initramfs comments to describe the Android target.
- Recovered the HWC3 legacy-KMS integration package and verified its source/AIDL hashes against the Android 17 checkout. Applied it to the clean checkout; host regression tests pass for mode setting, fences, page flips, framebuffer lifetime, timeout quarantine and disable recovery. This remains mock-based validation, not DRM hardware validation.
- Added an Android Soong x86_64 `jaguar` arch variant using LLVM `-march=btver2` and Rust `-C target-cpu=btver2`. The Cuttlefish build context keeps Android's runtime CPU variant generic. `lunch` reports `TARGET_ARCH_VARIANT=jaguar` and `TARGET_CPU_VARIANT=generic`; generated Ninja config contains both Jaguar flags.
- Pinned the currently synchronized partial source set in `docs/BOOT28/aosp/manifests/clean-android17-release.xml`; reproducible patch files are under `patches/aosp17/`.
- Built `android.hardware.composer.hwc3-service.drm` successfully in the independent Android 17 checkout. It is an Android 37 x86_64 ELF compiled with the Jaguar `-march=btver2` target; SHA-256 `fc7d59376880350c6a67e464d83b5e81d316ce85fc8cede76ab813c2dad23b5e`. Its paired reporter library SHA-256 is `1844c4f2c2974cabeb489e4defefb411174981d01d8c15945868ab3cb1253d9a`. This is build validation in the Cuttlefish context, not runtime or hardware validation.
- Built ACK 6.18.21 kernel iteration 28 with the BOOT28 AMDGPU bridge changes. Candidate `bzImage` SHA-256: `ef6b74b24cd516eaaa04b80f08f1fe1c99d8ff1fbda67ba9a6e853d2282c07eb`.
- Prepared a kernel-only diagnostic bundle at `~/GB01/boot-jaguar-boot28-kernel-probe`, inheriting the BOOT27 diagnostic initramfs and updating the build tag. It is not a complete Android image and has not been boot-tested.
- Ran a QEMU/KVM host smoke boot of the BOOT28 kernel and initramfs. The kernel started and parsed netconsole arguments; Android first-stage init then failed because the VM did not provide the configured boot partition UUID. This is not PS4 hardware validation. Full log: `~/BOOT28-work/android17-generated/kernel-build-boot28/qemu-smoke.log`.
- Assembled a separate full raw HWC3 candidate. The vendor EROFS image fits its logical partition, retains the original filesystem UUID, and passes filesystem/content checks; GPT and LP metadata and all bytes outside vendor A were verified unchanged. Candidate SHA-256 is `ff85f95be5e043be7668c3726d8f3dd907eaf27912f32ce1882496712070cf8`.
- `checkvintf --check-compat` reports `COMPATIBLE` with system, vendor, product, system_ext, the 47 installed APEX packages and 8 extracted APEX VINTF fragments against ACK 6.18.21.
- Compiled the extracted Android 17 platform, system_ext, product, vendor and ODM SELinux CIL policy with host `secilc`; all platform/system_ext/product precompiled-policy hashes match. The HWC3 executable context and Composer service context resolve to existing policy types. Captured details: `docs/BOOT28/validation/host-preflight.md`.

## Active

- The active Android 17 checkout is `/home/majorxghost/GB01/BOOT28-build-storage/aosp-source/android17-full` on the 1 TB HDD (`/dev/sdc1`, ext4). `repo list` enumerated 1,087 projects, matching the project count in the full pinned manifest. The manifest SHA-256 is `9c198bb3d1f42bad6ec813cd5660c75eafcfcbf6a4255fafceedfdd7d0afbadb`.
- The active build output is `/home/majorxghost/GB01/aosp-out` on NVMe, reached through the checkout's `out` symlink. It must remain intact while the current compilation is running.
- The selected product is `aosp_cf_x86_64_pc-cp2a-userdebug`, Android 17/API 37, x86_64 with `TARGET_ARCH_VARIANT=jaguar` and generic runtime CPU dispatch. This is a compile context; a PS4-specific Android product image is not yet established.
- The targeted component batch is running with four jobs: HWC3 DRM service, Minigbm gralloc and GBM, `com.android.runtime`, `init`, `adbd`, `apexd`, and the nonsecure KeyMint service. The live action count is recorded in [`HANDOFF.md`](BOOT28/HANDOFF.md). No Android image or boot result follows from this build until it finishes and its outputs are inspected.
- The complete 1,087-project pinned manifest and BOOT28 patch series are in the clean-room branch. HWC3, Jaguar build-variant, Cuttlefish compile-context, runtime-protobuf, Minigbm, and Jaguar-safe crypto changes are represented in `patches/aosp17/`; source-tree status and patch application must be checked before claiming a clean-room rebuild reproduces the active checkout exactly.

## Hardware validation pending

- The original BOOT28 kernel probe on USB remains intact and its recorded checksums pass. A separate vendor AVB-test probe is also on USB with its own checksummed directory; it has not been booted. QEMU smoke boot reached Android first-stage init but stopped because the VM had no boot partition; this does not constitute PS4 validation.
- Physical PS4 boot, Android service startup, display output, GPU acceleration and game performance still require testing on the console. No successful hardware result is claimed.

## Remaining

- Keep the already-built Jaguar HWC3 target reproducible from the pinned manifest and patch set; rebuild only if the source or build configuration changes.
- Build any remaining selected runtime/security HAL components and complete SELinux and runtime dependency validation.
- Resolve the vendor AVB mismatch: the modified vendor root digest differs from the original release-signed `vbmeta_a` descriptor. A separate development-only probe drops AVB verification for vendor while retaining the original USB probe unchanged; the test bundle has not been booted.
- Finish runtime/security HAL validation and test HWC3 service registration on hardware; the extracted SELinux policy already compiles.
- The independent raw candidate and host preflight report are assembled; final verified-boot policy and physical acceptance remain open.
- Validate gaming with both OpenGL/RadeonSI and Vulkan/RADV on Jaguar, including native x86_64 and translated ARM64 game launch/render tests, input, shader-cache behavior and sustained 1080p frame pacing. The current candidate has no 32-bit Android app ABI, so 32-bit-only games are unsupported.
- Perform hardware boot, HDMI scanout, Android services, Ruby desktop, GPU acceleration, input, network, audio and frame-pacing tests. No complete Android userspace build or hardware acceptance is claimed.

## 2026-12-03 diagnostic update

- Candidate 011's `aconfigd` startup remains healthy after the paired Jaguar BoringSSL replacement. Camera-provider SIGSEGVs have been narrowed to OpenCV 4.13.0 rejecting a required AVX baseline feature, followed by an intentional null write in its error path. GDB probe 003 did not capture the rejected feature ID, CPUID or XCR0; its extracted tombstones were empty. The exact CPU-detection cause remains open.
- Candidate 011 identifies as `user`/`release-keys`; its captured boot command line omitted `androidboot.selinux=permissive`, and AVC records report `permissive=0`. AOSP init honors that argument only when built with `ALLOW_PERMISSIVE_SELINUX`, enabled for debuggable products. A development permissive boot therefore requires a verified compatible debuggable init plus the development-only boot argument. Final release enforcement remains mandatory.
- Preserve development AVCs using Android's existing `logcatd` all-buffer persistence under `/data/misc/logd`, plus kernel/serial log capture until tests prove AVCs are included in logcatd output. The current OEM shell logger and GBLOG mount failed, so persistent AVC capture is not yet verified.
- Details and exact Candidate 011 hashes are in [`candidate011-opencv-and-debug-logging.md`](BOOT28/validation/candidate011-opencv-and-debug-logging.md). Candidate 011's raw image remains unchanged; physical PS4 graphics and boot-completion acceptance remain open.
- The operator has directed a full `userdebug` image rebuild for development. Keep the Googlebook/Ruby desktop and PS4 hardware stack. The local AOSP product discovered so far is generic Cuttlefish, so recover or define the BOOT28 product integration before building; a stock Cuttlefish image is not an acceptable substitute. Candidate 011 remains the recovery baseline.

## 2026-12-04 clean-room and build update

- `m -j6 nothing` succeeded on the complete Android 17 checkout with `aosp_cf_x86_64_pc-cp2a-userdebug`, `TARGET_ARCH=x86_64`, `TARGET_ARCH_VARIANT=jaguar`, and generic runtime CPU dispatch. The product is still a Cuttlefish compile context, not the final PS4 product.
- The earlier `m -j6 nothing` completed for `aosp_cf_x86_64_pc-cp2a-userdebug` with Jaguar target arch and generic runtime CPU dispatch. The present targeted component build is a separate run; see `HANDOFF.md` for its latest observed action count. It remains incomplete, and no Android boot is claimed.
- Added `docs/BOOT28/aosp/manifests/android17-full-pinned.xml`, exported from the full checkout with 1,087 pinned project revisions, plus `scripts/bootstrap-boot28-cleanroom.py` and the setup guide. The older 193-project graph manifest is retained and labeled partial.
- Captured the current ACK 6.18.21 PS4 kernel source snapshot as `patches/kernel/boot28-ps4-ack-6.18.21.patch` against upstream tag `android17-6.18-2026-06_r52`; the generated `bzImage-build13` is excluded. Added the portable BOOT28 kernel config. Proprietary firmware remains local-only.
- Still missing for full cross-machine BOOT28 image reproduction: exact Mesa 26.3.1 source provenance, a committed PS4 device-product definition, and operator-supplied Ruby assets and signing material. The clean-room source/build workflow does not claim to produce a complete bootable image yet.

- The sole GitHub branch is `cleanroom`, now the default on `theJetsetlife/googlebook-android-ps4`. Its consolidation merge preserves the prior remote branch heads in history while retaining the clean-room tree. No AVB private keys or signing credentials belong in Git.
