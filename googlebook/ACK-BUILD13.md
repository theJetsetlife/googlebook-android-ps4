# ACK 6.18.21 — PS4 Baikal build #13 display baseline

Hardware test: November 30, 2026. The console owner reported visible display output after building and booting #13. Build #12 is the previous diskless SSH recovery baseline, with no physical display.

## Source and build

- Pinned upstream: `3938c8d97142d5cf31543aa96f864a2cf832dda0` (android17-6.18-2026-06_r52).
- The local build #13 publication already added [ack-build13.patch](ack-build13.patch) and [ack-build13.config](ack-build13.config).
- [Standalone bridge lifecycle patch](ack-6.18.21-build13-bridge-lifecycle.patch) is the exact patch applied before the successful hardware test. SHA-256: `85dad26508f39b99e24ffe0040dd956617d6b4c66023a047258222ddf3c9b640`.
- The standalone patch is incremental against the already PS4-patched ACK tree. Do not apply it a second time on top of a full build #13 diff that already includes it.
- Clang/LLD 23.1.5; `make LLVM=1 -j8 KBUILD_BUILD_VERSION=13 bzImage`.
- Host tool compatibility fixes applied during the build: annotate `extra_warn` in `scripts/mod/modpost.c` and `key_pass` in `certs/extract-cert.c` with `__attribute__((unused))`. The DML-specific Clang frame warning limit was raised from 2048 to 3072 bytes in `drivers/gpu/drm/amd/display/dc/dml/Makefile`; the final build reported `Kernel: arch/x86/boot/bzImage is ready (#13)`.
- The full aggregate patch is already present remotely, but the connector did not expose its content for verification. Check it includes new/untracked PS4 drivers and all build fixes before claiming a reproducible clean build.

## Display defect and correction

Build #12 detected Liverpool (1002:9923), Baikal, eight CPU cores, 1024 MiB VRAM, DRM card/render nodes, a connected HDMI-A-1 connector and a 1920x1080 32-bit framebuffer. Ethernet DHCP, SSH, USB keyboard and storage detection worked. The physical output remained black even after framebuffer unblank.

AUX transactions completed, but the DP link status was all zeros during clock recovery, e.g.:

```text
0x00101 AUX <- (ret=1) 84
0x00100 AUX <- (ret=1) 06
0x00102 AUX <- (ret=1) 01
0x00103 AUX <- (ret=4) 00 00 00 00
0x00202 AUX -> (ret=6) 00 00 00 00 00 00
clock recovery tried 5 times
clock recovery failed
```

The #13 incremental patch connects the PS4 bridge lifecycle to legacy DCE8 encoder modesetting and DPMS callbacks. It preserves existing ICC register values and link-training checks. The hardware report of visible display establishes the functional milestone; a complete post-fix trace and acceleration/audio tests have not been supplied.

## SSH recovery

- [Initial builder (historical)](recovery/build-ps4-ssh-initramfs-initial.py): retained for provenance; its original startup path is superseded and its binary is not established as Jaguar-safe.
- [Updated recovery repacker](recovery/update-ps4-ssh-initramfs.py): preserves persistent wired DHCP, router-provided gateway, and mDNS only after the IPv4 Dropbear listener starts. The startup sequence incorporates the fixes from the working recovery archive. The repacker itself has not been tested as a complete rebuild of that archive.
- The hardware-tested archive is `initramfs-ssh-fixed.cpio.gz`, 1625320 bytes, SHA-256 `4d0fd2d30a07b3d7b04ca4ce72eaddc51ed6c550290bc9e5336c9a578fb4ddf6`. It also includes a corrected Dropbear executable; the repacker alone cannot reproduce that binary correction. Do not distribute the original archive with its embedded private SSH host key. Generate a new host key for distributed images and prefer authorized-key authentication. The recovery archive was tested with passwordless root on an isolated LAN; never expose it to an untrusted network.
- Keep loader, boot parameters, VRAM reservation and diskless recovery behavior unchanged when testing this baseline.

## Remaining work

Preserve the exact build #13 bzImage and checksum, vmlinux/System.map as optional debugging artifacts, complete source additions and post-fix boot log. Validate rendering acceleration, HDMI audio, WLAN/BT, Android userspace, vendor ABI and graphics HAL separately. No native Googlebook boot is claimed. Other PS4 southbridges have not been validated for this ACK build.

This record deliberately omits private network identifiers, raw device logs and SSH host keys.
