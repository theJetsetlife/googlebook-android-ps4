# Offline development image candidate

Candidate 002 was superseded after QEMU exposed an instruction fault in the original Ruby bootstrap Bionic libraries. Candidate 003 stages the Android 17 runtime APEX's Jaguar-compatible Bionic libraries together with the runtime APEX and bootstrap linker. The current offline candidate is:

`/home/majorxghost/BOOT28-work/android17-generated/boot28-development-image-candidate-003/BOOT28-development.raw`

It starts from `GB01-android-BOOT28-HWC3-GBVENDOR.raw` and replaces `system_a`, logical `vendor_a`, physical `GBVENDOR`, and `vbmeta_a`. Updating both vendor locations keeps the AVB logical partition consistent and makes the rebuilt vendor filesystem available to the GBRUNCH mount path. The system partition contains the rebuilt Android 17 runtime APEX and Jaguar bootstrap linker. The vendor EROFS contains the rebuilt Minigbm allocator, Stable-C mapper, legacy gralloc and AIDL allocator candidate while retaining the Mesa GBM library and linear allocation default.

## Verification

- Candidates 001 and 002 remain preserved as independent artifacts.
- Candidate size: 19,786,646,016 bytes.
- Candidate SHA-256: `4f5f1135423039ed085c66a499caea61255e40602b597e412a300c15042cd542`.
- `lpdump` metadata matches the preserved HWC3 super image.
- `lpunpack` readback hashes match both replacement images and all four unchanged logical partitions.
- AVB verification passes for the development signature, replacement system/vendor hashtrees, and retained boot, init_boot, pvmfw, vendor_boot, product, system_dlkm, system_ext and vendor_dlkm descriptors.
- The raw EROFS for the physical GBVENDOR partition passes `fsck.erofs` and fits the GPT extent.
- Every byte outside the four explicitly replaced partition ranges matches the source image.
- No physical PS4 storage was opened or written.

The full machine-readable record and AVB log are in the output candidate's `candidate.json` and `avb-verify.log`. The reproducible assembler is [`assemble-boot28-development-image.py`](../../../scripts/assemble-boot28-development-image.py).

## Trust and runtime status

`vbmeta_a` is signed by a project-local development key with verity descriptors retained. The private key is stored outside the repository, is owner-readable only, and the signing script rejects key paths inside the Git worktree. This confirms offline image integrity under that key, not that the PS4 boot chain trusts it. Do not call this production-signed, hardware-trusted, bootable, or hardware-validated.

QEMU verified AVB successfully and mounted the changed system and physical `GBVENDOR` partitions. Replacing Ruby's original bootstrap Bionic libraries moved execution past the earlier `libc` SIGILL. Under an emulated AMD family 16 CPU, startup currently faults in Ruby's `init` on an AVX2 `vextracti128` instruction that the existing kernel emulator does not implement. The Jaguar `init` rebuild is in progress. This is not a successful Android boot. APEX activation on real hardware, HWC3 registration, linker namespace behavior, RadeonSI/RADV acceleration, Ruby desktop startup, applications, and PS4 display/peripheral acceptance remain unverified. Keep the original image, Mesa-GBM vendor candidate, linear allocator snapshot, and prior candidates unchanged.
