# Candidate 010 Virtio DRM probe and crypto preparation

Observed 2026-12-03. These are host VM results, not PS4 graphics acceptance.

## Virtual graphics probe

The already-built guest kernel enabled `CONFIG_DRM_VIRTIO_GPU=y` and
`CONFIG_DRM_VIRTIO_GPU_KMS=y`. QEMU 11.1.3 loaded the matching locally extracted
Virtio display modules. The probe used the existing family-22 CPU configuration
and a new disposable QCOW2 overlay. No physical disk was written.

The prepared `console-backing/BOOT28-development.raw` was compared with Candidate
010 across its complete length. Only the 1 MiB chunk beginning at byte
19086180352 differed, wholly inside GBRUNCH (bytes 19070451712–19137560576).
Its partition links retain Candidate 010's vbmeta. The crypto pair was unchanged
in this probe, so the known aconfigd link failure remains reproducible.

Evidence under `~/BOOT28-work/android17-generated/qemu-virtio-validation-010/`:

- `probe-inputs-001/provenance.json`: backing comparison and prior invocation.
- `probe-001/invocation.json`: complete command, kernel/initramfs hashes and AVB digest.
- `probe-001/serial.log`: SHA-256 `18fe7954c437a512f11f3b74a8f206d739361869f2db13f3ef3e4d61464a30bf`.
- `probe-001/result.json`: observation ended at the configured 180-second timeout.
- `probe-002`: no guest boot occurred; QEMU was invoked without its extracted
  module directory and rejected `virtio-gpu-pci` as an unknown device. This is a
  host invocation failure, not a graphics result.
- `probe-003/invocation.json`, `probe-003/serial.log`, and `probe-003/result.json`:
  corrected 240-second observation completed by reaching the configured timeout.
  The result records `timed_out: true`, a null QEMU exit code, and no boot
  acceptance. The final serial log reached approximately 237 guest seconds.

Guest observations:

- Virtio GPU initialized at 3.514s. Console diagnostics listed `card0` and
  `renderD128`.
- Allocator PID 386 started at 63.245s; the Binder service listing includes
  `android.hardware.graphics.allocator.IAllocator/default`.
- Zygote PID 377 started at 62.614s and SurfaceFlinger PID 459 at 68.519s.
- SurfaceFlinger requested `bootanim` at 82.221s. Boot animation later looked up
  the allocator and Minigbm mapper.
- No exit or received-signal message for allocator, SurfaceFlinger or Zygote
  occurred in the captured observation. This supports the missing-DRM explanation
  for the earlier restart loop; it does not prove sustained rendering.
- SELinux denials retain `permissive=0`. BootAnimation encountered an `execmem`
  denial at 173.795s, requiring investigation of the selected rendering path.
- `aconfigd-system` still cannot resolve `OPENSSL_sk_sort_and_dedup`.
- Other services continue failing, including `traced`, `timberslide`, and services
  requiring unavailable desktop GSC interfaces. No boot-complete or stable
  SystemServer result is established.
- The last recorded global emulator counter was 19,922,944 at 175.029s. This is
  neither a per-process count nor physical Jaguar performance evidence.
- The probe-003 serial log also shows repeated lookups for unavailable
  desktop and framework services, a crashing `vendor.camera.provider-usb`, and
  `timberslide` exiting. These failures remain separate from the observed
  graphics service startup. No claim of SystemServer stability or boot
  completion is made.
- The completed probe-003 log contains no `sys.boot_completed` property and no
  SystemServer startup message. It again shows the unresolved
  `OPENSSL_sk_sort_and_dedup` lookup and repeated camera provider crashes. The
  longer timeout therefore does not advance the boot-completion result.

## Completed crypto build and import audit

The isolated BoringSSL build completed 423 actions from revision
`6f172f68409721f9e895a6c48d19f021690abbb7`. Existing build rules use `-march=btver2`
and the upstream `BORINGSSL_TEMPORARY_NO_CXX_RUNTIME` option.

- New libcrypto SHA-256: `a2a00a9cc24cf5adc5abed1152aa8872045f618693fe289ac269821f9b6cfede`.
- New libssl SHA-256: `7f7530bbf905fb2c3c2f2d4157bbc5a1985ee781bad013e4382b91528a6331ee`.

`android17-generated/boringssl-r2-jaguar/audit-imports.py` records a reproducible
import comparison in `abi-import-audit-001.json`. It uses Candidate 010's actual
consumers and the original Ruby libcrypto exports as the reference. All 438
crypto imports of Ruby's Rust wrapper and 387 of Ruby's libssl are provided by
the new libcrypto, including requested versions. The previous one-plus-21 missing
symbol names are present. This does not establish C++ layout, behavior, runtime
namespace compatibility or safe CPU dispatch.

The proposed candidate replaces libcrypto and libssl together. The system-image
builder now accepts omitted runtime-APEX/bootstrap-linker inputs, allowing
`--replace-file` to preserve those existing components. Existing explicit
replacement options remain supported; an empty replacement set is rejected.
Python syntax, CLI help and `git diff --check` passed; image execution is pending.

`android17-generated/boringssl-r2-jaguar/build-system-crypto-011.fish` verifies
the input image and both library hashes, refuses existing outputs, and invokes
the metadata-preserving builder. Fish syntax validation passed. `sudo -n true`
reported that authentication is required, so the operator was given this single
command. No crypto-updated image has been built or booted by this continuation.

Next: inspect that build's output, validate metadata and ELF/ISA dependencies,
sign and verify the independent candidate, and repeat the bounded VM observation.
Keep the PS4 AMDGPU/DCE8 acceptance gate separate from these Virtio results.
