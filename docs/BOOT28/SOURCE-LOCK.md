# BOOT28 source lock

This file distinguishes pinned open-source inputs from local assets. Git commits and checksums identify the source used to prepare this clean-room snapshot; they do not imply that the resulting candidate has passed runtime or PS4 hardware acceptance.

## Android 17

- Full manifest: [`android17-full-pinned.xml`](aosp/manifests/android17-full-pinned.xml)
- Projects: 1,087
- Repo client: `v2.74.1`
- Manifest SHA-256: `9c198bb3d1f42bad6ec813cd5660c75eafcfcbf6a4255fafceedfdd7d0afbadb`
- Source release: Android `android17-release`; every project is pinned to its own 40-character Git commit.
- Resolved checkout parity: **verified** against the 5 December `repo manifest -r` export and reproducibility run. All 1,087 project paths, names, normalized repository URLs and resolved commits match the pinned manifest; there are no added, missing or revision-mismatched projects. The active export SHA-256 is `940514d566538f0e3f491b7bf5999e9b85e286dbd2e2bd060d674025c01f7f62`; the follow-up run matched all 1,087 projects and verified all 14 core patches with no unexplained differences.
- The active manifest export records `fetch=".."`, while the pinned lock records the equivalent absolute `https://android.googlesource.com/` remote. Their raw XML hashes are expected to differ. The parity tool resolves remote URLs before comparing projects.
- All fourteen required `core` patches pass a stack-aware reverse-apply check over scratch copies in reverse profile order. This validates overlapping Jaguar refinements 0014–0016 together with the earlier patches without changing the AOSP checkout. The 4 December Repo status capture contains 33 local status entries across eight projects: 30 tracked modifications and 3 untracked files. Each source file is covered by the core patches except `external/protobuf/Android.bp.orig`, which is a verified intermediate copy matching patch 0004 applied to the pinned file; it is not a build input. The two untracked HWC3 source files are covered by patch 0001.
- Machine-readable project-level evidence: [`source-parity-2026-12-04.json`](reports/source-parity-2026-12-04.json). Reproduce the comparison with [`report-boot28-source-parity.py`](../../scripts/report-boot28-source-parity.py), using an existing `repo manifest -r` export and `repo status` capture; the script does not sync or modify AOSP.
- Product graph: `gb01_ps4-cp2a-userdebug`; target ISA variant `jaguar`, generic runtime CPU dispatch. Soong and Kati graph generation passed via `m -j6 nothing`. A coordinated Jaguar consumer batch completed 4,828 Ninja actions for `libprotobuf-cpp-full`, `libprotobuf-cpp-lite`, `pbtombstone`, `service.incremental`, and `libGLESv2_angle`. The five ELF static audit found no unsupported or undecoded ISA; see [`ps4-jaguar-isa-consumer-build-2026-12-05.json`](reports/ps4-jaguar-isa-consumer-build-2026-12-05.json). Cuttlefish remains an independent compile/virtualization reference.

## PS4 ACK kernel

- Upstream: `https://android.googlesource.com/kernel/common`
- Base tag: `android17-6.18-2026-06_r52`
- Base commit: `3938c8d97142d5cf31543aa96f864a2cf832dda0`
- Development source snapshot: [`boot28-ps4-ack-6.18.21.patch`](../../patches/kernel/boot28-ps4-ack-6.18.21.patch)
- Snapshot: 353 source files, 232,086 insertions, and 392 deletions, exported from the base tag through the current BOOT28 kernel source tree. It excludes the generated `bzImage-build13` binary.
- Patch SHA-256: `c6b8ec2536637fa86877c2508db59ddc0f07c48e675ea7788d7ae75f3c0b0463`
- Configuration: [`ack-build28.config`](../../googlebook/ack-build28.config), SHA-256 `69bd8dec5a5b67065f542b8c3a577089dd7a2ed75380a4af255f62ea822827e2`. Its firmware directory is the portable source-relative path `firmware`.

Run these commands from the repository root to recreate the kernel source in Fish:

```fish
set -gx KERNEL_SOURCE "$HOME/BOOT28/android-kernel-ps4"
set -gx PROJECT_ROOT (git rev-parse --show-toplevel)
git clone --branch android17-6.18-2026-06_r52 \
    https://android.googlesource.com/kernel/common $KERNEL_SOURCE
git -C $KERNEL_SOURCE rev-parse HEAD
git -C $KERNEL_SOURCE apply $PROJECT_ROOT/patches/kernel/boot28-ps4-ack-6.18.21.patch
git -C $KERNEL_SOURCE apply $PROJECT_ROOT/patches/kernel/boot28-ps4-display-setup-recovery.patch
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
git -C "$KERNEL_SOURCE" apply "$PROJECT_ROOT/patches/kernel/boot28-ps4-display-setup-recovery.patch"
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

The exact Mesa 26.3.1 release archive, peeled Git commit, two patches applied by the build, cross toolchains, Meson options, source-tree audit, output hashes, and Android staging normalization are recorded in [`MESA-PROVENANCE.md`](MESA-PROVENANCE.md) and [`mesa-provenance.json`](reports/mesa-provenance.json). The historical compile used NDK r28c and Android API 35. A separate API 37 build completed with verified NDK r30 and produced a normalized host candidate; its output is kept separately and does not replace or relabel the historical API 35 artifacts. Use [`build-boot28-mesa-api37.sh`](../../scripts/build-boot28-mesa-api37.sh) for API 37 and [`build-boot28-mesa.sh`](../../scripts/build-boot28-mesa.sh) for the historical API 35 default. Neither compile establishes RADV runtime behavior or Liverpool hardware validation.

## Host validation tools

- QEMU system x86_64: `11.1.3`, the version required by `run-boot28-qemu-probe.py`.
- Kernel host compiler used on this machine: Clang/LLD `23.1.5`.
- The current host GPU is an AMD Renoir iGPU. VirGL results from it validate the Android userspace path only; they do not establish Liverpool/Gladius behavior.
- ADB public-key authorization files, QEMU overlays, serial logs, and VM disk images remain local test inputs and are not source artifacts.

### QEMU TCG patches

- Upstream QEMU v11.1.3 commit: `005c61c0ef6f6ae615283440b4bb7be51b2c6ddd`.
- Apply [`qemu-11.1.3-osxsave.patch`](qemu/qemu-11.1.3-osxsave.patch) first (SHA-256 `efed59ce0ffe6003ff180b0396299e1f3e3e29db24419cb1ed295943f50817ae`), then [`qemu-11.1.3-vaes-cpuid.patch`](qemu/qemu-11.1.3-vaes-cpuid.patch) (SHA-256 `d5729bd244c92afb07696bfbc0be8896a4b3853da1d7ab971b86cacbdaee586c`).
- The resulting isolated binary SHA-256 is `ba953f95df416a4e6de9c33cf232c656ddf09afb9bed5fe82a64cae9f9b1e0b4`. The OSXSAVE and AES/VAES guest regressions both pass; see [`qemu-11.1.3-vaes-cpuid.json`](qemu/qemu-11.1.3-vaes-cpuid.json).
- The CPUID regression does not claim Android boot or PS4 CPU equivalence. Candidate 016 was rerun with the rebuilt kernel: `apexd-bootstrap` passed and the run advanced to a Rust symbol-link failure in `prng_seeder`. Full Android boot, authenticated ADB, Ruby, and PS4 hardware remain unvalidated; see [`candidate016-vaes128-kernel-validation-2026-12-05.json`](reports/candidate016-vaes128-kernel-validation-2026-12-05.json).
- Candidate 017 rebuilt the five Abseil consumers together and passed their static Jaguar ISA audit. Two strict TCG runs and one fast-KVM host-CPU diagnostic reached APEX scanning but all ended with an `apexd-bootstrap` SIGSEGV. One TCG run also logged an ext4 workqueue/mount failure; that message did not recur and is not established as the cause. No unsupported instruction, init SIGILL, or kernel panic was observed. See [`candidate017-jaguar-runtime-2026-12-05.json`](reports/candidate017-jaguar-runtime-2026-12-05.json); process-level root cause, Android boot, authenticated ADB, Ruby, and PS4 hardware remain unverified.

## Required proprietary image inputs

The cleanroom needs the original Googlebook/Ruby base disk, `GBVENDOR`, and all source partition images, extracted from Google's official Googlebook recovery image for the codename `ruby` (build 17068098, `https://dl.google.com/device/recovery/ruby-user/17068098/recovery.zip`; the frozen candidates used build 16452207). They are proprietary and not distributed with this repository. The recovery hashes are pinned in [`googlebook/sources.json`](../../googlebook/sources.json); the 16452207 partition hashes and raw-image chunk layout are pinned in
[`ruby-image-bundle-candidate016-2026-12-05.json`](ruby-image-bundle-candidate016-2026-12-05.json).
Supply and verify these images before candidate assembly; the scripts fail
on missing or mismatched inputs. Keep AVB/ADB private keys, PS4 firmware, and
generated candidates out of Git and out of the image release. Stage the
matching userdebug ADB public key locally as documented in
[`CLEANROOM-BUILD.md`](CLEANROOM-BUILD.md).
