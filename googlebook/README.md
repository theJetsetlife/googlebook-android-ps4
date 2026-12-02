# Googlebook OS / GBRUNCH — PS4 experimental target

## Active recovery plan

Target: pinned Android Common Kernel 6.18.21, commit
3938c8d97142d5cf31543aa96f864a2cf832dda0. Strawberry 7.3.4 is the
read-only hardware reference, not an ABI substitute. Preserve the existing
working AIO loader, root-level USB boot layout and supplemental CPIO firmware
delivery. No installer or Android recovery writes during hardware bring-up.

The original ChromeOS v1.00 notes describe successful Aeolia and Baikal
hardware tests; Belize and Pro were not tested. Those results must not be
presented as validation of this ACK port. For this project's Linux boot tests,
the console owner's interpretation is authoritative: solid white indicates
failure. Purple/violet-blue is the kernel LED probe's intended color, but
does not demonstrate USB, HDMI or PID 1 success.

### Ordered gates

1. Complete IRQ-domain selection, AMD IOMMU IOAPIC exception, Baikal
   initialization state and PS4 DMA domain behavior as a dependency chain.
   Preserve existing southbridge and loader implementations. The stack MSI
   descriptor in the Aeolia port is consumed during the inspected parent
   allocation path; no retained stack pointer was established. Do not change
   it merely on suspicion.
2. Validate the actual resolved ACK config against the uploaded working
   ChromeOS config: IRQ_REMAP, AMD_IOMMU, PCI_MSI, framebuffer/EDID, PS4 xHCI,
   eight CPUs, 250 Hz, no KASLR, no EFI/NUMA, original physical placement.
   Preserve HPET_TIMER; disable the PC CMOS RTC and HPET character interface.
   PS4_ICCNODE is optional and was disabled in both uploaded configs.
3. Compile with Jaguar-safe flags. Preserve the exact config, source diff,
   untracked-file inventory, build log and artifact SHA-256. A list of
   untracked files is not a backup of their contents.
4. Before hardware deployment, confirm the original loader and diagnostic
   ramdisk contract, verify all transfers, allow storage activity to settle,
   and record GoldHEN klog. The earlier ChromeOS notes found that the delay
   after reserve mattered even when measured disk probes were idle; the
   exact cause was not established. Do not attribute every white LED to disk
   activity.
5. Establish LED probe, USB input, DRM/HDMI and PID 1 independently. Use the
   existing diagnostic ramdisk; do not introduce another new ramdisk unless
   evidence points to it. If hardware fails, collect stage-specific evidence
   rather than repeat an unchanged boot.
6. Only after hardware admission, integrate original Android recovery
   configuration, rebuilt module dependency closure, bootconfig and
   Android-compatible RadeonSI/RADV, allocator/mapper and HWC3. Validate
   Jaguar ISA, SELinux and storage policy. No force-loading stock Intel
   modules. Preserve original recovery bytes.

### Source/configuration preflight

The hardware fragment is derived from the supplied, resolved working
Strawberry 7.3.3 config, not the generic ACK defconfig. It selects 93
hardware and diagnostic settings; the only value intentionally different
from that reference is the built-in diagnostic command line (no ChromeOS
arguments, no override of the loader command line). Firmware paths/list,
module policy, tracing, preemption, LTO and Android-specific settings outside
the fragment remain from the ACK base. The full Android profile is deferred
until the hardware gate passes. The PS4_CCP, PS4_TRNG and PS4_DMI_SPOOF
source implementations are not restored by configuration.

From the experimental repo checkout, create an independent candidate using
the actual current ACK .config and the native Kconfig resolver:

```bash
repo=$PWD
cd "$HOME/android-kernel-ps4"
review=$(mktemp -d "$HOME/ps4-ack-config.XXXXXXXX")
bash scripts/kconfig/merge_config.sh -m -O "$review" .config \
  "$repo/googlebook/ps4-ack-hardware.cfg"
make LLVM=1 ARCH=x86_64 KCONFIG_CONFIG="$review/.config" olddefconfig
python3 "$repo/googlebook/check-ack-hardware.py" "$review/.config"
diff -u .config "$review/.config" || true
```

Only after the checker passes, back up the active .config and adopt the
candidate. This is not a kernel source change. The fragment merged
successfully against the supplied ACK snapshot; final native Kconfig
resolution and hardware testing remain outstanding. The Android fragment
can be merged later and checked with `--android`.


From the experimental repository checkout, with the existing patched ACK
tree intact:

```sh
python3 googlebook/sync-ps4-irq.py "$HOME/android-kernel-ps4"
```

Review the preview. The synchronizer is intended to be idempotent and fails
on unexpected anchors. Apply only the identified reference behavior:

```sh
python3 googlebook/sync-ps4-irq.py "$HOME/android-kernel-ps4" --apply
env ACK_PS4_SOURCE="$HOME/android-kernel-ps4" bash scripts/build-googlebook-kernel.sh
```

The build entry point validates rather than silently modifies the current
configuration. If the preflight fails, resolve the specific reported
difference before compiling. A passing preflight is not hardware proof.

```sh
env ACK_PS4_SOURCE="$HOME/android-kernel-ps4" bash scripts/build-googlebook-kernel.sh --clean-build
```

The full build is optional until the preflight passes. No automatic USB
deployment. The current local build #6 source and config were not uploaded
after the last corrections, so the exact latest tree and resolved settings
cannot be assumed. The revised scripts are not yet compiled or hardware
tested.

## Existing tools

- `sources.json`, `prepare.py`: pinned recovery, GBRUNCH and ACK acquisition.
- `audit-ps4-port.py`: source inventory and comparison.
- `sync-ps4-irq.py`: existing IRQ/IOMMU synchronizer.
- `../scripts/build-googlebook-kernel.sh`: gated ACK hardware build.
- `build-diagnostic-initramfs.py`: diagnostic-only Thebe BusyBox ramdisk.
- Earlier numbered patches and custom loader are historical development
  artifacts, not instructions to reapply or use the custom loader.
- `ps4-ack.cfg`: historical Android requirements fragment, not the current
  hardware build config.

## References

- [Original boot map](../docs/BOOT-MAP.md)
- [GBRUNCH pinned source](https://github.com/danbyumagic/gbrunch/tree/a8936fd33e50efda3f1b36e332ab30b67b709ab1)
- [ACK pinned source](https://android.googlesource.com/kernel/common/+/3938c8d97142d5cf31543aa96f864a2cf832dda0)
- [Strawberry](https://gitlab.com/rmuxnet/linux)

No native Googlebook boot or production PKG is established.

## Build #9 parity audit — not a complete hardware port

Build #9, 14,656,512 bytes (SHA-256 bebd35ce9fe5e94e551cafaf18b2698f4826254a65b7a075232f017e30eede8b),
passes the original 99-option gate. It is still a rendering-only port, not
the original release's full hardware implementation. The uploaded working
configuration has 1,892 enabled symbols and 37 firmware blobs (3,393,495 bytes
uncompressed); build #9 has 1,625 enabled symbols and 21 blobs (263,456 bytes).
The working config uses Zstd/ThinLTO and build #9 gzip/no LTO. The project notes
do not record the original compressed bzImage size; size is not a pass criterion.

`sync-ps4-platform.py` copies the original RNG registration layer and DMI
identity helper, restores the GPU automatic-recovery safeguard and original
Marvell power-management hooks, and stages the working 37-blob firmware inventory
locally. It checks SDHCI hooks for all three families. DMI fallback is restricted
to PS4 and does not fabricate a raw SMBIOS table. The separate generated
platform.cfg enables the corresponding drivers and HDMI audio codecs.
No firmware binaries are committed. Default execution is preview only;
`--apply` synchronizes the ACK source and stages firmware without modifying
the active config. Run with the extracted Strawberry 7.3.4 tree and actual
working 7.3.3 config.

The synchronizer passed two applications on an isolated copy of the supplied ACK
source files; the second produced no changes. All 37 firmware checksums passed.
The 24 additional configuration requirements passed a compatibility resolution
using an older Kconfig parser in an isolated shadow tree; native ACK compilation
and console validation remain outstanding.

Merge the generated platform.cfg in addition to the already verified hardware
profile, resolve with ACK's native olddefconfig, and validate the resulting
config using `check-ack-hardware.py --platform-fragment /path/to/platform.cfg`.
Use the same check on extract-ikconfig output after the next build. Do not
replace the original loader or diagnostic ramdisk.

Still incomplete: Liverpool/Gladius UVD/VCE and the job/fence/firmware
initialization dependencies; MediaTek MT7668 vendor WLAN/BT source; optional
CCP storage acceleration; original build-profile parity (ThinLTO/Zstd);
Android userspace and vendor ABI. Firmware staging does not implement the
missing drivers. Keep the current diskless build separate from the release
and do not claim hardware completion based on config or image size.

## Full hardware integration candidate

Use the already patched ACK 6.18.21 tree and the original extracted Strawberry
7.3.4 archive. The original source and loader remain unchanged. The new entry
point previews all source synchronizers, applies the IRQ/IOMMU, platform,
codec and MediaTek changes, stages all 37 reference firmware files, resolves
Kconfig natively, checks the combined profile (including ThinLTO and Zstd),
then performs a clean Jaguar-targeted build and verifies the embedded config.

```bash
bash googlebook/build-ps4-complete.sh \
  "$HOME/android-kernel-ps4" \
  /path/to/linux-v7.3.4 \
  /path/to/working-chromeos.config \
  "$HOME/ps4-ack-full-build"
```

The output directory must not already exist. It contains build.log, source
previews/diffs, initial/resolved/embedded config, firmware checksums and,
only after successful compilation and verification, bzImage, vmlinux,
System.map and SHA256SUMS. This entry point modifies the supplied ACK checkout,
not the reference or a USB drive. The status inventory and tracked diffs are
not a backup of untracked source; preserve your existing checkout separately.

Sources: the 7.3.4 supplied Strawberry reference, the closer [6.18.21
Strawberry branch](https://github.com/k-e034/ps4-linux-12xx/tree/1cbade11dfc0bb8a6432aed834b41e80a0a956fe),
and the [6.18 MT7668 callback adaptation](https://github.com/meerzulee/linux-psx/blob/master/platforms/ps4/patches/6.18-baikal/0500-network-mt7668/0008-mt76x8-cfg80211-6.18-radio-index.patch).
The older Strawberry branch lacks the later native video codecs and is
not a replacement for the all-family reference. The codec synchronizer
imports the later UVD/VCE implementations with ACK job/fence adaptations.
The MediaTek synchronizer restores ACK's output-cookie semantics and
corrects TX-power forwarding; BT power policy is scoped to MT7668.

Validation: individual source application tests passed on isolated copies
of the supplied ACK files (20 changed codec files; 213 changed MediaTek
paths; second application zero changes for both). Native Kconfig compilation
in the assistant environment fails because flex is unavailable. There is no
new compiled kernel or hardware validation from these changes yet.
CCP storage acceleration remains excluded from the diskless candidate;
the original loader, firmware sources and diagnostic ramdisk are retained.
Android recovery userspace, vendor modules/KMI and graphics HAL admission
are separate gates. Do not infer boot success from image size or source
application alone.

## BOOT25 graphics and offline PKG inputs

See [BOOT25](boot25/README.md) for the hardware-tested graphics milestone,
pinned build tools, offline Android GPT seed preparation and remaining PKG
release gates. The original openFyde installer is not compatible with this
layout and remains unchanged.
