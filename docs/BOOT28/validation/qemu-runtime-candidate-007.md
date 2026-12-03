# QEMU runtime candidate 007

Candidate 007 is the offline image with the Android 17 Jaguar-built
`/system/lib64/libcrypto.so` staged in the system EROFS image. Its raw image
SHA-256 is
`c7b8714461a172750eb8f1b44254dc760007dc8e64ad3fb83d9eab288575ba7d`.
Assembly completed, LP metadata was checked, and the signed vbmeta image
verified with the project development AVB key. No physical storage was
written.

The QEMU probe used the Jaguar-shaped CPU model with SHA-NI and other newer
features masked. It passed first-stage init, created the logical partitions,
verified and mounted the system, vendor, product, system_ext and kernel module
partitions through dm-verity, and mounted `/oem`. Second-stage init opened the
SELinux policy and began compiling it. The 180-second host-side observation
timed out while the emulator was at this step. Unlike candidate 006, this log
contains no `SHA256RNDS2` fault or kernel panic. The probe did not reach a
boot-complete state, so this is evidence that the earlier crypto fault is
cleared, not Android boot acceptance.

The remaining runtime question is whether policy compilation and subsequent
second-stage initialization complete. Repeat with an extended observation
window and retain the candidate's read-only raw backing plus a fresh writable
QEMU overlay.

Evidence is in `/home/majorxghost/BOOT28-work/android17-generated/`:

- `boot28-development-image-candidate-007/candidate.json`
- `qemu-candidate-007-probe-001/result.json`
- `qemu-candidate-007-probe-001/serial.log`

These large image and probe artifacts remain outside Git.
