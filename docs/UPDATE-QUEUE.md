# Experimental v1.02 update queue — FydeOS on PS4

Target OS: openFyde AMD Graphics (amd64-openfyde_apu), r144, the official prebuilt open-source baseline. The public
v1.00/v1.01 releases and historical Flex documentation describe the previous baseline.
Do not infer the FydeOS glibc, minigbm, libdrm, partition layout or verity ABI from Flex.

## Upgrade queue (2026-11-30)

| Priority | Component | Candidate | Status / acceptance criterion |
|---|---|---|---|
| P0 | openFyde image | AMD Graphics r144 | Official image URL and SHA-256 pinned; download and inspect actual GPT, ROOT-A verity, STATE filesystem, Upstart jobs and redistribution terms. |
| P0 | Strawberry kernel | 7.3.4 | Source build wired; compile both variants, check config and console hardware. |
| P0 | Thebe initramfs | Supplied latest archive | Adapter and build wired; complete integrated build and exercise mount/handoff paths. |
| P0 | Mesa | 26.3.1 | Official source checksum pinned; PS4 patches imported from DionKill; strict application, compiler build and actual FydeOS ABI/hardware tests pending. |
| P0 | LLVM / Meson / Ninja | LLVM 19 toolchain candidate; evaluate LLVM 23.1.6 | Check Mesa minimum requirements; static compiler runtime, baseline x86-64, supported GPU targets. Do not assume latest is required. |
| P0 | libdrm / minigbm / EGL / Gallium | libdrm 2.4.134 is available upstream | Inventory actual FydeOS runtime; use compatible headers, audit required symbols and DRI/EGL/minigbm interfaces. No blind replacement of system libraries. |
| P1 | Linux loader | v25.3 | Retain source-built embedded payload; test 14.02 and previous supported firmware. |
| P1 | Firmware | Kernel-required AMD, Marvell, MediaTek blobs | Inventory and validate against the exact Strawberry version; no regulatory database in early initramfs. |
| P1 | Storage tools | e2fsprogs 1.47.4 candidate; audit cryptsetup, dmsetup, BusyBox, xz and pv | Confirm shipped versions and applets, static binaries and filesystem feature compatibility; keep proven tools until tested. |
| P1 | Android and Linux containers | openFyde r150 fyDroid + Notialis test image | Evaluate separately after r144 boot works; availability and compatibility on PS4 are unconfirmed. |
| P2 | OpenOrbis installer/toolchain | Audit upstream version and runtime modules | Keep same title ID and PKG asset contract; rebuild, verify metadata and packaging. |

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

Run `bash scripts/fetch-openfyde.sh` on the build host. It downloads the official r144 AMD image, verifies the published SHA-256, decompresses it into `dl/openfyde/r144/` and marks the raw image read-only. The existing Flex artifacts are untouched. The download is not yet completed in the assistant environment. Do not package the image until its verity, storage layout, installer safety and runtime compatibility have been checked.

## Upstream references

- [openFyde AMD r144 official release](https://github.com/openFyde/overlay-amd64-openfyde_apu/releases/tag/r144)
- [FydeOS v23 / fyDroid](https://fydeos.io/blog/release-note-v23/)
- [Mesa 26.3.1](https://docs.mesa3d.org/relnotes/26.3.1.html)
- [LLVM releases](https://releases.llvm.org/)
- [libdrm releases](https://dri.freedesktop.org/libdrm/)
- [e2fsprogs](https://e2fsprogs.sourceforge.net/)
- [Thebe](https://gitlab.com/gaycorp/thebe-initramfs)
- [Strawberry](https://gitlab.com/rmuxnet/linux)
