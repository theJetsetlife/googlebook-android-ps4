# BOOT28 Android 17 source patches

Use the full source manifest and clean-room setup in [`docs/BOOT28/CLEANROOM-BUILD.md`](../../docs/BOOT28/CLEANROOM-BUILD.md). The pinned manifest covers 1,087 Android projects; [`clean-android17-release.xml`](../../docs/BOOT28/aosp/manifests/clean-android17-release.xml) is a smaller 193-project graph experiment and is not the complete source input.

The bootstrap script applies patches against the exact revisions in [`android17-full-pinned.xml`](../../docs/BOOT28/aosp/manifests/android17-full-pinned.xml). It supports three explicit profiles:

| Patch | Source project | Purpose | Profile |
|---|---|---|---|
| `0001-ps4-legacy-kms-hwc3.patch` | `external/drm_hwcomposer` | PS4 AMD legacy KMS sink for the Composer3 V5 service | core |
| `0002-x86_64-jaguar-variant.patch` | `build/soong` | Register Jaguar as an x86_64 arch variant; compile for `btver2` while excluding product-specific AES/PCLMUL and unsupported post-Jaguar extensions from global code | core |
| `0003-cuttlefish-jaguar-build-context.patch` | `device/google/cuttlefish` | Use Jaguar build flags with generic Android runtime CPU dispatch for the temporary x86_64 compile context | core |
| `0004-runtime-apex-protobuf.patch` | `external/protobuf` | Permit the linker-specific protobuf library in `com.android.runtime` | core |
| `0005-minigbm-amdgpu-linear-backend.patch` | `external/minigbm` | Register Android's existing linear DRM dumb-buffer path for AMDGPU | core |
| `0006-minigbm-amdgpu-mesa-gbm-allocator.patch` | `external/minigbm` | Experimental Mesa GBM allocation path; requires separate GFX7 validation | `mesa-gbm`, `all` |
| `0007-aconfig-java-sdk-check-type.patch` | `build/soong` | Compatibility fix for the Aconfig Java SDK provider check encountered by an earlier graph | `all` |
| `0008-lzma-keep-vaes-out-of-aes-dispatch.patch` | `external/lzma` | Keep VAES out of AES-only dispatch paths | core |
| `0009-abseil-hash-legacy-aesni.patch` | `external/abseil-cpp` | Use portable hashing until PS4 AES-NI support is confirmed; retain legacy AES-NI encodings | core |
| `0010-zlib-legacy-pclmul-dispatch.patch` | `external/zlib` | Keep VPCLMULQDQ out of the SSE4.2+PCLMUL CRC dispatch path | core |
| `0011-ruby-absl-protobuf-abi.patch` | AOSP root | Match Ruby's protobuf 6.33.5 SONAME and Abseil 20260526 namespace | core |
| `0012-siso-external-outdir-config-path.patch` | `build/soong` | Pass Siso's config repository path relative to the source execution root when `OUT_DIR` is external | core |
| `0013-ci-test-package-external-outdir.patch` | `build/soong` | Exclude host-only install outputs from the device test package when `OUT_DIR` is external | core |

`core` is the current linear-buffer baseline. `mesa-gbm` adds patch 0006 as an explicit alternative. `all` also includes patch 0007; it is retained for graph configurations that reproduce the earlier Aconfig issue. Do not treat either optional profile as PS4 hardware validation.

The HWC3 host mock regression suite has covered modesetting, fences, page flips, framebuffer ownership, timeout quarantine, and disable recovery. Those results do not establish Android service execution or physical PS4 HDMI presentation.

The dedicated `gb01_ps4-cp2a-userdebug` product passed Soong and Make/Kati
graph generation with the `core` profile. The external-output fixes in 0012
and 0013 were exercised by this run. Graph generation is not evidence that
product modules compile, an image boots, or PS4 hardware works; see the
[product graph report](../../docs/BOOT28/reports/product-graph-2026-12-04.json).
