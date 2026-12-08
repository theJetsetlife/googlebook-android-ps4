# QEMU Runtime to Native PS4 Crosswalk

This crosswalk maps the final functional QEMU runtime (`candidate024q-virgl-010`)
to the PS4 implementation. QEMU results establish software behavior only; they
do not establish PS4 hardware boot completion.

| Runtime area | QEMU implementation/evidence | Native PS4 implementation | State |
| --- | --- | --- | --- |
| Jaguar userspace | Candidate 010 replaces Ruby `libcrypto`, `libssl`, `libz`, and `libhwui` with Jaguar-compatible builds. The `libhwui` binary preserves Ruby's JNI/frame-info contract. | The native candidate uses candidate 010 as its system-image baseline, retaining those shared runtime fixes. The native GPU stack is supplied separately in GBVENDOR. | Carried forward; no second Android rebuild needed. |
| Graphics | VirGL GBM, Gallium, Minigbm, EGL/GLES and Vulkan artifacts; `--virtio-gpu-gl`. | Native Mesa 26.3.1 for AMDGPU/Liverpool, legacy-KMS HWC3, Minigbm AIDL/stable-C mapper, overlays disabled and linear scanout. These libraries are in the physical GBVENDOR image. | Native libraries assembled; GBVENDOR readback verified. |
| Init, suspend and HDMI | QEMU init sets `ro.hw_timeout_multiplier`; its awake variant holds a session wake lock for QEMU virtio. | PS4 init now sets `ro.hw_timeout_multiplier=4` before service startup and keeps the display awake after boot completion. ACK records post-training DPCD lane status and retries once only when a readable nonzero status reports failed CR/EQ; unavailable fixed-link status remains nonfatal. | Rebuilt in the native display/setup candidate; physical TV output awaits deployment. |
| ADB transport | Probe uses `--adb-vsock-cid 3`. QEMU's empty ADB address property falls back to TCP plus VSOCK. | Userdebug sets `ro.debuggable=1`, keeps `ro.secure=1`, stages the operator key and requests TCP/5555. The PS4 vendor init rule now explicitly sets `service.adb.listen_addrs=tcp:5555`, avoiding the VSOCK fallback. | Source and vendor image updated; hardware reachability awaits one full native boot. |
| Camera startup | The two Ruby camera provider services are prevented from restart-looping on Jaguar-incompatible OpenCV binaries. | The same vendor init overlays remain in the PS4 GBVENDOR image; camera providers do not auto-start into the known crash path. | Shared Jaguar runtime safeguard carried forward. |
| Kernel and handoff | QEMU boots its own kernel/initramfs directly and includes emulated virtio devices. | PS4 uses the ACK 6.18.21 build-5 kernel, the native initramfs/fstab, and the GoldHEN recovery-v2 loader reading four files from FAT32 EFI-SYSTEM. Config enables AMDGPU, USB storage/UAS, USB HID and native HCI/network drivers; VSOCKETS and Virtio GPU are disabled. Generic virtio block/net/input drivers remain compiled but have no PS4 devices to bind. | Kernel, boot files and native layout staged; no full native boot after build 5 yet. |
| Storage | QEMU uses virtio block and a bounded synthetic userdata disk. | The HDD retains its expanded userdata filesystem (984,755,470,336-byte partition); first-stage init maps physical GBVENDOR to `/vendor` and GBRUNCH to `/oem`. | Partition identities and targeted readbacks verified. |
| Input/network | QEMU uses virtio input/tablet, user networking and host-side port forwarding. | PS4 uses physical USB HID and Ethernet; ADB listens on TCP rather than QEMU VSOCK. | Kernel/product paths are configured; physical enumeration and Android boot completion remain to be observed. |
| Diagnostics | UART, VNC and QMP are QEMU harness capture facilities. | Native collection uses logpersist on GBLOG plus the single-run ADB capture script. The PS4 loader itself remains the hardware handoff. | QEMU capture plumbing correctly omitted. |

## Current native candidate

The display/setup recovery candidate is in `outputs/boot28-display-fix/final`. Its
ACK 6.18.21 kernel SHA-256 is
`270d4eabfa85f2ef7aa2979453e69eb3af07815fec5086adbb077bc8cfaadc99`, its
GBVENDOR EROFS SHA-256 is
`84ddbff8d3d09b38ab7eee16402c5e394a81f8f9fb74e0d88b797cc7c32d772e`, and its
assembled raw candidate SHA-256 is
`14ae743fd4b59224cca85021a71cb50f4bc36ad7f42518b1201b70563089266a`.
The refreshed FAT32 image carries the same bzImage hash. It is staged locally;
no HDD readback has been made for this candidate.

Native boot acceptance remains a single integrated milestone: reach
`sys.boot_completed=1`, keep `system_server` alive, confirm SurfaceFlinger/HWC3
and display scanout, verify network ADB over Ethernet, then confirm the Ruby
desktop is responsive. The previous build-2 native log is diagnostic evidence,
not acceptance evidence for build 5.
