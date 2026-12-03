# QEMU runtime candidate 007

Candidate 007 is the offline image with the Android 17 Jaguar-built
`/system/lib64/libcrypto.so` staged in the system EROFS image. Its raw image
SHA-256 is
`c7b8714461a172750eb8f1b44254dc760007dc8e64ad3fb83d9eab288575ba7d`.
Assembly completed, LP metadata was checked, and the signed vbmeta image
verified with the project development AVB key. No physical storage was
written.

The first QEMU observation used the Jaguar-shaped CPU model with SHA-NI and
other newer features masked. It passed first-stage init, created the logical
partitions, verified and mounted system, vendor, product, system_ext and
kernel module partitions through dm-verity, and mounted `/oem`. Second-stage
init opened the SELinux policy and began compiling it. The 180-second
host-side observation timed out at that point without the previous
`SHA256RNDS2` fault.

An extended observation reached the end of SELinux policy compilation. The
`secilc` child received `SIGILL`; init then failed to open the policy and
rebooted. During fatal handling, init also received `SIGILL` in
`liblzma.so` at offset `0xc04a`. Disassembly of the carried
`/system/lib64/liblzma.so` at that exact offset shows `vpbroadcastd`, an AVX2
instruction unsupported by the Jaguar CPU. This explains the secilc/policy
failure path and identifies the next concrete replacement: the Android 17
Jaguar-built `liblzma.so` from the existing target output. Candidate 007 is
not boot accepted.

Evidence is in `/home/majorxghost/BOOT28-work/android17-generated/`:

- `boot28-development-image-candidate-007/candidate.json`
- `qemu-candidate-007-probe-001/result.json` and `serial.log` (180-second
  timeout)
- `qemu-candidate-007-probe-002/result.json` and `serial.log` (extended run)

These large image and probe artifacts remain outside Git.
