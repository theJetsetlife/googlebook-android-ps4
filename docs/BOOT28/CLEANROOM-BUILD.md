# BOOT28 clean-room source and build setup

This setup gives another developer the same Android 17 source revisions and BOOT28 integration patches. It does not copy the 146 GiB working source tree into Git: AOSP source is fetched from Google using a versioned manifest, and the repository stores the manifest, patches, setup script, and validation records.

## Pinned inputs

- Android 17 source: 1,087 projects pinned to individual Git commits in [`android17-full-pinned.xml`](aosp/manifests/android17-full-pinned.xml).
- Android Repo implementation: `v2.74.1`.
- Product compile context: `aosp_cf_x86_64_pc-cp2a-userdebug`, Android 17/API 37, `TARGET_ARCH_VARIANT=jaguar`, and generic runtime CPU dispatch.
- BOOT28 AOSP changes: the `core` patch profile under [`patches/aosp17/`](../../patches/aosp17/README.md).
- Kernel source and local changes: see [`SOURCE-LOCK.md`](SOURCE-LOCK.md).

The full manifest was exported with `repo manifest -r` from the synchronized Android 17 tree on 2026-12-04. It contains 1,087 project entries, each with a 40-character commit ID. Its remote URL is normalized to `https://android.googlesource.com/` so the manifest can be used from a local Git repository on another machine. SHA-256: `9c198bb3d1f42bad6ec813cd5660c75eafcfcbf6a4255fafceedfdd7d0afbadb`.

The older [`clean-android17-release.xml`](aosp/manifests/clean-android17-release.xml) pins a smaller 193-project dependency set used for targeted graph experiments. Use the full manifest for a clean-room source checkout.

## Host requirements

- Linux x86_64. CachyOS and Ubuntu 24.04 are suitable host environments.
- 64 GiB RAM recommended; use six parallel jobs on a six-core host and lower the count if memory or thermal limits are reached.
- At least 250 GiB free on the source workspace volume and 120 GiB free on the build-output volume. If output is placed beside the source, the same volume must meet both requirements.
- Git, Python 3.10 or newer, Bash, curl, unzip, zip, rsync, and the standard AOSP build packages: `bc`, `bison`, `build-essential`, `flex`, `g++-multilib`, `gcc-multilib`, `git`, `gnupg`, `gperf`, `lib32readline-dev`, `lib32z1-dev`, `libelf-dev`, `liblz4-tool`, `libncurses-dev`, `libssl-dev`, `libxml2-utils`, `lzop`, `openjdk-17-jdk`, `python3`, `rsync`, `squashfs-tools`, `xsltproc`, and `zlib1g-dev`.
- The `repo` launcher available on `PATH`. The bootstrap pins its internal Repo client to `v2.74.1`.
- QEMU `11.1.3` for the BOOT28 probe scripts; the strict TCG Jaguar profile and host KVM profile have separate results.

Host packages are prerequisites, not Android source inputs. Android Clang, Rust, Java build tools, and other prebuilts are fetched at the pinned AOSP revisions.

The host VirGL path uses the developer machine's GPU to validate Android graphics userspace. It is not Liverpool GPU validation. Only the legacy DRM path with PS4 device behavior can establish PS4 display compatibility.

## Create the workspace

Clone this project branch, then choose a source volume with the free space above. Keep the repository checkout separate from the AOSP source and build output.

```fish
git clone --branch minigbm-host-validation https://github.com/theJetsetlife/chromeos-ps4.git ~/chromeos-ps4-boot28
cd ~/chromeos-ps4-boot28
python3 scripts/bootstrap-boot28-cleanroom.py \
    --workspace /mnt/aosp-build/BOOT28-clean \
    --out-dir /mnt/aosp-build/BOOT28-clean-out \
    --jobs 6 \
    --profile core
```

The setup script refuses to replace a nonempty source directory, an existing `source/out` directory, or a build-output link pointing elsewhere. If Repo sync stops partway through, rerun with `--resume` to continue only that script's workspace. Do not use `--resume` on an unrelated AOSP checkout.

Profiles:

- `core`: HWC3 legacy KMS, Jaguar build variant, Cuttlefish compile context, runtime protobuf visibility, linear Minigbm, and Jaguar-safe crypto dispatch patches. This is the current baseline.
- `mesa-gbm`: `core` plus the Mesa GBM allocator experiment (`0006`).
- `all`: `core` plus the Mesa GBM allocator experiment and the conditional Soong Aconfig API compatibility patch (`0007`).

The script applies patches idempotently. It stops if source content matches neither the pinned base nor the already-patched form.

## Build with Fish

The script prints the commands for the configured paths. The equivalent build steps are:

```fish
cd /mnt/aosp-build/BOOT28-clean/android17-full
set -gx OUT_DIR out
bash -c 'source build/envsetup.sh && lunch aosp_cf_x86_64_pc-cp2a-userdebug && m -j6 nothing'
bash -c 'source build/envsetup.sh && lunch aosp_cf_x86_64_pc-cp2a-userdebug && m -j6 android.hardware.composer.hwc3-service.drm gralloc.minigbm libgbm com.android.runtime libc libm linker libcrypto libssl libz init adbd apexd android.hardware.security.keymint-service.nonsecure'
```

`OUT_DIR=out` is intentional: `source/out` is a symlink to the chosen output volume, and Soong requires the output path to remain within its source-tree view. `userdebug` is intentional for development, including debuggability and permissive SELinux boot support. Development still needs an explicit permissive boot argument; keep SELinux enforcing for a release build.

The module batch is a targeted integration build, not a full Android image build. The product currently used to compile Android components is Cuttlefish x86_64; it is not the final PS4 device product and is not evidence of PS4 boot or hardware acceleration.

## Local-only assets and current limits

Do not add the following files to Git:

- The Ruby/Googlebook system, vendor, product, or recovery images and their extracted proprietary contents.
- The development AVB private key or any signing credentials.
- Built kernels, Android images, QCOW2 disks, temporary logs, or generated Soong output.
- PS4 firmware or other copyrighted firmware files.

Keep those assets in an operator-controlled directory and record their SHA-256 values in local build reports. A clean checkout can reproduce the pinned AOSP source and patch state; the complete Googlebook image still depends on local Ruby assets, the PS4 device product integration, and hardware-specific packaging documented in the task ledger. No physical PS4 result is implied by the host build.

## Updating the source lock

When the AOSP baseline intentionally changes, synchronize the reviewed source and export a new full manifest with `repo manifest -r`. Replace the checked-in manifest only after checking the project count, source revisions, patch applicability, and source diff. Record the new manifest hash and build result here. Never replace the full manifest with the 193-project dependency manifest.
