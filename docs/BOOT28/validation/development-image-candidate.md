# Offline development image candidate

An independent Android 17 Ruby image candidate was assembled at:

`/home/majorxghost/BOOT28-work/android17-generated/boot28-development-image-candidate-001/BOOT28-development.raw`

It starts from `GB01-android-BOOT28-HWC3-GBVENDOR.raw` and replaces only `system_a`, `vendor_a`, and `vbmeta_a`. The system partition contains the rebuilt Android 17 runtime APEX and Jaguar bootstrap linker. The vendor partition contains the rebuilt Minigbm allocator, Stable-C mapper, legacy gralloc and AIDL allocator candidate while retaining the Mesa GBM library and linear allocation default.

## Verification

- Candidate size: 19,786,646,016 bytes.
- Candidate SHA-256: `49791106f6ac4ae09cdf045515c1379d1ffb812b168e3cfa08af0d4089235e16`.
- `lpdump` metadata matches the preserved HWC3 super image.
- `lpunpack` readback hashes match both replacement images and all four unchanged logical partitions.
- AVB verification passes for the development signature, replacement system/vendor hashtrees, and retained boot, init_boot, pvmfw, vendor_boot, product, system_dlkm, system_ext and vendor_dlkm descriptors.
- Every byte outside the three explicitly replaced partition ranges matches the source image.
- No physical PS4 storage was opened or written.

The full machine-readable record and AVB log are in the output candidate's `candidate.json` and `avb-verify.log`. The reproducible assembler is [`assemble-boot28-development-image.py`](../../../scripts/assemble-boot28-development-image.py).

## Trust and runtime status

`vbmeta_a` is signed by a project-local development key with verity descriptors retained. The key is stored outside the repository at `/home/majorxghost/.config/boot28/development-signing/avb-rsa4096.pem`; it must not be committed. This confirms offline image integrity under that key, not that the PS4 boot chain trusts it. Do not call this production-signed, hardware-trusted, bootable, or hardware-validated.

The candidate has not been booted. Android runtime startup, APEX activation on the target, HWC3 registration, linker namespace behavior, RadeonSI/RADV acceleration, Ruby desktop startup, applications, and PS4 display/peripheral acceptance remain unverified. Keep the original image, Mesa-GBM vendor candidate, and linear allocator snapshot unchanged.
