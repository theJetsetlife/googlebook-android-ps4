# Potential Retry Tests

BOOT28 — Android 17 Ruby Googlebook on PS4. Updated 2026-12-02.

## Baseline

The [experimental linear AMDGPU Minigbm backend](../patches/aosp17/0005-minigbm-amdgpu-linear-backend.patch) registers AMDGPU with the existing linear DRM dumb-buffer implementation, avoiding the obsolete private Mesa DRI interface. Commit [81ee8ba](https://github.com/theJetsetlife/chromeos-ps4/commit/81ee8bafb45f3095afdd7ae70387e7de003451c1) records 42/42 successful build actions for Jaguar. See [build evidence and hashes](BOOT28/validation/minigbm-amdgpu-linear-build.json).

Compilation is verified in the report; real DRM allocation, Mesa import, scanout and Android desktop operation are not. Preserve the current candidate and recovery probe.

## Ordered hardware tests

| Test | Pass condition | Retry if unsuccessful |
| --- | --- | --- |
| Interface audit | Verify ELF dependencies, actual Composer3 AIDL version, allocator interface and Ruby stable Mapper V5 compatibility | Fix ABI mismatch before deployment; HIDL mapper 4.0 is a separate interface |
| DRM node selection | Correct AMDGPU primary/render node and permissions | Inspect driver identity, actual node and SELinux denials |
| Linear allocation | Small and 1080p RGB buffers allocate with valid size, stride and linear modifier | If CREATE_DUMB fails on render nodes or layouts are unsuitable, evaluate direct GEM fallback |
| PRIME sharing | Export DMA-BUF, import on separate fd, verify contents and lifetime | Check ownership, pitch, modifiers, memory placement and synchronization |
| Mesa import | RadeonSI EGL imports the buffer, renders a known pattern and passes readback | Diagnose format and layout requirements; verify actual renderer |
| Legacy KMS | AddFB2, modeset, page-flip completion and visible HDMI pattern | Inspect formats, pitches, fences and completion events |
| Android integration | Allocator, mapper and HWC3 register; SurfaceFlinger presents Ruby desktop | Check service logs, linker namespaces, VINTF, SELinux and runtime ABI |
| Extended coverage | RGB/YUV, CPU mapping, synchronization, RadeonSI and RADV | Isolate failures by format, plane layout and usage |
| Performance | Measured sustained 1080p60, including native and translated apps | Profile CPU emulation, memory transfers, synchronization and composition |

Record console model/southbridge, artifact hashes, actual DRM node, format, modifier, dimensions, per-plane strides and offsets, errno, renderer and logs. Aeolia, Belize and Baikal require separate validation. Do not repeat an unchanged failed test without a new hypothesis.

## Fallback: Project Churro direct GEM backend

[API 37 amdgpu-linear.patch, pinned upstream revision](https://github.com/alesimula/project-churro/blob/2bdc5371fe59f23338045805b1e02a90b1a19054/gfx/minigbm-patches/api37/amdgpu-linear.patch)

If the current dumb-buffer approach fails on render nodes, consider adapting Churro's direct AMDGPU GEM implementation. It uses GEM_CREATE, GEM_MMAP, GEM_WAIT_IDLE and PRIME import/export, avoiding private Mesa DRI entry points. It supports linear layouts and explicit VRAM/GTT placement.

Adaptation gates:

- Churro's 256-byte pitch assumptions are documented for GFX9+; validate against Liverpool/Gladius rather than copying unconditionally.
- Verify actual PS4 alignment, memory domains, scanout constraints, CPU access and RGB/YUV plane layouts.
- Adapt Churro-specific property and render-node selection to BOOT28.
- Preserve allocator/mapper handle and metadata compatibility.
- Validate allocation, sharing, Mesa import and scanout before staging a full image.

Other references: [Android TV PS4](https://github.com/odiecay/android-tv-ps4) for hardware-specific layout and display behavior, and [Gralloc Generic](https://github.com/ValentinLiu0/gralloc-generic) for a public GBM-based Mapper V5 alternative. Neither is a proven drop-in replacement for Ruby.

## Retry policy

Keep ACK 6.18.21, legacy HWC3 and current Mesa unchanged unless the test evidence identifies a defect in those components. Rebuild only affected targets. Do not restore the rejected private DRI backend by merely adding missing definitions. Preserve verified-boot and APEX trust requirements, use separate offline candidates, and do not write a physical disk without operator authorization.

Final acceptance remains physical PS4 boot, Android boot completion, hardware HDMI scanout, genuine Radeon acceleration and measured frame pacing. No such pass is claimed here.


## Deferred feature: BOOT29 Android recovery and dual-stage Fastboot

**Status:** proposed / try later, after BOOT28 desktop operation is established. This is not a BOOT28 completion gate. No implementation or hardware validation is claimed.

### Startup behavior

- Automatically boot Android 17 Ruby by default, without displaying a startup menu.
- Allow a 500 ms recovery hotkey window after USB HID keyboard initialization; detect the held Alt+R (Option+R) combination, including keys already held when input becomes available.
- Enter the standard AOSP Recovery environment if the hotkey is detected. Otherwise proceed with normal Android startup.
- Recovery must be independently bootable even if the Android system or vendor partition is damaged. Use standard AOSP recovery UI, with PS4 HDMI and keyboard navigation; retain the existing independent USB/SSH emergency recovery path.
- Recovery exposes the standard Enter fastboot option, launching AOSP userspace fastbootd. No separate startup selector is required.

### Dual-stage servicing architecture

Implement a real independent bootloader Fastboot stage and an Android 17 AOSP fastbootd stage. Reuse the PS4 payload and early boot environment where appropriate; do not assume stock phone USB gadget support.

- Bootloader Fastboot: manage authorized physical Android boot/recovery and verified-boot metadata, report supported slot capabilities, and transfer control to recovery/fastbootd. This may be a minimal Linux-based servicing stage rather than a firmware-resident implementation.
- Fastbootd: use the standard AOSP userspace implementation and liblp for supported logical partitions inside super, including system, vendor, product and system_ext.
- Standard Fastboot TCP transport over Ethernet (port 5554); investigate the device-side transport integration in both stages. Use the standard host fastboot tool, not a proprietary protocol.
- Implement the AOSP Bootloader Control Block (BCB) contract on verified dedicated Android boot-control storage. Confirm the actual partition layout before allocating or modifying misc. Preserve recovery arguments, avoid stale boot requests, and implement slot control only if the image genuinely supports it.

| Request | Intended destination |
| --- | --- |
| Normal boot / no hotkey | Android 17 |
| Alt+R during the 500 ms window | AOSP Recovery |
| adb reboot recovery | AOSP Recovery |
| adb reboot bootloader | Bootloader Fastboot |
| adb reboot fastboot | Fastbootd |
| Recovery: Enter fastboot | Fastbootd |
| fastboot reboot fastboot | Fastbootd |
| fastboot reboot-bootloader | Bootloader Fastboot |
| fastboot reboot | Android 17 |

Verify the standard getvar is-userspace distinction: no in bootloader Fastboot and yes in fastbootd. Verify boot-fastboot BCB handling and transitions in both directions, including reboot and recovery after interruption. A reliable PS4 payload re-entry or supported warm reboot path remains an unresolved prerequisite; do not assume an Android reboot will automatically re-enter the payload rather than OrbisOS.

### Safety and acceptance

- Never expose native PS4 firmware or unrelated storage to flashing. Restrict writes to explicitly authorized Android partitions on verified target devices; enforce bounds and image compatibility.
- TCP Fastboot is not intrinsically authenticated. Require physical/local authorization or an authenticated isolated servicing channel before enabling network writes.
- Preserve legitimate AVB/APEX trust, signing and recovery safeguards. No unauthorized firmware writes or automatic partition changes.
- Keep emergency USB recovery usable without Android, with authenticated SSH rather than passwordless root for general network use.
- Start with read-only queries, test transitions and recovery in offline images, then validate signed image updates, rollback/recovery behavior and physical PS4 operation before enabling production flashing.

References: [AOSP fastbootd architecture](https://source.android.com/docs/core/architecture/bootloader/fastbootd), [AOSP Fastboot protocol](https://android.googlesource.com/platform/system/core/+/main/fastboot/README.md), [existing PS4 SSH recovery scripts](../googlebook/recovery/).
