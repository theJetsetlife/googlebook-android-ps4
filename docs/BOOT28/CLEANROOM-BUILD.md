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

## Stage the PS4 userdebug product

The PS4 product scaffold is tracked in [`device/sony/ps4/`](../../device/sony/ps4/README.md), separately from Google's Android manifest. After the pinned source bootstrap, create or validate the workstation-local Ruby input manifest, then stage the tracked product files and that workstation's Android-format ADB **public** key. The matching private key stays on that workstation.

```bash
export AOSP_ROOT="$HOME/BOOT28/aosp-source/android17-full"
export BOOT28_RUBY_IMPORT_ROOT="$HOME/GB01"
python3 scripts/stage-boot28-ps4-product.py --write-local-manifest
python3 scripts/stage-boot28-ps4-product.py --aosp-root "$AOSP_ROOT" \
  --adb-public-key "$HOME/.android/adbkey.pub"
python3 scripts/stage-boot28-ps4-product.py --aosp-root "$AOSP_ROOT" \
  --adb-public-key "$HOME/.android/adbkey.pub" --apply
```

`--write-local-manifest` records hashes for the three required local Ruby reference files; it does not copy them into AOSP. The manifest's `imports` list must remain empty until each binary or proprietary asset has passed its own compatibility review. The staging script's first invocation is check-only; `--apply` performs the explicit source-tree write. Do not substitute another ADB key or commit `device/sony/ps4/adb_keys`, `local-imports.json`, or private credentials. See the product README for Fish commands and the local asset checks.

### Stage the PS4 GPU driver

Mesa is compiled with the NDK and enters the AOSP build as pinned vendor modules (see [Mesa provenance](MESA-PROVENANCE.md#vendor-integration-for-the-eng-image)). After building the API 37 graphics candidate, stage it; G01 refuses to compile if the staged files differ from the pins.

```bash
python3 scripts/stage-boot28-mesa-prebuilts.py stage \
  --candidate "$BOOT28_MESA_API37_OUT" --aosp "$AOSP_ROOT"
python3 scripts/stage-boot28-mesa-prebuilts.py check --aosp "$AOSP_ROOT"
```

## Acquire the required Googlebook/Ruby image bundle

Full cleanroom reproduction requires the Googlebook Ruby base image, its partition images and the physical
`GBVENDOR` image. They are extracted from Google's official Googlebook recovery image for the codename `ruby`
(a signed `android-desktop` recovery image, build 17068098; the frozen candidates below used 16452207). Download it yourself; it is Google's proprietary
software and is **not distributed** with this repository or its releases:

```bash
mkdir -p "$HOME/GB01/recovery"
curl -fL --retry 5 -C - \
  https://dl.google.com/device/recovery/ruby-user/17068098/recovery.zip \
  -o "$HOME/GB01/recovery/ruby-recovery.zip"
unzip -o "$HOME/GB01/recovery/ruby-recovery.zip" -d "$HOME/GB01/recovery"
```

The checked-in lock
[`ruby-image-bundle-candidate016-2026-12-05.json`](ruby-image-bundle-candidate016-2026-12-05.json)
records the size and SHA-256 of every image (and of the raw-disk chunks used for transport). After extracting the
partition images from the recovery image, check each hash against the lock, and do not substitute a different Ruby build: a missing image or a hash
mismatch must stop the build.

```bash
export BOOT28_BUILD_ROOT="$HOME/BOOT28"
python3 scripts/boot28-ruby-image-bundle.py verify \
  --bundle-dir "$BOOT28_BUILD_ROOT/private-downloads/ruby-candidate016" \
  --lock docs/BOOT28/ruby-image-bundle-candidate016-2026-12-05.json
python3 scripts/boot28-ruby-image-bundle.py restore \
  --asset-dir "$BOOT28_BUILD_ROOT/private-downloads/ruby-candidate016" \
  --lock docs/BOOT28/ruby-image-bundle-candidate016-2026-12-05.json \
  --output-dir "$BOOT28_BUILD_ROOT/private-assets/ruby-candidate016"
```

`BOOT28-development.raw` in the lock is a disk the maintainer assembled from Google's recovery image: the original
GPT records and the `super`, system and vendor bytes are kept, and the extra BOOT28 partitions are appended. Its hash
therefore differs from the recovery image's. `verify` and `restore` expect the transport layout the lock describes (the
raw disk as Zstandard chunks plus the individual partition images); if you extract the partition images yourself, compare
`sha256sum` of each with the lock instead.

The restored directory contains `BOOT28-development.raw`, `GBVENDOR.img`,
and all eleven AVB/LP partition images under `partitions/`. Use those paths as
the immutable source inputs for candidate construction. A missing image,
wrong chunk, or hash mismatch stops verification; do not substitute a
different Ruby build. The bundle contains no AVB or ADB private keys and does
not replace the separate local userdebug public-key staging step above.

### Moving the G01 inputs to a newer Ruby release

`sources.json` pins the current recovery image (`recovery`) and the previous one (`recovery_previous`). G01 reads its
twelve source partitions from a local manifest named by `BOOT28_G01_SOURCE_INPUTS`. To move from one Ruby release to
the next:

```bash
# carry the GB01 base disk over: partitions equal to the old release are replaced, GB01's own changes are kept
python3 scripts/boot28-rebase-ruby-disk.py --gb01 GB01-android.raw \
  --old-ruby old-recovery.raw --new-ruby new-recovery.raw \
  --out GB01-new.raw --report rebase-report.json
# record every source partition with its offset and hash, checked byte for byte against the disk
python3 scripts/boot28-g01-source-inputs.py --raw GB01-new.raw \
  --partitions extracted-partitions/ --gbvendor GBVENDOR.img --out source-inputs.json
```

The super partition layout may change between releases. `scripts/boot28_eng_lp_geometry.py` lists every reviewed
layout and refuses any other; add a new release's layout there after reviewing it. The ramdisk retention policy
(`ps4-eng-ramdisk-retention.json`) names the release's `init_boot` hash, and the development vbmeta keeps the source
vbmeta's rollback index.

Create a later versioned bundle from a reviewed candidate with:

```bash
python3 scripts/boot28-ruby-image-bundle.py package \
  --candidate-root "$BOOT28_BUILD_ROOT/candidates/candidate016-jaguar-libcrypto/assembled-next" \
  --output "$BOOT28_BUILD_ROOT/private-bundles/ruby-candidate016-v1" \
  --lock-output docs/BOOT28/ruby-image-bundle-candidate016-2026-12-05.json \
  --bundle-id candidate016-jaguar-libcrypto \
  --release-tag boot28-ruby-base-candidate016-2026-12-05
python3 scripts/boot28-ruby-image-bundle.py verify \
  --bundle-dir "$BOOT28_BUILD_ROOT/private-bundles/ruby-candidate016-v1" \
  --lock docs/BOOT28/ruby-image-bundle-candidate016-2026-12-05.json
```

After pushing the lock commit to `cleanroom`, verify repository privacy, create
a draft release at that branch, upload the exact package contents, and publish
only after all assets are present:

```bash
test "$(gh repo view theJetsetlife/googlebook-android-ps4 --json visibility --jq .visibility)" = PRIVATE
gh release create boot28-ruby-base-candidate016-2026-12-05 \
  --repo theJetsetlife/googlebook-android-ps4 --target cleanroom \
  --title "BOOT28 Ruby base images — Candidate 016" \
  --draft --prerelease --latest=false \
  --notes "Private, checksum-locked Ruby base image inputs for BOOT28 cleanroom reconstruction."
gh release upload boot28-ruby-base-candidate016-2026-12-05 \
  "$BOOT28_BUILD_ROOT/private-bundles/ruby-candidate016-v1/README.md" \
  "$BOOT28_BUILD_ROOT/private-bundles/ruby-candidate016-v1/ruby-image-bundle.lock.json" \
  "$BOOT28_BUILD_ROOT/private-bundles/ruby-candidate016-v1/assets/"*
gh release edit boot28-ruby-base-candidate016-2026-12-05 \
  --repo theJetsetlife/googlebook-android-ps4 --draft=false \
  --prerelease --latest=false
```

Do not replace an existing release or lock; use a new immutable bundle ID,
release tag, and lock file for every revised image set. The publication workflow
uses a draft so a download cannot see a partial image set.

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

## Rebuild the Jaguar AES consumer group

Five system binaries embed the affected Abseil hash routine. Their protobuf library also serves `/system/bin/apexd`, which uses C++ types from the protobuf headers during APEX activation. Candidate 017 retained the Ruby `apexd` when it replaced the library and crashed during bootstrap. Build and stage the client from the same Soong graph to test that ABI boundary. Run the batch after staging the `core` profile, PS4 product and local userdebug ADB public key.

```bash
scripts/build-boot28-ps4-isa-consumers.sh \
  "$HOME/BOOT28/aosp-source/android17-full" \
  "$HOME/BOOT28/aosp-out" 6
```

The wrapper selects `gb01_ps4-cp2a-userdebug` and builds `libprotobuf-cpp-full`, `libprotobuf-cpp-lite`, `pbtombstone`, `service.incremental`, `libGLESv2_angle`, and `apexd`. Each run checks the source-input lock and the resolved manifest and records the product configuration, build log, and SHA-256 and size of every installed ELF under `OUT_DIR/boot28-build-evidence/ps4-jaguar-isa-consumers/<UTC-run-id>/`. The first five files alone reproduce the Candidate 017 replacement set.

On 5 December the original five targets completed 4,828 Ninja steps in 31:30. The full build took 44:54 and returned zero. The [five-binary build report](reports/ps4-jaguar-isa-consumer-build-2026-12-05.json) records their hashes and static Jaguar ISA checks.

The earlier 8,384-action component batch used the Cuttlefish x86_64 compile
context and is recorded in `HANDOFF.md`; do not treat its outputs as a PS4
product image. The dedicated PS4 target batch and its compiled artifacts are
recorded in the PS4 build report and artifact bundle below.

## Reproducible binary and proprietary image assets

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

Keep the image bytes out of ordinary Git commits. Their actual files are
required and included in the versioned private release bundle described
above. Commit the lock, packaging, verification, and restoration tools so a
foreign workstation can fetch and reconstruct the same inputs.

Keep these credentials and device materials out of both Git and the image
release bundle:

- The development AVB private key or any signing credentials.
- The ADB private key. Stage the matching public key locally as described above.
- PS4 firmware or other copyrighted firmware files.
- QCOW2 overlays, user data, unreviewed temporary logs, or complete generated Soong output.

A clean checkout plus the locked private image release provides the complete
Googlebook/Ruby image inputs. Hardware-specific firmware remains a separate
authorized input and must be hash-locked before a build that consumes it. No
physical PS4 result is implied by host builds or QEMU probes.

## Restore a complete build root from the private releases

A candidate recipe needs more than the Ruby images. `candidate024q-virgl-010`, the working QEMU desktop, also uses derived inputs that are produced by earlier candidates or separate builds:

- the Candidate 022 system image and the Candidate 023 disk image;
- the Jaguar BoringSSL, zlib and libhwui builds;
- the Mesa/minigbm VirGL libraries;
- `fec`;
- the pinned QEMU 11.1.3 build, the QEMU kernel, initramfs and boot arguments.

These travel in a second private release, the cleanroom input bundle, which `scripts/boot28-cleanroom-input-bundle.py` packages, verifies and restores. Its lock, [`cleanroom-input-bundle-candidate024q-virgl-010-2026-12-07.json`](cleanroom-input-bundle-candidate024q-virgl-010-2026-12-07.json), records the SHA-256 and size of every file, uncompressed chunk and asset, along with each input's provenance note. The bundle also carries:

- the QEMU firmware directory;
- the kernel's `.config` and build log;
- the libhwui link statement;
- the preserved working-desktop evidence bundle.

`scripts/inventory-boot28-cleanroom.py` reports, for a recipe, which inputs any uploaded lock covers. An input that no lock covers exists only on the local build drive.

Restore a build root using only GitHub, then rebuild the candidate:

```fish
python3 scripts/restore-boot28-cleanroom.py --build-root /path/to/new-build-root \
  --inputs-tag boot28-cleanroom-inputs-candidate024q-virgl-010-2026-12-07
env BOOT28_BUILD_ROOT=/path/to/new-build-root python3 scripts/inventory-boot28-cleanroom.py \
  --recipe docs/BOOT28/recipes/candidate024q-virgl-010.json \
  --lock docs/BOOT28/ruby-image-bundle-candidate016-2026-12-05.json \
  --lock docs/BOOT28/cleanroom-input-bundle-candidate024q-virgl-010-2026-12-07.json
env BOOT28_BUILD_ROOT=/path/to/new-build-root python3 scripts/build-boot28-candidate.py \
  --recipe docs/BOOT28/recipes/candidate024q-virgl-010.json --work /path/to/work \
  --steps system,gbvendor,vbmeta,assemble
```

```bash
python3 scripts/restore-boot28-cleanroom.py --build-root /path/to/new-build-root \
  --inputs-tag boot28-cleanroom-inputs-candidate024q-virgl-010-2026-12-07
BOOT28_BUILD_ROOT=/path/to/new-build-root python3 scripts/inventory-boot28-cleanroom.py \
  --recipe docs/BOOT28/recipes/candidate024q-virgl-010.json \
  --lock docs/BOOT28/ruby-image-bundle-candidate016-2026-12-05.json \
  --lock docs/BOOT28/cleanroom-input-bundle-candidate024q-virgl-010-2026-12-07.json
BOOT28_BUILD_ROOT=/path/to/new-build-root python3 scripts/build-boot28-candidate.py \
  --recipe docs/BOOT28/recipes/candidate024q-virgl-010.json --work /path/to/work \
  --steps system,gbvendor,vbmeta,assemble
```

The build still needs the development signing keys through `BOOT28_AVB_KEY` and `BOOT28_APEX_KEY_DIR`; neither release contains them. The restored QEMU binary is the exact build the probes used, but it links against host libraries. On another host, rebuild it from the pinned source and [`qemu/qemu-11.1.3-osxsave.patch`](qemu/qemu-11.1.3-osxsave.patch).

The derived inputs are uploaded because not every one has a committed script that rebuilds it bit for bit. Their provenance notes record each one's source revision and build method. A provenance note documents a build; only a matching rebuild proves it.

A third private release, `boot28-cleanroom-android-ps4-extras-2026-12-07` (lock [`cleanroom-android-ps4-extras-2026-12-07.json`](cleanroom-android-ps4-extras-2026-12-07.json)), holds the remaining Android-on-PS4 files that were kept only on the build drive:

- earlier snapshots of the `device/sony/ps4` scaffold from the AOSP checkout;
- the Android TV kernel configuration fragment, the Baikal Android build target and the embed script from the `linux-psx` PS4 kernel checkout.

Restore them with `scripts/boot28-cleanroom-input-bundle.py restore`.

The working AOSP tree for this candidate is reproducible from Git. On 7 December the full checkout that built the Jaguar libhwui matched the pinned manifest in all 1,087 projects. All 15 core patches (0001–0005, 0008–0017) verified, and no local change was left unexplained ([`source-parity-2026-12-07.json`](reports/source-parity-2026-12-07.json)). Its `device/sony/ps4` matches this repository apart from the locally staged `adb_keys`. Patch 0017 is now part of the bootstrap patch sets; before this it was applied by hand, so a bootstrap would have produced a tree without it. Its build output is not kept; rebuild it from that tree.

## Updating the source lock

When the AOSP baseline intentionally changes, synchronize the reviewed source and export a new full manifest with `repo manifest -r`. Replace the checked-in manifest only after checking the project count, source revisions, patch applicability, and source diff. Record the new manifest hash and build result here. Never replace the full manifest with the 193-project dependency manifest.
