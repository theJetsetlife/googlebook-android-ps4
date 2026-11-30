# Experimental v1.02 update queue — FydeOS on PS4

Target OS: openFyde AMD Graphics (amd64-openfyde_apu), r150 fyDroid + Notialis r4 developer image (2026-10-27), selected for Android and Linux container support. The public
v1.00/v1.01 releases and historical Flex documentation describe the previous baseline.
Do not infer the FydeOS glibc, minigbm, libdrm, partition layout or verity ABI from Flex.

## Upgrade queue (2026-11-30)

| Priority | Component | Candidate | Status / acceptance criterion |
|---|---|---|---|
| P0 | openFyde image | AMD Graphics r150 r4 | Published filename and MD5 pinned; direct download URL not verified. Inspect actual GPT, ROOT-A verity, STATE/LVM layout, Upstart jobs and redistribution terms. |
| P0 | Strawberry kernel | 7.3.4 | Uploaded base config audited; r150 capability fragment and exact resolved Kconfig gate added to build and packaging. Compile and test hardware. |
| P0 | Thebe initramfs | Supplied latest archive | Adapter and build wired; complete integrated build and exercise mount/handoff paths. |
| P0 | Mesa | 26.3.1 | Official source checksum pinned; PS4 patches imported from DionKill; strict application, compiler build and actual FydeOS ABI/hardware tests pending. |
| P0 | LLVM / Meson / Ninja | LLVM 19 toolchain candidate; evaluate LLVM 23.1.6 | Check Mesa minimum requirements; static compiler runtime, baseline x86-64, supported GPU targets. Do not assume latest is required. |
| P0 | libdrm / minigbm / EGL / Gallium | libdrm 2.4.134 is available upstream | Inventory actual FydeOS runtime; use compatible headers, audit required symbols and DRI/EGL/minigbm interfaces. No blind replacement of system libraries. |
| P1 | Linux loader | v25.3 | Retain source-built embedded payload; test 14.02 and previous supported firmware. |
| P1 | Firmware | Kernel-required AMD, Marvell, MediaTek blobs | Inventory and validate against the exact Strawberry version; no regulatory database in early initramfs. |
| P1 | Storage tools | e2fsprogs 1.47.4 candidate; audit cryptsetup, dmsetup, BusyBox, xz and pv | Confirm shipped versions and applets, static binaries and filesystem feature compatibility; keep proven tools until tested. |
| P1 | Android and Linux containers | fyDroid container r32 + Notialis Arch Linux | Primary target; Binder, binderfs, memfd, namespaces, cgroups, seccomp and AMDGPU are present in Strawberry; verify final config and runtime graphics/app launch. PS4 compatibility unconfirmed. |
| P2 | OpenOrbis installer/toolchain | Audit upstream version and runtime modules | Keep same title ID and PKG asset contract; rebuild, verify metadata and packaging. |

## r150-specific requirements

- The AMD r4 release reports Mesa 26.2.5 and AMD Android display-buffer fixes. Preserve this as a matching-version port candidate if Mesa 26.3.1 breaks the graphics contract. Validate RadeonSI, RADV and Android buffer sharing against the real image; the current host Mesa build is RadeonSI-only and does not establish Vulkan support.
- The upstream installed system uses LVM for container storage. Do not assume a freshly recreated ext4 STATE partition will retain bundled container payloads or reproduce the upstream LVM migration. Audit image data, container provisioning and disk selection before adapting the PS4 image builder. Retain at least the upstream recommended 60 GB drive capacity for planning.
- The developer image reports root SSH access using a public ChromiumOS test key. Treat this as a release security blocker; audit and disable unintended remote access without compromising the read-only root and verification design.
- r144 remains an explicit fallback only; Android is a required goal of this experiment.

## Kernel integration audit

The uploaded Strawberry 7.3.4 base config already enables Android Binder IPC,
binderfs (binder,hwbinder,vndbinder), memfd, namespaces, cgroups, seccomp,
AMDGPU CIK, DMA-BUF sharing, sync files, IPv4/IPv6 networking and IA32 emulation.
The existing ChromeOS fragments supply dm-verity, SELinux, overlayfs, legacy
cpuset/memory controllers and vsock. The upstream KVM profile requests AMD KVM;
actual hardware virtualization availability remains to be tested.

The additional `scripts/openfyde-r150.cfg` pins existing capabilities built-in
and requests the missing system DMA-BUF heap, LVM thin/zero targets and DM uevents,
anonymous VMA naming, and PSI enabled by default. It is applied before the
existing release/debug policy. The latter remains unchanged. The new checker
validates final resolved settings after olddefconfig and again before PKG staging,
including strings, numeric settings and no accidental module substitution.
This is a configuration-level integration; r150's exact userspace contract and
hardware behavior remain unverified. No legacy ashmem or CMA reservation has
been invented without evidence of need.

## Graphics implementation

- `mesa/experimental/build.sh`: separate Mesa 26.3.1 source build; no Arch binary substitution.
- `mesa/experimental/ps4-mesa.patch` and `ps4-vertex-fetch.patch`: imported port references
  from [DionKill/ps4-video-archlinux](https://github.com/DionKill/ps4-video-archlinux)
  (the GPU work originates with centi07 and fail0verflow; see CREDITS).
  These are not yet a verified port to 26.3.1. Build fails on incompatible hunks.
- `mesa/experimental/check-abi.py`: checks candidate bundle hashes, ELF architecture,
  direct dependencies and symbol versions against the actual extracted openFyde AMD ROOT-A.
  This does not establish full dynamic linking or DRI/minigbm runtime compatibility.
- The candidate Mesa build uses a Debian 13 container and LLVM 19 as initial build
  choices, not as confirmed final dependency versions. Verify Meson options and minimum
  requirements against the actual Mesa source.
- The old Mesa 24.0.9 build remains available with `MESA_VERSION=24.0.9` for
  legacy testing; compatibility with FydeOS is not assumed.

## Release gates

1. Identify the pinned openFyde image release and checksum. Keep it read-only.
2. Inspect image layout and verity metadata; port image builder and layer's installer/
   updater safety checks for openFyde before packaging. Never permit the generic OS
   installer to overwrite console storage.
3. Build and validate kernel, initramfs and graphics independently.
4. Test graphics bundle against the same ROOT-A that goes into the PKG.
5. Test USB and internal storage boot, cold boot, reboot, Wi-Fi, Bluetooth, HDMI audio,
   browser acceleration, and Android/Linux subsystems on actual PS4 hardware.
6. Produce a single embedded-loader PKG only after tests; do not overwrite the stable
   release. No successful v1.02 compile or boot is claimed.

## Image acquisition

The published AMD archive is `amd64-openfyde_apu-r150-fydroid-notialis-r4.img.xz`, MD5 `23d97db0bdfff285ade4d31c78a34a0e`. Import it using `bash scripts/fetch-openfyde.sh /path/to/archive.img.xz`. The script checks the published MD5, records a local SHA-256 and decompresses the archive into `dl/openfyde/r150-r4/` with a read-only raw image. MD5 is an integrity check, not cryptographic authentication. No direct r150 download URL has been independently verified and the image has not been retrieved or inspected. `OPENFYDE_RELEASE=r144 bash scripts/fetch-openfyde.sh` selects the older fallback explicitly. Do not package r150 until the release gates have passed.

## Upstream references

- [openFyde r150 r4 developer announcement](https://www.reddit.com/r/FydeOS/comments/1xgm2fp/openfyde_r150_fydroid_notialis_r4_android_apps/)
- [openFyde AMD r144 official fallback release](https://github.com/openFyde/overlay-amd64-openfyde_apu/releases/tag/r144)
- [FydeOS v23 / fyDroid](https://fydeos.io/blog/release-note-v23/)
- [Mesa 26.3.1](https://docs.mesa3d.org/relnotes/26.3.1.html)
- [LLVM releases](https://releases.llvm.org/)
- [libdrm releases](https://dri.freedesktop.org/libdrm/)
- [e2fsprogs](https://e2fsprogs.sourceforge.net/)
- [Thebe](https://gitlab.com/gaycorp/thebe-initramfs)
- [Strawberry](https://gitlab.com/rmuxnet/linux)
