# Build 11 follow-up: hardware and Android candidate audit

Reference: supplied Strawberry 7.3.4 tree, supplied working configuration (7.3.x), ACK 6.18.21 source snapshot, build 11 ELF and boot image. The local ACK snapshot predates several synchronization stages; do not infer missing linked code from that snapshot alone.

## Evidence

- Build 11 bzImage SHA-256: `47a7d52afa8ee97f6eb68130a392623c8cfb46cfe544a57ce5446faa25b415a9`.
- Build 11 vmlinux SHA-256: `13018f1e4189b67af41699199e80c8e9888c92afdd3daf7407d767d1704dbb85`.
- ELF symbol table includes ps4_bridge_attach, ps4_bridge_enable, ps4_bridge_mode_set, aeolia_enable_dma, and ps4_samu_ccp.
- Reference-only enabled Kconfig symbols: 674; ACK-only: 449. The net difference of 225 is not a count of missing hardware features.
- Direct comparison of PS4-specific platform source: arch/x86/platform/ps4/{ps4,calibrate}.c, sb-baikal.c, sb-icc.c, sb-rtc.c, sb-uart.c, fan/LED/buzzer and SAMU VM source match reference bytes in the available ACK snapshot.
- ps4_bridge.c differs in three locations: EDID ownership/duplication APIs and DRM bridge atomic state creation. xhci-aeolia.c differs in the stream macro, zero IRQ handling and AHCI cleanup. sb-aeolia.c differs in MSI descriptor handling; lifetime and interrupt delivery require a hardware test. Do not replace these with newer APIs blindly.
- PS4_SFLASH and PS4_ICCNODE are disabled in the supplied working reference config. They are not prerequisites for the supported boot path.
- CCP source staged from exact reference hash with explicit DM and XTS dependencies. The driver handles user/loader-supplied keys; no new key acquisition mechanism is introduced. The reference implementation has a 512-byte request restriction and registers a high-priority generic xts(aes) implementation. Its interaction with Android storage encryption is not established, so Android candidate disables CCP until separately validated.
- Preliminary resolution with the installed Linux 6.12 Kconfig parser on the staged ACK Kconfig tree accepted 24/24 peripheral requirements, 6/6 storage requirements, and 39/39 Android requirements in the separate Android test. This is not native ACK compilation or a full configuration acceptance test. The real builder must run ACK olddefconfig and the profile checker.
- Physical tests outstanding: loader handoff, console output, HDMI mode/EDID, USB keyboard, all southbridge IRQ/DMA paths, GPU submission, audio, storage, wireless and controllers. Android vendor HAL/KMI, init and runtime also outstanding.

## Incremental workflow

Use build-ps4-parity.sh with existing build 11 source and firmware configuration. First select hardware-ccp and a new output path. The script preserves the previous artifacts, checks source gates, resolves native Kconfig, rebuilds incrementally and checks embedded config. Keep the resulting candidate separate from the first Android candidate. The Android mode selects software crypto, Binder, BPF, cgroups, encryption, dm-verity, filesystems, DMA heaps and other prerequisites based on ACK's x86 GKI defconfig. It is not a complete GKI/KMI guarantee.
