# BOOT28 Android 17 security HAL candidates

Status: candidate integration on healthy storage; not installed on the PS4 and not runtime verified.

## Recovered source and builds

The required Android 17 source was retrieved from the operator-designated checkout at `/run/media/majorxghost/276eaec5-e001-40ca-a909-7eab06b48e7b1/android17/`. Missing individual platform repositories were fetched into the healthy BOOT28 workspace; no full Android tree was downloaded for this work.

| Repository | Revision |
| --- | --- |
| `hardware/interfaces` | `0162af698935100a590b7359581ac8b1b80693e5` |
| `system/gatekeeper` | `5b5e75b5bda9fccbc3132e9624cb25286babdaac` |
| `system/keymaster` | `f9007833c668b90f0c0f9b78808788cb86275113` |
| `external/scrypt` | `958140511cebc42a79e9eec852a4f7dfa2bd2755` |
| `system/libcppbor` | `2f12c70f4d829342814df74ab97412ad25735ef5` |
| `external/boringssl` | `0cd1f6a94b670e6b61af95a06e71e690ae8e3262` |

The AOSP C++ KeyMint reference service was built at API 37, implementing KeyMint V4 at SOFTWARE security level, SecureClock V1, SharedSecret V1, and RKP V3. Its generated VINTF fragments advertise those exact interfaces. The AOSP software Gatekeeper was built from Android 17 source. Both are x86_64 PIE executables using `/system/bin/linker64`.

Build scripts and outputs are in the healthy-workspace-only `android17-generated/` directory. The KeyMint build required the narrowly scoped `-Wno-error=inconsistent-missing-override` for legacy passthrough code warnings with the current NDK clang; it is documented in the build script. This is not a Soong product build.

## Candidate overlay

The candidate files are staged at `android17-generated/candidate-vendor-overlay/` and are not copied into the base image:

- `vendor/bin/hw/android.hardware.security.keymint-service`
- `vendor/lib64/libkeymint.so`
- `vendor/bin/hw/android.hardware.gatekeeper-service`
- VINTF fragments for KeyMint V4, SecureClock V1, Gatekeeper V1, and a consolidated SharedSecret V1 fragment
- init service definitions for the KeyMint and software Gatekeeper services

The C++ KeyMint service registers `IKeyMintDevice/default`, `ISecureClock/default`, `ISharedSecret/default`, and `IRemotelyProvisionedComponent/default`. It is a software implementation: it does not provide hardware-backed keys, secure hardware security level, or a hardware attestation claim. The software Gatekeeper is likewise nonsecure and is not backed by Trusty.

The Ruby image's Trusty Gatekeeper binary, init fragment, and VINTF fragment are listed as candidate removals to avoid two providers. The recovered BOOT28 stage-v2 vendor candidate already declares both SharedSecret instances in `gb01-sharedsecret.xml`; the candidate replaces that fragment at the same path and removes the two newly introduced duplicate fragments. Its VINTF candidate therefore contains each SharedSecret instance exactly once. The OEM init copy removes the two `gbrunch.keymint` and `gbrunch.gatekeeper` service stanzas that referenced absent OEM binaries. Existing base files remain unchanged. Existing SELinux labels cover the standard KeyMint and Gatekeeper executable paths and service names; this candidate makes no SELinux policy changes and does not relax enforcement.

## Static checks

- KeyMint service SHA-256: `efc74c0b68aff3bbe33fc1f8152dc67506278b09b9f37218c9e67b796088d862`
- `libkeymint.so` SHA-256: `e673a2e9693065e80585ad38a41313588bb88bd6aff8d49fb6d35d261f5ac2a2`
- Gatekeeper service SHA-256: `d809c0e16c497456e278aa257073844a9fa358758b5dc6af4870d76a7e036327`
- All three were built with `-march=btver2` and explicit AVX2/FMA/BMI/BMI2/ADX/SHA disables. Static disassembly found no AVX2, FMA, F16C, or AVX-512 in KeyMint or its library. Gatekeeper has AVX1 YMM mnemonics (`vmovups`, `vptest`, `vxorps`), but no AVX2/FMA/F16C/AVX-512. `VPTEST` is an AVX instruction, not an AVX2-only instruction.
- The transitive `DT_NEEDED` name check found 30 objects for KeyMint plus its library and 26 for Gatekeeper, with zero names missing from the recovered runtime files. This checks file availability only; linker namespaces and runtime load success were not checked.
- Candidate VINTF XML files parse as XML. A comparison against recovered archive manifests found and corrected duplicate SharedSecret declarations by replacing the existing BOOT28 stage-v2 fragment. `checkvintf` was not available, so full active system/vendor/ODM/APEX manifest and FCM compatibility has not been established.

## Targeted Android 17 FCM check

The recovered vendor device manifest declares `target-level="202604"`. Android 17’s `hardware/interfaces/compatibility_matrices/Android.bp` includes the 202604 framework compatibility matrix in its A17 matrix set. A targeted interface/version check against that matrix passed for all six candidate security instances:

- Gatekeeper `IGatekeeper/default` V1.
- KeyMint `IKeyMintDevice/default` V4 (matrix range V1–V5).
- RKP `IRemotelyProvisionedComponent/default` V3 (matrix range V1–V3).
- SecureClock `ISecureClock/default` V1.
- SharedSecret `ISharedSecret/default` V1 and `ISharedSecret/gatekeeper` V1; both are admitted by the matrix’s `.*` instance pattern.

Matrix source SHA-256: `compatibility_matrix.202604.xml` `7520169c1cba424847daa97f3301a8b7bb25aba9556437f37d5eb36a9196ccc2`. This is a narrow check of the listed HAL names, instances, and version ranges. It does not validate merge semantics, all other HALs, system/product/ODM/APEX fragments, properties, kernel requirements, or SELinux, and is not equivalent to `checkvintf`.

## Required verification

Before image acceptance, run `checkvintf` against all active manifests and compatibility matrices; verify init startup, SELinux labeling, service registration, Gatekeeper persistence, and KeyMint storage behavior on the target; then exercise boot and keystore operations on PS4 hardware. These results are not claimed here. The software security services do not satisfy any requirement for hardware-backed credential storage or attestation.
