# QEMU runtime check: development candidate 003

Candidate 003 was tested from a read-only raw backing image with a separate scratch overlay, no network, and no physical PS4 storage. Image SHA-256: `4f5f1135423039ed085c66a499caea61255e40602b597e412a300c15042cd542`.

The first run used the wrong `androidboot.vbmeta.size` and failed AVB. With the AVB structure size set to 6,720 bytes (the padded file is 8,192 bytes) and the candidate's digest, libfs_avb returned success. The guest mounted the updated system and physical `GBVENDOR` filesystems. The physical partition update is needed because Ruby's init mounts that GPT partition as `/vendor`.

The updated system contains the Android 17 runtime APEX, Jaguar-compatible bootstrap linker, and four Android 17 runtime APEX Bionic bootstrap libraries. On a QEMU host-CPU run, execution passed the prior bootstrap `libc` SIGILL and then faulted in the original Ruby `libcrypto.so` on a VPCLMULQDQ instruction. On an AMD family 16 QEMU CPU model that activates the existing Jaguar ISA emulator, execution reached Ruby's original `init` and faulted on AVX2 `vextracti128`, which the emulator does not implement. These are failed boot attempts, not Android runtime acceptance.

The current next step is a targeted Jaguar rebuild of Android `init`. The isolated Android 17 graph was regenerated with the exact release-tag commits for `bootable/recovery`, `system/memory/lmkd`, and `external/libxml2`, needed in the selected `init` dependency closure. A scoped Ninja build of `system/bin/init` is underway. It has not yet established a successful compile.

The private AVB signing key remains outside the Git repository. Candidate images, generated build output, VM overlays, and raw logs remain outside Git; only reproducible source changes and summarized evidence belong in this repository.
