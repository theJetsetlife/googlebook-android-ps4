# Candidate 011 OpenCV crash and development logging

Observed 2026-12-03. Candidate 011 remains an offline QEMU artifact. The raw
candidate hash is `0d8bfafc9b29f48f0b8f14161c611834b82d9c2b0c5fa94476abedb8a1805ed9`;
the diagnostic invocation records a read-only raw backing image and
`physical_storage_written: false`.

## OpenCV camera-provider failure

The repeated camera-provider failure is inside the OpenCV initialization used
by Ruby's `libcros_ml_core_internal.so` (Build ID
`088ba4dffbce46d0fc5ef46dcf6a1fdf`, SHA-256
`a400cbaac9571b83cb7e6ad554406a7da91c483b737d09b8a2af52a3f7399871`). The
library reports OpenCV 4.13.0 and a compiled AVX CPU baseline. Its error path
reports that a required baseline feature is unavailable, then intentionally
writes to null in `cv::error()` because the break-on-error flag is active. The
SIGSEGV is therefore the secondary failure; the OpenCV baseline rejection is
the initiating error.

The exact rejected feature is still unknown. In GDB probe 003, hardware
breakpoints at the inferred OpenCV CPUID, XCR0 and baseline-check addresses did
not trigger. GDB reported that it could not inspect while the target was
running. After shutdown, the extracted userdata image contained zero-byte
`tombstone_00` files, so it supplied no register context. This run therefore
did not capture the CPUID registers, XCR0, or OpenCV's first missing feature
identifier.

The QEMU CPU model did not explicitly disable AVX, and the kernel reported
AVX xstate support. Those facts do not prove the CPUID and XCR0 values seen by
the OpenCV library. The cause could still be a QEMU CPU exposure issue, kernel
state configuration, OpenCV feature detection, or a vendor-library assumption.
Do not change the Jaguar feature mask or claim a Jaguar CPU-reporting fix until
the rejected feature and runtime values are captured.

## SELinux development mode

Candidate 011's runtime reports `ro.build.type=user` and
`ro.build.tags=release-keys`. Its captured QEMU boot arguments did not include
`androidboot.selinux=permissive`; AVC records show `permissive=0`, so the run
was enforcing. This candidate has not been tested with the requested
development permissive mode.

Android 17 init's `StatusFromProperty()` recognizes
`androidboot.selinux=permissive`, but `IsEnforcing()` only uses that value when
`ALLOW_PERMISSIVE_SELINUX` is enabled. The AOSP init build definition enables
that flag for debuggable products. Do not assume that adding only a kernel
argument will change this `user` candidate. The development boot needs a
debuggable init build that honors the explicit boot argument, followed by a
runtime check of `/sys/fs/selinux/enforce` and the `getenforce` result. Keep
that behavior limited to the development boot configuration. The final
release must boot and remain enforcing.

The `init` in Candidate 011's system image is an Android 37 x86-64 executable,
Build ID `fd2785b4bd5d1070ddf570d66a4fafaf`, SHA-256
`2151387fc931dbd861237509584265cb08509ff0371b7086704bd5ca65028cf4`. The
candidate system properties identify a `user` build; replacing this init with
one built from the available AOSP userdebug tree is a compatibility change and
must be exercised in a separate candidate while Candidate 011 remains intact.

## Persistent AVC and boot logging

Candidate 011 serial output contains SELinux AVC denials, including the
`/dev/ttyS0` console denial, while the OEM `gbrunch.persistlogs` service exits
with status 1 and its GBLOG mount fails. Thus AVCs were captured in the QEMU
serial log, but persistent device-side logging has not been validated. Keep a
kernel `dmesg`/serial capture in addition to Android log buffers until testing
proves the audit messages are present in `logcatd`'s output.

The synchronized Android 17 source already provides `logcatd`. Its init rules
start it after persistent properties load and write rotated, all-buffer logs
to `/data/misc/logd/logcat`. The development configuration should enable
`persist.logd.logpersistd=logcatd` after `/data` is mounted, collect all
buffers, and choose a bounded rotation size suitable for the userdata budget.
Validate the file, AVC contents, rotation and survival across a development
reboot. Do not rely on the failed GBLOG shell logger as the only copy.

## Probe and boot status

GDB probe 003 used one TCG vCPU and no virtual GPU. Its QEMU process exited
after it was stopped; `boot_acceptance_established` is false. The
GDB probe does not validate Virtio graphics, physical PS4 scanout, AMDGPU/DCE8,
or desktop acceleration. Candidate 011 remains unchanged. Its prior bounded
Virtio probe reached HWC3, allocator, Zygote, SurfaceFlinger and SystemServer
activity, but did not reach `sys.boot_completed`; see
[`crypto-runtime-candidate-011.md`](crypto-runtime-candidate-011.md).

An earlier ADB diagnostic accidentally directed its QEMU drive argument to an
existing `long-002/scratch.qcow2` overlay instead of the newly created probe
overlay. This changed that disposable diagnostic overlay. Candidate 011 was
opened as a read-only backing image and its SHA-256 was rechecked afterward;
the candidate raw remained unchanged. Later GDB probes used their own
per-probe overlays.

## Full development image rebuild

The current instruction is to rebuild the complete Android image as a
debuggable development build, while retaining the Googlebook/Ruby desktop and
PS4-specific stack. The synchronized AOSP tree provides the
`aosp_cf_x86_64_pc` Cuttlefish product, but no Googlebook/Ruby Android product
definition has been identified in that tree. Building the stock Cuttlefish
product would not satisfy the desktop requirement. The next build batch must
therefore define or recover the BOOT28 product integration, retain the Ruby
desktop assets and PS4 HALs, and build the resulting full image as `userdebug`.
Candidate 011 remains the unchanged recovery baseline. No full-image rebuild
has started yet.

## Next implementation checks

1. Build or obtain a compatible debuggable Android 17 `init` and verify its
   `ALLOW_PERMISSIVE_SELINUX` build configuration before placing it in an
   isolated development candidate.
2. Add `androidboot.selinux=permissive` only to the development boot arguments;
   verify the effective mode at runtime and confirm AVC messages remain in the
   audit/log buffers.
3. Enable AOSP `logcatd` after `/data` is mounted, retain all buffers with
   bounded rotation, and verify persisted AVCs across reboot.
4. Capture OpenCV's exact rejected feature ID, CPUID values and XCR0 using a
   debugger method that stops the guest before the `cv::error()` null write.
5. Keep final-release SELinux enforcement, physical HDMI output and PS4 GPU
   acceleration as separate acceptance gates.
