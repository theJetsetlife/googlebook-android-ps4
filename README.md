# Googlebook Android for PlayStation 4

This repository develops BOOT28, a native Android 17 `ENG` port for the PlayStation 4 (product `gb01_ps4`). The PS4 platform identity, properties and build provenance are native to this port. The Googlebook Ruby desktop environment is a compatibility input that supplies the desktop functionality, GMS and Chrome; its desktop services are adapted to the PS4, not removed and not used as the platform identity. Work combines Android platform integration with the PS4 kernel, graphics, input, audio, and boot support.

**Development status — 12 December 2026 (PS4 hardware testing):** the ENG image boots on the console from the external SSD through the Linux loader into Android userspace on the Android common kernel 6.18.21 (the 7.3.0 rebase is not adopted). Netconsole and the on-device log partition capture every boot. Earlier hardware boots fixed, in turn: a FIPS self-test reboot (the static recompiler now never rewrites a module that checks its own integrity), netd's missing kernel options, the missing OpenGL ES driver (Mesa 26.3.1 RadeonSI, GBM and RADV on both vendor partitions) and a flags bug in a recompiler stub. On 12 December two consecutive boots reached SurfaceFlinger, the boot animation and system_server on the Liverpool GPU (RadeonSI, ACO, 1920x1080 at 60 Hz with no missed frames). The first stalled in a deadlock between audioserver and the desktop audio HAL, which waited for a Bluetooth audio module that a Ruby platform property enables; the property is now part of the product. The second ran without that deadlock and with far fewer emulator traps, but system_server was killed about once a minute: the connectivity module forces an RCU grace period through a `PF_KEY` socket and the kernel lacked `CONFIG_NET_KEY`, so every network-statistics read threw. The current build adds `NET_KEY` and the other Android base options the kernel lacked; removes `mem=5G` (it capped the physical address, so Android saw 1.9 GB instead of about 5 GB beside the 3 GB VRAM carve-out); replaces the donor BoringSSL, which requires SHA, ADX and BMI2, with the source-built, CPU-dispatching library in five Google APEXes and vendor; runs the static recompiler over the native code inside every APEX payload (the ART runtime alone held 27,071 BMI2/AVX2 sites) and re-signs each changed package with an engineering key; and ships seven ChromeOS-only services disabled, each with its boot evidence ([service integration](docs/BOOT28/SERVICE-INTEGRATION.md)). This build has not yet been booted. See the [plan](docs/BOOT28/PLAN.md) and the [handoff](docs/BOOT28/HANDOFF.md).

### Evidence levels

Every claim in this repository is labelled by how it was established. *Implemented* means the code or configuration exists, *compiled* means it built, *QEMU-tested* means it ran under the strict Jaguar TCG profile, and *hardware-tested* means it ran on a PlayStation 4. A higher level is never implied by a lower one, and QEMU virtio graphics says nothing about Liverpool or Gladius.

## Start here

| If you need to… | Read |
|---|---|
| Supply the Ruby disk and partition images | [Where the Ruby image comes from](docs/BOOT28/CLEANROOM-BUILD.md#acquire-the-required-googlebookruby-image-bundle) |
| Understand current progress and blockers | [BOOT28 engineering handoff](docs/BOOT28/HANDOFF.md) |
| See the plan, the re-evaluated gates and the open work | [Plan](docs/BOOT28/PLAN.md) (detail and history: [stability plan](docs/BOOT28/PLAN-platform-stability.md)) |
| Process a new Ruby release incrementally (content-addressed store) | [Incremental releases](docs/BOOT28/INCREMENTAL-RELEASES.md) |
| Check an assembled image for unresolved symbols | [`scripts/boot28_image_link_check.py`](scripts/boot28_image_link_check.py) with [`image-link-baseline.json`](docs/BOOT28/image-link-baseline.json) |
| Adapt prebuilt x86-64 binaries to Jaguar ahead of time | [`scripts/boot28_static_recompile.py`](scripts/boot28_static_recompile.py), driven by the rewriter [`scripts/boot28_ndk_isa_rewrite.py`](scripts/boot28_ndk_isa_rewrite.py) |
| Set up a reproducible source and build environment | [Clean-room build guide](docs/BOOT28/CLEANROOM-BUILD.md) |
| Check pinned source revisions and local-only inputs | [Source lock](docs/BOOT28/SOURCE-LOCK.md) |
| Find project documentation by topic | [Documentation index](docs/README.md) |
| Build the PS4 Android common kernel | [`scripts/build-googlebook-kernel.sh`](scripts/build-googlebook-kernel.sh) with the fragments in [`googlebook/kernel-boot24/`](googlebook/kernel-boot24/) |
| Rebuild a candidate from locked inputs | [`scripts/build-boot28-candidate.py`](scripts/build-boot28-candidate.py) with a recipe from [`docs/BOOT28/recipes/`](docs/BOOT28/recipes/) |
| Check a binary for CPU-baseline code Jaguar cannot run | [`scripts/boot28-isa-guard-scan.py`](scripts/boot28-isa-guard-scan.py) (dispatch-aware) and [`scripts/boot28-isa-audit.py`](scripts/boot28-isa-audit.py) (every instruction) |
| See which Ruby components assume ChromeOS or newer CPUs | [Ruby platform dependencies](docs/BOOT28/ruby-chromeos-platform-dependencies.md) |
| Prepare a code change | [Contributor guide](CONTRIBUTING.md); CI runs [`cleanroom-checks`](.github/workflows/cleanroom-checks.yml) on every push |

## Project target

| Area | Intended implementation |
|---|---|
| Operating system | Android 17, API 37, `ENG` variant only (`gb01_ps4-cp2a-eng`) |
| Desktop | Googlebook Ruby desktop functionality, integrated as a compatibility input on the PS4 platform |
| Processor | AMD Jaguar x86_64, with compatible compiler output and runtime dispatch |
| Kernel | Android common kernel 6.18.21 with PS4 hardware patches (the 7.3.0 rebase is not adopted) |
| Graphics | Liverpool/Gladius AMDGPU, Mesa RadeonSI and Minigbm |
| Display composition | Android AIDL HWC3 with a legacy KMS path for the PS4 driver |
| Performance target | Native 1920×1080 with frame pacing near 60 FPS |

These are engineering targets, not a statement that each component is working in the current candidate. See the handoff for evidence and limits.

## Verified build result (earlier `userdebug` graph and component builds)

These results come from the early `userdebug` validation builds, before the project moved to `ENG` only. The acceptance environment is the physical PS4: results from QEMU or Cuttlefish are not acceptance evidence.

### Dedicated PS4 product graph

On 4 December, `gb01_ps4-cp2a-userdebug` completed its initial `m -j6 nothing` pass in 21:10. After adding authenticated ADB TCP, the graph regenerated with `m -j2 nothing` in 27:07 and exit status 0. The generated metadata confirms the local `adb_keys` source and `persist.adb.tcp.port=5555`. The build used Android 17/API 37, `TARGET_ARCH=x86_64`, `TARGET_ARCH_VARIANT=jaguar`, and `TARGET_CPU_VARIANT=generic`. The graph report records the external-kernel OTA metadata warning. No product binaries or product build.prop were compiled by this validation.

See the [product graph report](docs/BOOT28/reports/product-graph-2026-12-04.json) and [PS4 product scaffold](device/sony/ps4/README.md).

The earlier Cuttlefish-reference build completed 8,384 Ninja actions with a successful Soong exit. It built HWC3, Minigbm, Android runtime components, apexd, and nonsecure KeyMint for `aosp_cf_x86_64_pc-cp2a-userdebug`. In that target list, `init` resolved to a FAKE package and `adbd` to a host executable, not device binaries. The build report records those module resolutions and artifact hashes.

The output is a Cuttlefish compile-context build. It is not a PS4 image and has not been installed or booted. See the [Cuttlefish build report](docs/BOOT28/build-reports/targeted-components-2026-12-04.json).

The dedicated PS4 component build then completed 20,435 Ninja steps in 1:30:26. It compiled device first- and second-stage init, device adbd and its APEX, runtime APEX, apexd, HWC3 DRM, Minigbm allocator/mapper, and log persistence for `gb01_ps4-cp2a-userdebug`. Artifact hashes and exact build targets are in the [PS4 build report](docs/BOOT28/build-reports/ps4-targeted-components-2026-12-04.json). A selected 19-binary AOSP artifact bundle, two logpersist symlinks, that build report, and the Ninja action journal are stored in [`artifacts/boot28-cp2a-userdebug-2026-12-04/`](artifacts/boot28-cp2a-userdebug-2026-12-04/). It contains no ADB authorization key, signing private key, Ruby image, or disk image.

Separate host-built system, product, vendor, and `init_boot` partition candidates now incorporate the runtime, Bionic/linker, userdebug/logpersist settings, local ADB key input, HWC3, and Minigbm outputs. EROFS metadata and AVB checks passed for these partitions. The local ADB public key is not published; each developer must supply their own key. Guest authentication, APEX activation, Android boot, and root ADB remain unverified until Candidate 012 is run in QEMU. Security HALs were not part of the PS4 component batch. No PS4 HDMI output or Liverpool acceleration has been established.

## Engineering records

- [BOOT28 task ledger](docs/BOOT28-TASK-LEDGER.md) — implementation state and outstanding work.
- [HWC3 legacy KMS integration](patches/aosp17/README.md) — patch scope and application instructions.
- [QEMU probe harness](scripts/run-boot28-qemu-probe.py) — reproducible VM launch and diagnostics entry point.
- [Jaguar instruction compatibility audit](docs/BOOT28/ISA-COMPATIBILITY-AUDIT.md) — CPU compatibility evidence and open work.
- [Minigbm and Jaguar build notes](docs/BOOT28-MINIGBM-JAGUAR-REBUILD.md) — allocator build and compatibility findings.
- [Security HAL integration](docs/BOOT28-SECURITY-HALS.md) — Android service configuration and security limits.
- [PS4 kernel probe](docs/BOOT28-KERNEL-PROBE.md) — kernel-only test scope and captured results.

## Build environments

The clean-room guide supports Fish and Bash on native Linux, including Arch/CachyOS and Debian, plus Debian under Windows Subsystem for Linux 2. Keep AOSP source and build output on a Linux filesystem with sufficient free space. Physical PS4 USB deployment is a separate, hardware-dependent step.

QEMU `Virtio` and host-GPU runs validate Android userspace paths. They do not validate Liverpool graphics or PS4 display hardware; strict TCG and KVM results are recorded separately.

## Proprietary Googlebook/Ruby image inputs

The Ruby disk, `GBVENDOR` and the source partition images are extracted from Google's official Googlebook recovery image for the codename `ruby` (build 17068098, CL3B.260622.301.R2, downloaded from Google's recovery service; earlier candidates used build 16452207). They are not distributed with this repository or its releases. The recovery archive and raw image hashes are pinned in [`googlebook/sources.json`](googlebook/sources.json), and the 16452207 partition images of the frozen candidates in [`docs/BOOT28/ruby-image-bundle-candidate016-2026-12-05.json`](docs/BOOT28/ruby-image-bundle-candidate016-2026-12-05.json); the [clean-room guide](docs/BOOT28/CLEANROOM-BUILD.md) explains how to supply them and check them against the lock before assembling a candidate.

Keep AVB private keys, signing credentials, user data, PS4 firmware, and generated candidate images out of Git and out of release assets. Developers still provide their own local signing keys and ADB public key.

## Repository history

The repository has one default branch, `cleanroom`. Earlier ChromeOS and OpenFyde materials remain under `docs/legacy`; they describe historical work and are not the active Android build path.
