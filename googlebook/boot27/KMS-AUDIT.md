# BOOT26 KMS mass audit (Baikal Liverpool / Android 17 API 37)

## Observed warnings, first capture
- 2.079s PCI INT A not connected; MSI vector 37 subsequently enabled at 2.118s. Do not force INTx.
- 2.129s GPU recovery disabled; not evidence of GPU hang.
- 2.322691, 3.403787, 3.640327, 4.694680, 4.790210s: AtomBIOS DP clock recovery failed.
- 3.483099 and 4.778107s: bridge enable ok. This is not proof of actual lane lock or HDMI pixels.
- 49.638s: DRM debug sysfs writes denied. Use kernel boot argument drm.debug=0x06 on a diagnostic-only boot (driver + KMS); not a global permission grant.
- 49.65s: OEM fstab, framework, security, Weaver manifest bind mounts denied. Fix intended manifests in verified staged partitions, compare versions and preserve security semantics. Exact BOOT26 OEM files are not published; do not blindly replace them.
- 114.64s: GBLOG mount relabel denied; fix dedicated log filesystem context and check FAT offline.
- 214.8s: bootanim started. This proves neither physical scanout nor accelerated composition.

## Source audit and disposition
- DCE8 primary plane: 0001 adds RGB/BGR formats using non-atomic helpers. It does NOT add atomic support.
- 0002/0003: mode/EDID candidates; current boot already selected 1080p60. Check source and hardware before changing.
- 0004/0005: optional PLL and bridge logging, depend on matching source.
- The review-only patches below come from Android TV Linux 7.2, NOT verified on ACK 6.18.21. They are deliberately outside automatic staging. No claim of applied, compiled, or working.
- bridge-review/0023-baikal-staged-bridge-reference.patch: upstream 0023-drm-amdgpu-ps4_bridge-Baikal-program-the-MN864729-in.patch blob b65cca8065663c0eb0799b87a4e3ac075d06bf95
- bridge-review/0027-baikal-delays-reference.patch: upstream 0027-drm-amdgpu-ps4_bridge-Baikal-keep-the-MN864729-bridg.patch blob cdd7d72ec9858d462219c91f12e8db51c300e953
- bridge-review/0028-baikal-mode-reference.patch: upstream 0028-drm-amdgpu-ps4_bridge-Baikal-always-run-1080p60-VIC-.patch blob 134eff802ef388330b7e8fcb6671dcf38cba50b2
- bridge-review/0030-icc-reply-layout-reference.patch: upstream 0030-ps4_bridge-ps4-icc-bridge-replies-in-the-layout-of-1.patch blob 129f1d5ef7f5d955194df5d314692ef5ef1c1923
- bridge-review/0031-hotplug-debounce-reference.patch: upstream 0031-drm-amdgpu-ps4_bridge-hotplug-count-the-TV-as-gone-o.patch blob 63788b23dcf00fc9341258a92f613c3e7f2fe0d8
- 0023 staged queue helper logs a failed stage and proceeds; must propagate error and validate read lengths/status before treating as ready.
- 0027 relies on 0023's Baikal variable/helper; 0028 forces 1080p60 and removes registration-time init, so compare mode advertisement and existing lifecycle first.
- 0030 spans bridge and ICC I2C reply ABI. Review exact transport response length and header contract across hardware; the upstream SMBus read path checks only a short header before reading byte/word/block data. Do not apply it as-is.
- 0031 requires prior HPD polling/retry work (0018/0019). Do not add duplicate workqueue or retry loops.

## Required tests
Collect actual HWC logcat, SurfaceFlinger dumpsys, drm state and output. A failed atomic capability on the actual BOOT26 card is a reason to implement legacy presentation; success still requires real commit/flip and scanout validation.
Never pretend fences succeeded or signal completion before actual flip. Retain old FB until completion, check DMA-BUF pitches/offsets/format/modifiers, and handle disconnect, timeout and shutdown.

## Acceptance
Preserve the BOOT26 kernel and backup media. Require exact source identity, patch check, compile, KMS capability inventory, physical scanout, page-flip events, fence lifetime, and 1080p60 output before calling BOOT27 a desktop build. No security relaxation, no Android 16 HAL binaries, and no fake atomic or headless success.

## Diagnostic tools

- `audit-netconsole.py` correlates preceding failures and later service exits. Run `python3 googlebook/boot27/audit-netconsole.py LOG1 LOG2 LOG3 --json` on captures from the same boot.
- `kms-probe.c` inventories per-fd atomic capability, DRM resources, planes, connector modes, CRTC state and properties without issuing modesets or flips. Build against target Android libdrm for Ruby. For a PS4 Linux diagnostic environment only: `cc -std=gnu11 -Wall -Wextra kms-probe.c $(pkg-config --cflags --libs libdrm) -o kms-probe`. That Linux build is not an Android binary. Prefer running before HWC owns the device; opening a primary DRM node may make the new fd master when no other master exists. No set-master ioctl is used and the fd is closed.
- A nonzero atomic result is not automatically proof of legacy-only hardware: verify device identity and errno (unsupported vs permissions). No test modesets are performed.
