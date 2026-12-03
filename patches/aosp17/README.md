# BOOT28 Android 17 source patches

These patches target the pinned, partial Android 17 checkout recorded in
`docs/BOOT28/aosp/manifests/clean-android17-release.xml`.

| Patch | Source project | Purpose |
|---|---|---|
| `0001-ps4-legacy-kms-hwc3.patch` | `external/drm_hwcomposer` | PS4 AMD legacy KMS sink for the Composer3 V5 service |
| `0002-x86_64-jaguar-variant.patch` | `build/soong` | Register Jaguar as an x86_64 arch variant and emit `-march=btver2` / Rust `target-cpu=btver2` |
| `0003-cuttlefish-jaguar-build-context.patch` | `device/google/cuttlefish` | Use Jaguar build flags with generic Android runtime CPU dispatch for the temporary x86_64 compile context |
| `0004-runtime-apex-protobuf.patch` | `external/protobuf` | Permit the linker-specific protobuf library in `com.android.runtime` |
| `0005-minigbm-amdgpu-backend.patch` | `external/minigbm` | Include the AMDGPU backend in the generic Minigbm build used by BOOT28 |

The HWC3 patch was applied only after the companion preparation tool verified
the source and frozen AIDL hashes. Its host mock regression suite passes. The
Android target build is still in progress; none of these patches imply a
successful PS4 hardware test.

Operator commands below use Fish syntax:

```fish
set -gx AOSP "$HOME/GB01/aosp17-clean"
set -gx PROJECT "$HOME/BOOT28-work/boot28-findings"
git -C "$AOSP/external/drm_hwcomposer" apply "$PROJECT/patches/aosp17/0001-ps4-legacy-kms-hwc3.patch"
git -C "$AOSP/build/soong" apply "$PROJECT/patches/aosp17/0002-x86_64-jaguar-variant.patch"
git -C "$AOSP/device/google/cuttlefish" apply "$PROJECT/patches/aosp17/0003-cuttlefish-jaguar-build-context.patch"
git -C "$AOSP/external/protobuf" apply "$PROJECT/patches/aosp17/0004-runtime-apex-protobuf.patch"
git -C "$AOSP/external/minigbm" apply "$PROJECT/patches/aosp17/0005-minigbm-amdgpu-backend.patch"
```
