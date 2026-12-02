# BOOT28 host preflight

Updated 2026-12-02. This records software and image evidence only; no physical console boot or gameplay result is claimed.

## Android 17 HWC3 build

- Built `android.hardware.composer.hwc3-service.drm` from the clean `android17-release` checkout with product `aosp_cf_x86_64_pc-cp2a-userdebug`, API 37, x86_64 and `TARGET_ARCH_VARIANT=jaguar`; Android's runtime CPU variant remains generic. The generated compile command includes `-march=btver2`.
- Service SHA-256: `fc7d59376880350c6a67e464d83b5e81d316ce85fc8cede76ab813c2dad23b5e`.
- Reporter library SHA-256: `1844c4f2c2974cabeb489e4defefb411174981d01d8c15945868ab3cb1253d9a`.
- The matching init service and Composer3 V5 VINTF fragment are present in the vendor image. This is a build and metadata result, not proof of successful runtime registration.

## Candidate image

- Independent raw candidate: `/home/majorxghost/BOOT28-work/BOOT28/images/GB01-android-BOOT28-HWC3.raw`; SHA-256 `ff85f95be5e043be7668c3726d8f3dd907eaf27912f32ce1882496712070cf8`.
- Modified vendor EROFS: `/home/majorxghost/BOOT28-work/BOOT28/images/vendor-soong-hwc3-final-rawuuid.img`; SHA-256 `720c8969da70498b01b79e9b1921de8c3847015353f1fb290aa50485f0886282`; size 350,679,040 bytes. Its UUID matches the original Ruby vendor filesystem.
- Vendor A partition capacity is 387,108,864 bytes, leaving 36,429,824 bytes. The candidate GPT and LP metadata match the source, and bytes outside vendor A were compared unchanged. The vendor image passed `fsck.erofs`; extracted content checks passed across 1,674 paths. SELinux xattrs for the HWC3 service and reporter were carried through the metadata-aware pack and verified from the input archive.
- The raw candidate is an offline artifact and has not been written to a device.

## VINTF

`checkvintf --check-compat` exited 0 and reported `COMPATIBLE` for the extracted system, vendor, product and system_ext partitions against kernel 6.18.21 and the matching kernel config. The offline check included 47 installed APEX packages and their 8 extracted VINTF XML fragments through an APEX info list generated from the actual package manifests. The captured output is `checkvintf-soong-hwc3-apex.log` in the local BOOT28 reports directory.

## AVB gate and development probe

The source `vbmeta_a` is a release-key `SHA256_RSA4096` image with verification flags clear. Its vendor hashtree descriptor expects image size 379,772,928 bytes and root digest `43a15dd0d4c2a7b99bc045628f4e51357359df7e63d83b2f9f4da8c3c55f2499`. Recomputing the hashtree for the modified vendor yields `316b6d9c915177a2d864980409e62da3aa6eca498857f11e313bcca7e9968408`; it does not match the signed descriptor. The stock BOOT28 probe's first-stage fstab requests `avb=vbmeta` for vendor, so the unmodified probe and modified vendor image are not a valid verified-boot pair.

A separate local test bundle at `/home/majorxghost/BOOT28-work/BOOT28/kernel-probe-vendor-avbtest` preserves the original probe and removes `avb=vbmeta` only from the two vendor mount entries in a copied initramfs. System, product and system_ext AVB entries remain intact. Its `SHA256SUMS` verifies. This is an unverified development test path, not a production signing solution, and has not been booted. The original USB probe at `/run/media/majorxghost/781E-BE0E/BOOT28-kernel-probe` remains unchanged and its `SHA256SUMS` passes. The separate vendor AVB-test bundle was copied to `/run/media/majorxghost/781E-BE0E/BOOT28-kernel-probe-vendor-avbtest`; its checksums pass. The bundle has not been booted.

## SELinux

The host `secilc` built from the pinned Android 17 `external/selinux` source compiled the extracted platform, system_ext, product, vendor and ODM CIL policy set at policy version 30 with no errors. The output policy is 975 KiB, SHA-256 `cb2e54827f1af5e630dbc1fc2bd789023f1e11d24c3835912ef195bc68c13242`. The platform, system_ext and product policy/mapping hashes each match the corresponding vendor precompiled-policy hash. The HWC3 binary path already maps to `hal_graphics_composer_default_exec`; the compiled policy contains `hal_graphics_composer_default`, and framework service contexts map `IComposer/default` to the Composer service type. SELinux policy compilation and metadata alignment pass; runtime service registration is not yet tested.

## Gaming compatibility coverage

- The Ruby Android 17 system image sets `ro.dalvik.vm.native.bridge=libhoudini.so`, maps ARM64 apps to the x86_64 runtime, and enables the second Berberis native bridge. The image contains `houdini64`, `libhoudini.so`, `libndk_translation.so` and the ARM64 binfmt runner. Their presence is static evidence only; no translated game has been launched.
- The vendor image contains the x86_64 Mesa GLES/EGL stack (`libgallium_dri.so`, `libEGL_mesa.so`), Radeon Vulkan ICD (`vulkan.radeon.so`) and Minigbm allocator/mapper components. The files are Android NDK r28c/API 35 prebuilts carried from the Ruby image and retained in the API 37 candidate. Actual RadeonSI/RADV device initialization and frame pacing remain unverified.
- The extracted system, product and vendor `/lib` directories contain no 32-bit shared libraries. This candidate therefore has no 32-bit Android app ABI; 32-bit-only games are outside its current compatibility set. The intended gaming target is native x86_64 and ARM64 games through the included native bridge.

## Remaining acceptance work

- Decide and implement the final AVB policy for the PS4 launch path; the test-only vendor AVB bypass does not satisfy secure verified boot.
- Complete runtime/security HAL checks and verify service registration on hardware. The extracted SELinux policy compiles and its precompiled-policy hashes match.
- Boot the candidate on PS4 using the existing UDP netconsole procedure; verify Android services, HDMI, Ruby desktop, input, networking and audio.
- Verify RadeonSI/OpenGL and RADV/Vulkan acceleration with Android games, then measure sustained 1080p frame pacing.
