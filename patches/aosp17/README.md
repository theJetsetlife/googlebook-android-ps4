# BOOT28 Android 17 source patches

Use the full source manifest and clean-room setup in [`docs/BOOT28/CLEANROOM-BUILD.md`](../../docs/BOOT28/CLEANROOM-BUILD.md). The pinned manifest covers 1,087 Android projects; [`clean-android17-release.xml`](../../docs/BOOT28/aosp/manifests/clean-android17-release.xml) is a smaller 193-project graph experiment and is not the complete source input.

The bootstrap script applies patches against the exact revisions in [`android17-full-pinned.xml`](../../docs/BOOT28/aosp/manifests/android17-full-pinned.xml). It supports three explicit profiles:

| Patch | Source project | Purpose | Profile |
|---|---|---|---|
| `0001-ps4-legacy-kms-hwc3.patch` | `external/drm_hwcomposer` | PS4 AMD legacy KMS sink for the Composer3 V5 service | core |
| `0002-x86_64-jaguar-variant.patch` | `build/soong` | Register Jaguar as an x86_64 arch variant; compile for `btver2` while excluding unsupported post-Jaguar extensions | core |
| `0003-cuttlefish-jaguar-build-context.patch` | `device/google/cuttlefish` | Use Jaguar build flags with generic Android runtime CPU dispatch for the temporary x86_64 compile context | core |
| `0004-runtime-apex-protobuf.patch` | `external/protobuf` | Permit the linker-specific protobuf library in `com.android.runtime` | core |
| `0005-minigbm-amdgpu-linear-backend.patch` | `external/minigbm` | Register Android's existing linear DRM dumb-buffer path for AMDGPU | core |
| `0006-minigbm-amdgpu-mesa-gbm-allocator.patch` | `external/minigbm` | Experimental Mesa GBM allocation path; requires separate GFX7 validation | `mesa-gbm`, `all` |
| `0007-aconfig-java-sdk-check-type.patch` | `build/soong` | Compatibility fix for the Aconfig Java SDK provider check encountered by an earlier graph | `all` |
| `0008-lzma-keep-vaes-out-of-aes-dispatch.patch` | `external/lzma` | Keep VAES out of AES-only dispatch paths | core |
| `0009-abseil-hash-legacy-aesni.patch` | `external/abseil-cpp` | Add explicit legacy AES-NI encodings and a temporary portable fallback while PS4 AES-NI support was unverified | core |
| `0010-zlib-legacy-pclmul-dispatch.patch` | `external/zlib` | Keep VPCLMULQDQ out of the SSE4.2+PCLMUL CRC dispatch path | core |
| `0011-ruby-absl-protobuf-abi.patch` | AOSP root | Match Ruby's protobuf 6.33.5 SONAME and Abseil 20260526 namespace | core |
| `0012-siso-external-outdir-config-path.patch` | `build/soong` | Pass Siso's config repository path relative to the source execution root when `OUT_DIR` is external | core |
| `0013-ci-test-package-external-outdir.patch` | `build/soong` | Exclude host-only install outputs from the device test package when `OUT_DIR` is external | core |
| `0014-jaguar-enable-aes-pclmul-baseline.patch` | `build/soong` | Enable AES-NI and PCLMULQDQ in Jaguar-targeted C/C++ and Rust baseline code, supported by Aeolia CPUID evidence | core |
| `0015-abseil-use-aesni-with-legacy-opcodes.patch` | `external/abseil-cpp` | Enable the Jaguar AES hash path using patch 0009's explicit AESENC/AESDEC opcodes | core |
| `0016-angle-abseil-legacy-aesni.patch` | `external/angle` | Keep ANGLE's independent vendored Abseil AES hash path on legacy AES-NI opcodes | core |
| `0017-hwui-ruby-system-abi.patch` | `frameworks/base` | Build `libhwui` as a drop-in for Ruby's system image (Jaguar Skia baseline; `android::getMimeType`, no force-invert flag library, no buffer-unregister call) | core |
| `0022-dex2oat-board-instruction-set-features.patch` | `build/make` | Honour a dex2oat feature list set by the board config, so the Jaguar feature set reaches ahead-of-time compilation and the generated vendor properties without a duplicate property | core |
| `0023-boringssl-sk-sort-and-dedup.patch` | `external/boringssl` | Export `OPENSSL_sk_sort_and_dedup`, which the donor image's Rust OpenSSL bindings import; without it the aconfig storage daemon and other consumers fail to link | core |

`core` is the current linear-buffer baseline. `mesa-gbm` adds patch 0006 as an explicit alternative. `all` also includes patch 0007; it is retained for graph configurations that reproduce the earlier Aconfig issue. Do not treat either optional profile as PS4 hardware validation.

Patches 0014–0016 supersede the temporary AES/PCLMUL exclusions and portable
Abseil fallback after evidence review. Patch 0014 applies after 0002, patch
0015 after 0009, and patch 0016 after the upstream ANGLE project is checked out
at pinned revision `1f4500d3906c24de59eec5b9cda17a2ad2a8ba2d`. Patch 0014 targets
`build/soong` revision `6722dd8833db7482df1a2543ca3fcf67ddf0f7b1`; patch 0015
targets `external/abseil-cpp` revision
`474258796bcf112de75a1f89d022ba80b6d0b746`.

The HWC3 host mock regression suite has covered modesetting, fences, page flips, framebuffer ownership, timeout quarantine, and disable recovery. Those results do not establish Android service execution or physical PS4 HDMI presentation.

The dedicated `gb01_ps4-cp2a-userdebug` product passed Soong and Make/Kati
graph generation with the `core` profile. The external-output fixes in 0012
and 0013 were exercised by this run. Graph generation is not evidence that
product modules compile, an image boots, or PS4 hardware works; see the
[product graph report](../../docs/BOOT28/reports/product-graph-2026-12-04.json).
