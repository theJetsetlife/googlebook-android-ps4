# BOOT28 clean-room source and build setup

This setup gives another developer the same Android 17 source revisions and BOOT28 integration patches. It does not copy the 146 GiB working source tree into Git: AOSP source is fetched from Google using a versioned manifest, and the repository stores the manifest, patches, setup script, and validation records. The GitHub repository is `theJetsetlife/googlebook-android-ps4`; `cleanroom` is its only branch and its default branch.

## Pinned inputs

- Android 17 source: 1,087 projects pinned to individual Git commits in [`android17-full-pinned.xml`](aosp/manifests/android17-full-pinned.xml).
- Android Repo implementation: `v2.74.1`.
- Dedicated PS4 product: `gb01_ps4-cp2a-userdebug`, Android 17/API 37, `TARGET_ARCH_VARIANT=jaguar`, and generic runtime CPU dispatch. Its Soong/Kati graph passed `m -j6 nothing`; Cuttlefish remains an independent compile and virtualization reference.
- BOOT28 AOSP changes: the `core` patch profile under [`patches/aosp17/`](../../patches/aosp17/README.md).
- Kernel source and local changes: see [`SOURCE-LOCK.md`](SOURCE-LOCK.md).

The full manifest was exported with `repo manifest -r` from the synchronized Android 17 tree on 2026-12-04. It contains 1,087 project entries, each with a 40-character commit ID. Its remote URL is normalized to `https://android.googlesource.com/` so the manifest can be used from a local Git repository on another machine. SHA-256: `9c198bb3d1f42bad6ec813cd5660c75eafcfcbf6a4255fafceedfdd7d0afbadb`. The active HDD checkout also enumerated 1,087 projects; see `HANDOFF.md` for the current host paths and build state.

The older [`clean-android17-release.xml`](aosp/manifests/clean-android17-release.xml) pins a smaller 193-project dependency set used for targeted graph experiments. Use the full manifest for a clean-room source checkout.

## Host requirements

- Native Linux x86_64 with glibc 2.17 or newer. Debian, Ubuntu, and CachyOS are Linux host options; use the package manager for the selected distribution. The current BOOT28 build host is CachyOS. AOSP upstream publishes Ubuntu package names, so the list below gives Debian 12 (Bookworm) equivalents.
- AOSP's current full-build guidance calls for 64 GiB RAM and 400 GiB free disk (about 250 GiB for source plus 150 GiB for output). A six-core host takes substantially longer than Google's large build machines. Keep source and build output on a Linux filesystem with enough free space; targeted builds may use less, but size a new clean-room host for the full-build guidance.
- Use six build jobs initially on a six-core host. The preserved 8,384-action Cuttlefish component build used four jobs; the dedicated PS4 product graph validation used six.

### Arch Linux and CachyOS

Enable the `multilib` repository in `/etc/pacman.conf` before installing the 32-bit host libraries. Fish and Bash use the same `pacman` command:

```fish
sudo pacman -Syu --needed base-devel git gnupg flex bison zip unzip curl zlib xorgproto libx11 lib32-glibc lib32-zlib lib32-readline lib32-ncurses mesa libxml2 libxslt fontconfig python rsync openssl ncurses lz4 lzo libelf squashfs-tools jdk17-openjdk repo gperf bc pkgconf
```

```bash
sudo pacman -Syu --needed base-devel git gnupg flex bison zip unzip curl zlib xorgproto libx11 lib32-glibc lib32-zlib lib32-readline lib32-ncurses mesa libxml2 libxslt fontconfig python rsync openssl ncurses lz4 lzo libelf squashfs-tools jdk17-openjdk repo gperf bc pkgconf
```

Fish is optional when Bash is your primary shell. Install it only if needed with `sudo pacman -S --needed fish`.

Arch package names for multilib libraries use the `lib32-` prefix. The official Arch package database provides [`repo`](https://archlinux.org/packages/extra/any/repo/), [`lib32-glibc`](https://archlinux.org/packages/core/x86_64/lib32-glibc/), [`lib32-zlib`](https://archlinux.org/packages/multilib/x86_64/lib32-zlib/), [`lib32-readline`](https://archlinux.org/packages/multilib/x86_64/lib32-readline/), and [`lib32-ncurses`](https://archlinux.org/packages/multilib/x86_64/lib32-ncurses/). Arch and CachyOS are rolling distributions, so record host package versions with each build; AOSP source and patch revisions remain pinned independently.

### Debian 12 (Bookworm)

Install the Debian host packages from Fish or Bash:

```fish
sudo apt-get update
sudo apt-get install git gnupg flex bison build-essential zip curl zlib1g-dev libc6-dev-i386 x11proto-dev libx11-dev lib32z1-dev lib32readline-dev lib32ncurses-dev libgl1-mesa-dev libxml2-utils xsltproc unzip fontconfig python3 rsync libssl-dev libncurses-dev liblz4-tool lzop libelf-dev openjdk-17-jdk repo
```

```bash
sudo apt-get update
sudo apt-get install git gnupg flex bison build-essential zip curl zlib1g-dev libc6-dev-i386 x11proto-dev libx11-dev lib32z1-dev lib32readline-dev lib32ncurses-dev libgl1-mesa-dev libxml2-utils xsltproc unzip fontconfig python3 rsync libssl-dev libncurses-dev liblz4-tool lzop libelf-dev openjdk-17-jdk repo
```

Fish is optional when Bash is your primary shell. Install it only if needed with `sudo apt-get install fish`.

- Debian's `repo` launcher package is in `contrib`; enable that APT component if the package is unavailable. The project bootstrap pins the Repo client version used for synchronization. Android Clang, Rust, Java build tools, and other prebuilts are fetched from the pinned AOSP source.
- On other native Linux distributions, install the equivalent development packages and ensure `git`, Python 3, Bash, `repo`, and QEMU are available on `PATH`.
- QEMU `11.1.3` is the recorded version for BOOT28 probes. Strict TCG and host KVM profiles have separate results. Host-GPU acceleration validates Android userspace only, not the PS4 Liverpool GPU.

References: [AOSP host requirements](https://source.android.com/docs/setup/start/requirements) and Debian Bookworm package listings.

## Windows Subsystem for Linux

- Install or update WSL2 and install Debian using Microsoft's [WSL installation guide](https://learn.microsoft.com/windows/wsl/install/). Run the build commands inside the Debian Linux distribution.
- Keep the checkout and build output under Debian's Linux filesystem (for example `/home/<user>/BOOT28`), not `/mnt/c` or another Windows-mounted path. Microsoft documents slower Linux build I/O on Windows-mounted filesystems. Ensure the Windows volume that stores the WSL virtual disk has the required free space.
- Use KVM only if `/dev/kvm` is exposed. To try nested KVM, set `nestedVirtualization=true` in the Windows user `.wslconfig`, restart WSL from Windows, then confirm `/dev/kvm` inside Debian; otherwise use the strict TCG profile.
- WSLg or host-GPU acceleration validates Android userspace only, not the PS4 Liverpool GPU. Neither WSL2 nor the native Linux host establishes PS4 hardware equivalence.

References: [Microsoft WSL installation](https://learn.microsoft.com/windows/wsl/install/), [Microsoft WSL filesystem guidance](https://learn.microsoft.com/windows/wsl/filesystems), and [WSL advanced settings](https://learn.microsoft.com/windows/wsl/wsl-config).

The host VirGL path uses the developer machine's GPU to validate Android graphics userspace. It is not Liverpool GPU validation. Only the legacy DRM path with PS4 device behavior can establish PS4 display compatibility.

## Create the workspace

Clone this project branch, then choose a source volume with the free space above. Keep the repository checkout separate from the AOSP source and build output. These commands work in Fish and Bash:

```fish
git clone --branch cleanroom https://github.com/theJetsetlife/googlebook-android-ps4.git ~/googlebook-android-ps4
cd ~/googlebook-android-ps4
python3 scripts/bootstrap-boot28-cleanroom.py \
    --workspace ~/BOOT28/aosp-source \
    --out-dir ~/BOOT28/aosp-out \
    --jobs 6 \
    --profile core
```

```bash
git clone --branch cleanroom https://github.com/theJetsetlife/googlebook-android-ps4.git "$HOME/googlebook-android-ps4"
cd "$HOME/googlebook-android-ps4"
python3 scripts/bootstrap-boot28-cleanroom.py \
    --workspace "$HOME/BOOT28/aosp-source" \
    --out-dir "$HOME/BOOT28/aosp-out" \
    --jobs 6 \
    --profile core
```

The setup script refuses to replace a nonempty source directory, an existing `source/out` directory, or a build-output link pointing elsewhere. If Repo sync stops partway through, rerun with `--resume` to continue only that script's workspace. Do not use `--resume` on an unrelated AOSP checkout.

Profiles:

- `core`: HWC3 legacy KMS, Jaguar build variant, Cuttlefish reference compile support, runtime protobuf visibility, linear Minigbm, and Jaguar-safe crypto dispatch patches. The dedicated PS4 product graph now passes with this baseline.
- `mesa-gbm`: `core` plus the Mesa GBM allocator experiment (`0006`).
- `all`: `core` plus the Mesa GBM allocator experiment and the conditional Soong Aconfig API compatibility patch (`0007`).

The script applies patches idempotently. It stops if source content matches neither the pinned base nor the already-patched form.

## Validate the PS4 product graph with Fish

The external build output directory is supported by core patches 0012 and
0013. The cleanroom bootstrap records its configured `OUT_DIR`; use that path
for both product graph validation and later targeted builds:

```fish
cd ~/BOOT28/aosp-source/android17-full
set -gx OUT_DIR $HOME/BOOT28/aosp-out
bash -c 'source build/envsetup.sh && lunch gb01_ps4-cp2a-userdebug && m -j6 nothing'
```

## Validate the PS4 product graph with Bash

Run these commands on native Linux or inside Debian under WSL2. AOSP's
`envsetup.sh` must be sourced by Bash:

```bash
cd "$HOME/BOOT28/aosp-source/android17-full"
export OUT_DIR="$HOME/BOOT28/aosp-out"
bash -c 'source build/envsetup.sh && lunch gb01_ps4-cp2a-userdebug && m -j6 nothing'
```

The 4 December product graph passed this command in 21:10. It validates product
registration and generated Soong/Make graphs only; it does not compile the PS4
product binaries or assemble an image. `userdebug` is intentional for
development, including debuggability and permissive SELinux boot support.
Development still needs an explicit permissive boot argument; keep SELinux
enforcing for a release build.

The earlier 8,384-action component batch used the Cuttlefish x86_64 compile
context and is recorded in `HANDOFF.md`; do not treat its outputs as a PS4
product image. The dedicated PS4 target batch and its compiled artifacts are
recorded in the PS4 build report and artifact bundle below.

## Local-only assets and current limits

### Published compiled component bundle

The repository includes selected open AOSP binaries from the successful
`gb01_ps4-cp2a-userdebug` build in
[`artifacts/boot28-cp2a-userdebug-2026-12-04/`](../../artifacts/boot28-cp2a-userdebug-2026-12-04/).
It contains device init, `apexd`, the Jaguar-targeted bootstrap linker and
Bionic libraries, runtime and ADB APEX payloads, HWC3/Minigbm components, and
persistent-log tools. The bundle also carries the targeted build report and a
Ninja action-journal snapshot. Its manifest records SHA-256 hashes and
identifies the compiled files that still need compatibility validation.

Verify the checked-in bundle after cloning:

```fish
python3 scripts/verify-boot28-artifact-bundle.py artifacts/boot28-cp2a-userdebug-2026-12-04
```

```bash
python3 scripts/verify-boot28-artifact-bundle.py artifacts/boot28-cp2a-userdebug-2026-12-04
```

The binary bundle supports exact artifact comparison; it does not replace
rebuilding from pinned source and patches. It contains no local ADB
authorization key, AVB/APEX private key, Ruby partition, firmware, userdata,
or generated disk image. Runtime activation and QEMU/PS4 behavior are reported
separately.

Do not add the following files to Git:

- The Ruby/Googlebook system, vendor, product, or recovery images and their extracted proprietary contents.
- The development AVB private key or any signing credentials.
- Built kernels, Android images, QCOW2 disks, unreviewed temporary logs, or complete generated Soong output. The selected hash-manifested AOSP bundle above is the compiled-binary exception.
- PS4 firmware or other copyrighted firmware files.

Keep those assets in an operator-controlled directory and record their SHA-256 values in local build reports. A clean checkout can reproduce the pinned AOSP source and patch state; the complete Googlebook image still depends on local Ruby assets, the PS4 device product integration, and hardware-specific packaging documented in the task ledger. No physical PS4 result is implied by the host build.

## Updating the source lock

When the AOSP baseline intentionally changes, synchronize the reviewed source and export a new full manifest with `repo manifest -r`. Replace the checked-in manifest only after checking the project count, source revisions, patch applicability, and source diff. Record the new manifest hash and build result here. Never replace the full manifest with the 193-project dependency manifest.
