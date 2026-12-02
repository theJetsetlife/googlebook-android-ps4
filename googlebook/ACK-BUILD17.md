# ACK 6.18.21 — Baikal build #17 hardware baseline

Hardware tests reported by the console owner on November 30, 2026 (PST).

- Kernel: 6.18.21-ps4-boot-test+ #17 SMP PREEMPT_DYNAMIC, built Nov 30 20:12:06 PST 2026, x86_64.
- Pinned ACK base: 3938c8d97142d5cf31543aa96f864a2cf832dda0.
- Build command: `make LLVM=1 -j8 KBUILD_BUILD_VERSION=17 bzImage modules`.
- Preserve the existing loader and recovery initramfs. Do not redistribute the recovery SSH private host key.

## Incremental patches

These are the exact patches used in the local development sequence, not a standalone full-tree port.

1. [Build #16 MT7668](ack-build16-mt7668.patch): reserved P2P BSS mapping, lookup bounds, consumed SDIO counter clearing, kernel_read conversion and TC4 diagnostics. SHA-256: fe3e8741d411cb270db4ad61a1524bfc66d31051301a24025572403c04bc955d.
2. [Build #17 consolidated](ack-build17-consolidated.patch): CPUFreq safe MSR accesses and error handling, codec availability checks, GPU clock/power initialization error reporting, DCE8 audio descriptors/stereo allocation, board-specific NVRAM fallback. SHA-256: 105044299d09930f13f6a086e0d7055c9e89dc8a6e28f7cc24033f755ac4b5d9.

Apply only to their corresponding preimages; #17 includes the earlier stage-one patch, which must not be applied separately. The prior #13 aggregate patch is not sufficient by itself to reproduce #17: intervening local source, resolved config and firmware additions need to be retained. The uploaded source snapshot preceding #17 includes the Android config and F2FS_UNFAIR_RWSEM=y, plus regulatory.db and regulatory.db.p7s in the embedded firmware list. The exact running #17 bzImage was subsequently supplied and its embedded configuration extracted. The binary and full config remain local; no firmware or proprietary recovery assets are included here.

## Verified build artifact

- bzImage: 17,708,032 bytes, SHA-256 `0887369d9e7c76ac22a8237fee0f5784f6f5a316c3928c7b1c440999a4e9de9c`.
- x86 Linux boot protocol 2.15, Zstandard-compressed kernel, embedded version #17 matches the hardware report above.
- Extracted embedded IKCONFIG: 155,004 bytes, SHA-256 `eb77a1661da9fafab5b94d7c93d47aad736f7d404f7baba3670aa33902a49c6a`.
- Embedded config confirms F2FS_UNFAIR_RWSEM=y, IKCONFIG=y, IKCONFIG_PROC=y, and 39 firmware entries including the signed regulatory database. The kernel includes embedded firmware; keep the binary local pending redistribution review.

## Hardware evidence

| Test | Result |
| --- | --- |
| Kernel #17 and wired SSH | Passed |
| AMDGPU Liverpool DRM 3.64.0 | Initialized |
| HDMI | PS4 bridge reports 1920x1080 at 60 Hz and enable ok; generic DP training errors remain |
| GPU IB test | Passed after debugfs mounted |
| DMA-BUF system and system-uncached heaps, AMDGPU GTT/VRAM BO requests | 4/4 passed, cross-fd PRIME and CPU-visible integrity only |
| MT7668 scanning | Two successful passive scans, 85 and 113 BSS entries, both bands |
| MT7668 authentication and IPv4 DHCP/LAN traffic | Passed on #16; gateway ping 5/5, TX/RX errors zero; not repeated on #17 |
| HDMI audio | HDA card and valid ELD; stereo pin FL/FR corrected; playback untested |
| UVD / VCE | Firmware 1.92 / 31.3 initialized; encode/decode untested |
| CPUFreq | Reports 1594049 kHz; transitions under load not tested |

The missing manufacturing NVRAM condition remains: the new fallback requires genuine board-specific data in the exact expected structure, not a fabricated EEPROM image. TC4 credit warnings remain. The SAM startup fault sequence precedes completion IRQ registration; previous source audit identified intentional initialization behavior, not evidence of recurrent rendering faults. GPU runtime PM is unavailable and recovery remains disabled according to boot logs. Internet connectivity, actual rendering, audio/video playback, and sustained load are not certified.

## Next milestone: GB01

Freeze kernel development unless an actual Android boot exposes a blocker. Integrate the pinned Lenovo Ruby recovery and existing GBRUNCH normal-boot compatibility layer with the working PS4 loader and #17 kernel on external storage. Adapt partition discovery, first-stage init, matching modules and bootconfig. Jaguar lacks several instructions used by stock recovery userspace; this remains a real boot blocker. Android-native Mesa 26.3.1 RadeonSI/RADV, allocator/mapper/composer and HAL integration are still required for the accelerated desktop. No native Googlebook OS boot is claimed.
