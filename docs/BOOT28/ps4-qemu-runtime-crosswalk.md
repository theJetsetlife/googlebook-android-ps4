# QEMU Runtime to Native PS4 Crosswalk

This crosswalk maps the final functional QEMU runtime (`candidate024q-virgl-010`)
to the PS4 implementation. QEMU results establish software behavior only; they
do not establish PS4 hardware boot completion.

| Runtime area | QEMU implementation/evidence | Native PS4 implementation | State |
| --- | --- | --- | --- |
| Jaguar userspace | Candidate 010 replaces Ruby `libcrypto`, `libssl`, `libz`, and `libhwui` with Jaguar-compatible builds. The `libhwui` binary preserves Ruby's JNI/frame-info contract. | The native candidate uses candidate 010 as its system-image baseline, retaining those shared runtime fixes. The native GPU stack is supplied separately in GBVENDOR. | Carried forward; no second Android rebuild needed. |
| Graphics | VirGL GBM, Gallium, Minigbm, EGL/GLES and Vulkan artifacts; `--virtio-gpu-gl`. | Native Mesa 26.3.1 for AMDGPU/Liverpool, legacy-KMS HWC3, Minigbm AIDL/stable-C mapper, overlays disabled and linear scanout. These libraries are in the physical GBVENDOR image. | Native libraries assembled; GBVENDOR readback verified. |
| Init and suspend | QEMU init sets `ro.hw_timeout_multiplier`; QEMU awake variant holds a session wake lock to avoid a QEMU virtio queue stall after emulated suspend. | `init.boot28-qemu.rc` is inert. `init.boot28-ps4.rc` imports `/oem/init.gbrunch.rc` and clears the unsupported Perfetto VSOCK relay. No emulator-wide wake lock or timeout multiplier is installed. | Correctly excluded as emulator-only. |
| ADB transport | Probe uses `--adb-vsock-cid 3`. QEMU's empty ADB address property falls back to TCP plus VSOCK. | Userdebug sets `ro.debuggable=1`, keeps `ro.secure=1`, stages the operator key and requests TCP/5555. The PS4 vendor init rule now explicitly sets `service.adb.listen_addrs=tcp:5555`, avoiding the VSOCK fallback. | Source and vendor image updated; hardware reachability awaits one full native boot. |
| Camera startup | The two Ruby camera provider services are prevented from restart-looping on Jaguar-incompatible OpenCV binaries. | The same vendor init overlays remain in the PS4 GBVENDOR image; camera providers do not auto-start into the known crash path. | Shared Jaguar runtime safeguard carried forward. |
| Kernel and handoff | QEMU boots its own kernel/initramfs directly and includes emulated virtio devices. | PS4 uses the ACK 6.18.21 build-5 kernel, the native initramfs/fstab, and the GoldHEN recovery-v2 loader reading four files from FAT32 EFI-SYSTEM. Config enables AMDGPU, USB storage/UAS, USB HID and native HCI/network drivers; VSOCKETS and Virtio GPU are disabled. Generic virtio block/net/input drivers remain compiled but have no PS4 devices to bind. | Kernel, boot files and native layout staged; no full native boot after build 5 yet. |
| Storage | QEMU uses virtio block and a bounded synthetic userdata disk. | The HDD retains its expanded userdata filesystem (984,755,470,336-byte partition); first-stage init maps physical GBVENDOR to `/vendor` and GBRUNCH to `/oem`. | Partition identities and targeted readbacks verified. |
| Input/network | QEMU uses virtio input/tablet, user networking and host-side port forwarding. | PS4 uses physical USB HID and Ethernet; ADB listens on TCP rather than QEMU VSOCK. | Kernel/product paths are configured; physical enumeration and Android boot completion remain to be observed. |
| Diagnostics | UART, VNC and QMP are QEMU harness capture facilities. | Native collection uses logpersist on GBLOG plus the single-run ADB capture script. The PS4 loader itself remains the hardware handoff. | QEMU capture plumbing correctly omitted. |

## Current native candidate

Candidate `BOOT28-PS4-ANDROID-RUNTIME-BUILD5-NATIVE-INIT-FIX1` uses kernel
SHA-256 `2d0945b124dd32b740f92b8df6b6bca5c3afe6897bf9bffd2f33578ccd5e9aaf`.
The previous candidate GBVENDOR payload was
`73a17e6a265504e0af37d228677666997e7a394efbfbb734e85bc543e9a01ee5`; this
crosswalk change replaces its ADB init rule and regenerates GBVENDOR plus the
assembled raw candidate. EFI-SYSTEM and GBRUNCH are unchanged by that ADB rule. The regenerated PS4 raw candidate SHA-256 is `2e358b90bd2c25b3155003ae7bef864d08ad87b4e2ca95fc962f114c804d379f`, and HDD GBVENDOR readback SHA-256 is `a076218215d55e71322b566540f7cd53af8489094c5960c92e6f2ea1c3545772`.

Native boot acceptance remains a single integrated milestone: reach
`sys.boot_completed=1`, keep `system_server` alive, confirm SurfaceFlinger/HWC3
and display scanout, verify network ADB over Ethernet, then confirm the Ruby
desktop is responsive. The previous build-2 native log is diagnostic evidence,
not acceptance evidence for build 5.
