# BOOT28 source lock

This file distinguishes pinned open-source inputs from local assets. Git commits and checksums identify the source used to prepare this clean-room snapshot; they do not imply that the resulting candidate has passed runtime or PS4 hardware acceptance.

## Android 17

- Full manifest: [`android17-full-pinned.xml`](aosp/manifests/android17-full-pinned.xml)
- Projects: 1,087
- Repo client: `v2.74.1`
- Manifest SHA-256: `9c198bb3d1f42bad6ec813cd5660c75eafcfcbf6a4255fafceedfdd7d0afbadb`
- Source release: Android `android17-release`; every project is pinned to its own 40-character Git commit.
- Product compile context: `aosp_cf_x86_64_pc-cp2a-userdebug`; target ISA variant `jaguar`, generic runtime CPU dispatch.

## PS4 ACK kernel

- Upstream: `https://android.googlesource.com/kernel/common`
- Base tag: `android17-6.18-2026-06_r52`
- Base commit: `3938c8d97142d5cf31543aa96f864a2cf832dda0`
- Development source snapshot: [`boot28-ps4-ack-6.18.21.patch`](../../patches/kernel/boot28-ps4-ack-6.18.21.patch)
- Snapshot: 353 source files, 232,086 insertions, and 392 deletions, exported from the base tag through the current BOOT28 kernel source tree. It excludes the generated `bzImage-build13` binary.
- Patch SHA-256: `22df8a41a15ff778a5163a59c7fd851b94c9245cabd4ea70591a721c8ee0a4c2`
- Configuration: [`ack-build28.config`](../../googlebook/ack-build28.config), SHA-256 `69bd8dec5a5b67065f542b8c3a577089dd7a2ed75380a4af255f62ea822827e2`. Its firmware directory is the portable source-relative path `firmware`.

Run these commands from the repository root to recreate the kernel source in Fish:

```fish
set -gx KERNEL_SOURCE "$HOME/BOOT28/android-kernel-ps4"
set -gx PROJECT_ROOT (git rev-parse --show-toplevel)
git clone --branch android17-6.18-2026-06_r52 \
    https://android.googlesource.com/kernel/common $KERNEL_SOURCE
git -C $KERNEL_SOURCE rev-parse HEAD
git -C $KERNEL_SOURCE apply $PROJECT_ROOT/patches/kernel/boot28-ps4-ack-6.18.21.patch
cp $PROJECT_ROOT/googlebook/ack-build28.config $KERNEL_SOURCE/.config
```

The same source setup works in Bash:

```bash
export KERNEL_SOURCE="$HOME/BOOT28/android-kernel-ps4"
export PROJECT_ROOT="$(git rev-parse --show-toplevel)"
git clone --branch android17-6.18-2026-06_r52 \
    https://android.googlesource.com/kernel/common "$KERNEL_SOURCE"
git -C "$KERNEL_SOURCE" rev-parse HEAD
git -C "$KERNEL_SOURCE" apply "$PROJECT_ROOT/patches/kernel/boot28-ps4-ack-6.18.21.patch"
cp "$PROJECT_ROOT/googlebook/ack-build28.config" "$KERNEL_SOURCE/.config"
```

The resolved base must be `3938c8d97142d5cf31543aa96f864a2cf832dda0`. Supply the firmware payloads from authorized local sources under `$KERNEL_SOURCE/firmware`; the config names the required files. Do not commit those firmware blobs. Set `ACK_PS4_SOURCE` and `JOBS`, then run the existing guarded builder:

```fish
set -gx ACK_PS4_SOURCE $KERNEL_SOURCE
set -gx JOBS 6
bash -c 'cd "$PROJECT_ROOT" && bash scripts/build-googlebook-kernel.sh --compile'
```

```bash
export ACK_PS4_SOURCE="$KERNEL_SOURCE"
export JOBS=6
bash "$PROJECT_ROOT/scripts/build-googlebook-kernel.sh" --compile
```

The kernel script checks the ACK version, baseline ancestry, configuration, embedded firmware list, and PS4 IRQ source state before compiling. This source snapshot is not a claim that the current kernel patch has passed a new PS4 boot test.

## Mesa and Minigbm

Android Minigbm changes are in the pinned AOSP patch set. The Mesa PS4 port has existing patch material under [`mesa/`](../../mesa/), but the exact Mesa 26.3.1 source commit and input archive used by the current local RadeonSI/RADV build are not yet recorded in a portable lock. The existing local Mesa build must therefore be treated as a supplied input until that source provenance is captured. Do not substitute the older Mesa 24.0.9 patch or advertise RADV as validated for Liverpool.

## Host validation tools

- QEMU system x86_64: `11.1.3`, the version required by `run-boot28-qemu-probe.py`.
- Kernel host compiler used on this machine: Clang/LLD `23.1.5`.
- The current host GPU is an AMD Renoir iGPU. VirGL results from it validate the Android userspace path only; they do not establish Liverpool/Gladius behavior.
- ADB public-key authorization files, QEMU overlays, serial logs, and VM disk images remain local test inputs and are not source artifacts.

## Local-only assets

Keep the original Ruby/Googlebook images, extracted proprietary binaries, development AVB signing key, PS4 firmware, and generated images outside Git. Record their hashes in local build reports. The project scripts must fail clearly when a required asset is absent; they must not silently substitute a different firmware, key, or image.
