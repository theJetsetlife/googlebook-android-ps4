# QEMU runtime candidate 006

Candidate 006 is an offline development image with SHA-256
`4c3061b73ff09247d7a4c2d7f30440bc32f0c0d32472a3cbe5e6f0d18442b3c9`.
The full raw candidate check passed, LP metadata matches the preserved
candidate, and `avbtool verify_image` accepted the new vbmeta signature and
all changed and retained descriptors. The assembler verified that bytes
outside the system, vendor, GBVENDOR, init_boot, and vbmeta ranges were
unchanged. No physical storage was written.

The Jaguar-shaped QEMU run passed kernel startup and Android first-stage init.
It created the logical partitions, verified and mounted the system and vendor
EROFS images through dm-verity, and mounted the other configured partitions.
Second-stage init then faulted in `libcrypto.so` at offset `0x1357eb` on the
SHA-NI instruction `SHA256RNDS2`. QEMU remained at the resulting kernel panic
until the 180-second observation timeout. This is a failed runtime probe, not
boot acceptance.

The faulting file in this candidate's system tree has SHA-256
`0ee96c7e0cb1ffca5520d2eaca02b4fa2ccff5a8fcb753a491e85555a91c9f2a`. The
regenerated Android 17 Jaguar graph already contains a different
`libcrypto.so` at
`aosp-graph-isolated/out/target/product/vsoc_x86_64_only/system/lib64/libcrypto.so`
with SHA-256
`8cf21f245e8e2f78cf72bbaee43e4212dc042c1239b574e822a56913f516c628`. Both
libraries have SONAME `libcrypto.so` and depend on `libc.so`, `libm.so`, and
`libdl.so`. The latter's Ninja compile command includes `-march=btver2` and
does not include `-msha`; the former is the Ruby-system copy retained when the
candidate system tree was initially assembled. The next candidate stages the
Jaguar-built library while preserving the target file's ownership, mode, and
SELinux label, then repeats the image and QEMU checks.

QEMU's CPU-model expansion for the exact probe command reports `sha-ni=false`
and `avx2=false`, confirming the instruction mask is active. In the pinned
BoringSSL source, `CRYPTO_is_x86_SHA_capable()` returns true unconditionally
when compiled with `__SHA__`; the carried Ruby library's original compiler
flags are unavailable. This points to the carried library's build-time feature
selection as the next compatibility check if the Jaguar-built replacement
still faults.

Probe artifacts and the writable QEMU overlay remain outside Git. The harness
records the timeout without treating it as a successful boot.
