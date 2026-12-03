# BOOT28 Candidate 011: Jaguar crypto pair and bounded QEMU boot

Observed 2026-12-03. This candidate is an offline artifact assembled on the
internal SATA filesystem at
`/run/media/majorxghost/276eaec5-e001-40ca-a909-7eab06b48e7b1/`. No raw block
device or physical PS4 storage was opened for writing. Candidate 010 and the
original image remain unchanged.

## Crypto runtime integration

The independent BoringSSL build completed 423 actions from revision
`6f172f68409721f9e895a6c48d19f021690abbb7` with `-march=btver2`. Candidate 011
replaces `system/lib64/libcrypto.so` and `system/lib64/libssl.so` together and
retains the existing Ruby runtime APEX, bootstrap linker and other system
libraries.

- `libcrypto.so` SHA-256:
  `a2a00a9cc24cf5adc5abed1152aa8872045f618693fe289ac269821f9b6cfede`
- `libssl.so` SHA-256:
  `7f7530bbf905fb2c3c2f2d4157bbc5a1985ee781bad013e4382b91528a6331ee`
- The scoped import audit finds providers for all 438 symbols imported by
  Ruby's `libopenssl.dylib.so` and all 387 imported by Ruby's `libssl.so`,
  including requested symbol versions.
- The staged files in the EROFS tree match those hashes and retain uid/gid
  `0:0`, mode `0644`, and SELinux label `u:object_r:system_lib_file:s0`.
- The resulting EROFS filesystem passes `fsck.erofs`. Its hashtree passes
  `avbtool verify_image`.

This establishes the tested imports and boot path only. It does not prove every
private ABI interaction or all runtime feature-dispatch paths.

## Candidate assembly and integrity

The assembled development image is
`/run/media/majorxghost/276eaec5-e001-40ca-a909-7eab06b48e7b1/BOOT28-assembled-candidate-011/BOOT28-development.raw`.
Its SHA-256 is
`0d8bfafc9b29f48f0b8f14161c611834b82d9c2b0c5fa94476abedb8a1805ed9` and its
size is 19,786,646,016 bytes. The signed vbmeta digest passed to the QEMU
probe is
`484355f366ae7e8bd9f26f1fe502e314b33ad61f8416ef46cdc7042b43609660`.

The existing image assembler passed its readback checks:

- The signed vbmeta verifies with the local development key, flags remain zero,
  and the changed plus retained AVB descriptors verify.
- `lpdump` metadata matches the preserved HWC3 super image.
- `lpunpack` readback hashes match the system and vendor images and all retained
  logical partitions.
- GBVENDOR passes `fsck.erofs` and fits its partition extent.
- Every raw-image byte outside the assembler's declared system/vendor/
  GBVENDOR/vbmeta ranges matches Candidate 010.
- The assembled image preserves the 19,786,646,016-byte raw layout.

Build records are in `candidate.json` and `avb-verify.log` beside the image.
The system partition and its intermediate EROFS image, signed vbmeta inputs,
and build logs are in the sibling `BOOT28-system-crypto-candidate-011` and
`BOOT28-vbmeta-candidate-011` directories.

## QEMU Virtio DRM probe

The bounded probe used the already-built guest kernel with Virtio GPU and a new
QCOW2 overlay over Candidate 011. The backing image was read-only. It used QEMU
TCG with an emulated AMD family 16 CPU, so this is Android userspace integration
evidence, not PS4 GPU or performance evidence.

The invocation and result are in
`/run/media/majorxghost/276eaec5-e001-40ca-a909-7eab06b48e7b1/BOOT28-qemu-probe-candidate-011/`.
The serial log SHA-256 is
`07693f10df521e754b49066836c90b54cb4e0dcf4fd12c33b85fc727504a78ee`.
The guest reached approximately 238 seconds before the 240-second observation
timed out. The result records a null QEMU exit code and
`boot_acceptance_established: false`.

Observed improvements and service starts:

- The previous `OPENSSL_sk_sort_and_dedup` linker error does not appear in the
  complete Candidate 011 serial log.
- `early_system_aconfigd_platform_init`, `system_aconfigd_platform_init`,
  `system_aconfigd_socket_service`, `mainline_aconfigd_init`, and
  `mainline_aconfigd_socket_service` each exited with status 0.
- Virtio GPU initialized at 3.187 seconds. The vendor graphics allocator,
  `vendor.hwcomposer-3`, Zygote, SurfaceFlinger, and BootAnimation started.
  SurfaceFlinger found the composer, allocator, and `mapper/minigbm` interfaces.
- No exit or received-signal message for the allocator, HWC3 service, Zygote,
  SurfaceFlinger or the observed `system_server` process appears during the
  bounded log. SystemServer-context Binder lookups were recorded at 206–210s.
- SELinux remained enforcing (`permissive=0`).

Remaining failures in this run:

- No `sys.boot_completed` property was observed.
- BootAnimation received an SELinux `execmem` denial at 172.069s.
- Both `vendor.camera.provider-usb` and
  `vendor.camera-provider-2-7-legacy-wrapper` repeatedly received SIGSEGV.
- `traced`, `timberslide`, and `suspend_notification_service` continued to exit;
  repeated requests for unavailable framework/desktop interfaces also remain.
- The logged Jaguar emulator counter reached 24,117,248 at 211.270s. This is an
  aggregate emulator count, not per-process accounting or native Jaguar
  performance.

This validates progress through APEX activation, the aconfigd initializers,
allocator registration, HWC3 startup, SurfaceFlinger startup, and SystemServer
Binder activity in a virtual display setup. It does not establish stable
SystemServer operation through boot completion, Ruby desktop initialization,
physical HDMI output, PS4 AMDGPU/DCE8 scanout, or hardware acceleration.

## Reproduction notes

The image assembler originally required a Btrfs reflink and could not write an
output on another filesystem. It now asks `cp --reflink=auto --sparse=auto` to
use reflinks when available and fall back to copying otherwise. Python syntax,
CLI help, and `git diff --check` passed; the modified assembler then produced
this candidate and completed all of its built-in validations on the ext4 SATA
filesystem. Output selection respected available space: 14 GiB free on NVMe
and 233 GiB free on the SATA volume at the start of image assembly.

No kernel rebuild was required for the crypto integration. No physical PS4
acceptance is claimed.
