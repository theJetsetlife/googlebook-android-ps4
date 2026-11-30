# Googlebook OS / GBRUNCH — PS4 experimental source target

GBRUNCH is an independent MIT-licensed compatibility project for Google's
proprietary Android-based Googlebook OS. This target is isolated from the
existing openFyde work and the published ChromeOS Flex PKGs. Neither the
original recovery nor generated Google vendor/system/boot images belong in Git.

## Implemented in this repository

- `googlebook/sources.json`: pinned GBRUNCH commit, official Lenovo Ruby
  recovery URL and SHA-256 checksums, Android Common Kernel and Clang revisions,
  and supplied Strawberry 7.3.4 source archive checksum.
- `googlebook/prepare.py`: clone the pinned upstream checkout; locally fetch and
  verify the recovery; extract it sparsely and read-only; inspect GPT, dynamic
  partition metadata, boot and vendor ramdisk contents using upstream tools;
  extract the exact original kernel config and vmlinux; fetch pinned ACK inputs.
- `googlebook/audit-ps4-port.py`: inventory platform, southbridge, HDMI/GPU,
  USB and shared kernel call sites in the actual Strawberry reference archive;
  compare with ACK without overwriting either source tree.
- `googlebook/ps4-ack.cfg` and `scripts/build-googlebook-kernel.sh`: configure
  and optionally build a *reviewed, already ported* ACK tree. Fails if the
  required PS4 sources are absent or Kconfig silently drops required features.
  Uses the exact recovery config and pinned Clang, targets Jaguar, does not
  arbitrarily clear the recovery's module signature policy.

## First platform patch

The first source-port stage now generates the PS4 x86 platform patch from the
verified Strawberry archive. It copies the original platform setup, calibration
and header sources, and inserts the PS4 subarchitecture enum, Kconfig, Kbuild
and early dispatch hooks without replacing shared ACK files. The generator
requires the exact pristine ACK Git commit, checks anchors and the numeric boot
ABI, and runs `git apply --check` before keeping its output.

```sh
python3 googlebook/prepare.py ack-git
python3 googlebook/stage-platform.py \
  --strawberry /path/to/linux-v7.3.4.tar.gz \
  --ack work/googlebook/ack-git \
  --out work/googlebook/0001-ps4-platform.patch
```

Review the generated patch before applying it. This first patch intentionally
does not complete the southbridge dependencies or GPU API backport; it cannot
yet produce a bootable kernel. The exact ACK checkout was not accessible in
the integration session, so generation and application have not been exercised
against the actual target. No recovery or release artifacts have changed.

## Local workflow

On an x86-64 Linux build host, install git, curl, Python 3.11+, make, standard
kernel build dependencies, and lz4. Allow ample scratch storage for the
recovery (~7.8 GB compressed, ~19 GB logical raw), kernel source, compiler
and objects. The default workspace is gitignored.

```sh
python3 googlebook/prepare.py source
python3 googlebook/prepare.py inspect
python3 googlebook/prepare.py ack
python3 googlebook/audit-ps4-port.py \
  --strawberry /path/to/linux-v7.3.4.tar.gz \
  --ack work/googlebook/ack/source \
  --out work/googlebook/port-audit.json
```

For offline recovery import use `prepare.py inspect --recovery-zip /path/to/recovery.zip`.
The original raw recovery is never used as a writable installation target.

After actually porting the PS4 drivers and common call sites to the pinned ACK
revision in a dedicated Git checkout, configure with:

```sh
ACK_PS4_SOURCE=/path/to/reviewed-ack-ps4 \
  bash scripts/build-googlebook-kernel.sh
```

Use a fresh `GOOGLEBOOK_KERNEL_OUT` and append `--compile` for the compilation
stage. A successful compilation is not a KMI admission or hardware test.

## Architecture and acceptance gates

1. Port PS4 x86 platform early setup and southbridge IRQ routing, USB, RTC,
   storage, network, audio and display drivers to Android 6.18.21. Strawberry
   7.3.4 is a hardware reference, not a compatible replacement kernel.
2. Validate Jaguar ISA compatibility across the kernel, Android userspace and
   graphics libraries; neither AMD Ryzen nor Intel laptop support establishes
   Jaguar compatibility.
3. Audit the exact Android KMI/module closure. Rebuild required modules against
   the new kernel. Test first in QEMU without a physical disk; then boot on PS4
   with a non-destructive external USB layout and logging. No stock Intel modules
   should be force-loaded into an incompatible kernel.
4. Implement Android-compatible RadeonSI/RADV, AMD minigbm, allocator/mapper
   and HWC3 integration for Liverpool/Gladius. The existing Linux desktop Mesa
   build is not an Android HAL. Validate GPU binding, scanout and compositor
   independently.
5. Adapt the embedded PS4 loader handoff to Android's first-stage ramdisk and
   bootconfig, with persistent diagnostics. GBRUNCH's GRUB/UEFI entry is not
   directly usable by the PS4 Linux loader.
6. Implement a separate installer and Android dynamic-partition/userdata
   storage layout. The old ChromeOS image installer expects STATE and ROOT-A,
   and must not be pointed at Googlebook recovery data. No internal disk writes
   until a separate external USB trial has passed.
7. Evaluate recovery-derived assets, AVB state, SELinux, hardware-backed
   security, and redistribution rights before any PKG release. Preserve original
   recovery bytes; local compatibility assembly does not establish stock AVB
   trust. Ship redistributable code only unless rights are established.

## Upstream status

At the pinned GBRUNCH revision the Intel HP test path reached a desktop.
The AMD replacement kernel compiled and loaded its AMDGPU dependency closure
in QEMU, but an AMD Android image and physical AMD GPU rendering were not
demonstrated. This repository does not yet contain the PS4 ACK driver port,
Android graphics HALs, native PS4 boot adapter or an Android installer.

Sources: [GBRUNCH](https://github.com/danbyumagic/gbrunch/tree/a8936fd33e50efda3f1b36e332ab30b67b709ab1),
[AMD investigation](https://github.com/danbyumagic/gbrunch/blob/a8936fd33e50efda3f1b36e332ab30b67b709ab1/AMD.md),
[Android kernel source](https://android.googlesource.com/kernel/common/+/3938c8d97142d5cf31543aa96f864a2cf832dda0),
[Strawberry](https://gitlab.com/rmuxnet/linux).
