# BOOT28 Android 17 source patches

These patches target the pinned, partial Android 17 checkout recorded in
`docs/BOOT28/aosp/manifests/clean-android17-release.xml`.

| Patch | Source project | Purpose |
|---|---|---|
| `0001-ps4-legacy-kms-hwc3.patch` | `external/drm_hwcomposer` | PS4 AMD legacy KMS sink for the Composer3 V5 service |
| `0002-x86_64-jaguar-variant.patch` | `build/soong` | Register Jaguar as an x86_64 arch variant and emit `-march=btver2` / Rust `target-cpu=btver2` |
| `0003-cuttlefish-jaguar-build-context.patch` | `device/google/cuttlefish` | Use Jaguar build flags with generic Android runtime CPU dispatch for the temporary x86_64 compile context |
| `0004-runtime-apex-protobuf.patch` | `external/protobuf` | Permit the linker-specific protobuf library in `com.android.runtime` |
| `0005-minigbm-amdgpu-linear-backend.patch` | `external/minigbm` | Register the existing linear dumb-buffer path for AMDGPU in Android's generic Minigbm build |
| `0006-minigbm-amdgpu-mesa-gbm-allocator.patch` | `external/minigbm` | AMDGPU backend allocating through Mesa's public GBM API (`dri_gbm.c`, from AnyBook), linear fallback; apply after 0005 |
| `0007-aconfig-java-sdk-check-type.patch` | `build/soong` | Identify `java_aconfig_library` by module type in the SDK check so exported Aconfig libraries keep their exemption |
| `0008-lzma-keep-vaes-out-of-aes-dispatch.patch` | `external/lzma` | Preserve legacy AES-NI encodings in AES-only dispatch paths; keep VAES in the separately guarded AVX2 path |
| `0009-abseil-hash-legacy-aesni.patch` | `external/abseil-cpp` | Keep VAES out of AES hashing code and select the portable hash implementation until PS4 AES-NI support is verified |
| `0010-zlib-legacy-pclmul-dispatch.patch` | `external/zlib` | Keep VPCLMULQDQ out of the SSE4.2+PCLMUL CRC dispatch path |
| `0011-ruby-absl-protobuf-abi.patch` | `external/abseil-cpp`, `external/protobuf` | Match the Ruby image's protobuf 6.33.5 SONAME and Abseil 20260526 namespace |

The HWC3 patch was applied only after the companion preparation tool verified
the source and frozen AIDL hashes. Its host mock regression suite passes.
Selected Android targets, including HWC3, Minigbm and the runtime APEX, have
compiled. These build results do not establish a successful PS4 hardware test.

Operator commands below use Fish syntax:

```fish
set -gx AOSP "$HOME/BOOT28-work/aosp-graph-isolated/source"
set -gx PROJECT "$HOME/BOOT28-experimental-publish"
git -C "$AOSP/external/drm_hwcomposer" apply "$PROJECT/patches/aosp17/0001-ps4-legacy-kms-hwc3.patch"
git -C "$AOSP/build/soong" apply "$PROJECT/patches/aosp17/0002-x86_64-jaguar-variant.patch"
git -C "$AOSP/device/google/cuttlefish" apply "$PROJECT/patches/aosp17/0003-cuttlefish-jaguar-build-context.patch"
git -C "$AOSP/external/protobuf" apply "$PROJECT/patches/aosp17/0004-runtime-apex-protobuf.patch"
git -C "$AOSP/external/minigbm" apply "$PROJECT/patches/aosp17/0005-minigbm-amdgpu-linear-backend.patch"
git -C "$AOSP/external/minigbm" apply "$PROJECT/patches/aosp17/0006-minigbm-amdgpu-mesa-gbm-allocator.patch"
git -C "$AOSP/build/soong" apply -p3 "$PROJECT/patches/aosp17/0007-aconfig-java-sdk-check-type.patch"
git -C "$AOSP/external/lzma" apply "$PROJECT/patches/aosp17/0008-lzma-keep-vaes-out-of-aes-dispatch.patch"
git -C "$AOSP/external/abseil-cpp" apply "$PROJECT/patches/aosp17/0009-abseil-hash-legacy-aesni.patch"
git -C "$AOSP/external/zlib" apply "$PROJECT/patches/aosp17/0010-zlib-legacy-pclmul-dispatch.patch"
git -C "$AOSP" apply "$PROJECT/patches/aosp17/0011-ruby-absl-protobuf-abi.patch"
```

Patch 0007 uses `build/soong/...` paths and 0011 uses `external/...` paths
relative to the AOSP root, unlike the others, hence `-p3` and the AOSP-root
`apply` above. Both commands were checked with `git apply --check` on a mock
tree in which `build/soong`, `external/abseil-cpp` and `external/protobuf` are
separate Git repositories under a non-Git root, as in a Repo checkout.

Patches 0008, 0009 and 0010 were written because the ISA audit labelled VEX.128
`vaesenc`/`vpclmulqdq` as VAES/VPCLMULQDQ. Those encodings need only AES or
PCLMULQDQ plus AVX; see
`docs/BOOT28/validation/jaguar-audit-and-qemu-cpu-profile.md`. The patches are
functionally harmless and are kept unchanged.

The Minigbm Android build and host AMDGPU buffer-sharing result are recorded
in `docs/BOOT28/validation/minigbm-amdgpu-linear.md`.
