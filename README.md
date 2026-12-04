# Googlebook Android for PlayStation 4

This repository develops an Android 17 port for the PlayStation 4 while preserving the Googlebook Ruby desktop environment. Work combines Android platform integration with the existing PS4 kernel, graphics, input, audio, and boot support.

**Development status — 4 December 2026:** The dedicated `gb01_ps4-cp2a-userdebug` product passed Soong graph generation and a targeted component build of 20,435 Ninja steps. The selected Android components compiled, but no complete image has been assembled or booted. The earlier 8,384-action build used the separate Cuttlefish compile context. Ruby startup, physical HDMI scanout, and Liverpool acceleration remain unverified.

## Start here

| If you need to… | Read |
|---|---|
| Understand current progress and blockers | [BOOT28 engineering handoff](docs/BOOT28/HANDOFF.md) |
| Set up a reproducible source and build environment | [Clean-room build guide](docs/BOOT28/CLEANROOM-BUILD.md) |
| Check pinned source revisions and local-only inputs | [Source lock](docs/BOOT28/SOURCE-LOCK.md) |
| Find project documentation by topic | [Documentation index](docs/README.md) |
| Prepare a code change | [Contributor guide](CONTRIBUTING.md) |

## Project target

| Area | Intended implementation |
|---|---|
| Operating system | Android 17, API 37, `userdebug` during development |
| Desktop | Existing Googlebook Ruby environment |
| Processor | AMD Jaguar x86_64, with compatible compiler output and runtime dispatch |
| Kernel | Existing PS4 Android Common Kernel 6.18.21 hardware stack |
| Graphics | Liverpool/Gladius AMDGPU, Mesa RadeonSI and Minigbm |
| Display composition | Android AIDL HWC3 with a legacy KMS path for the PS4 driver |
| Performance target | Native 1920×1080 with frame pacing near 60 FPS |

These are engineering targets, not a statement that each component is working in the current candidate. See the handoff for evidence and limits.

## Verified build result

### Dedicated PS4 product graph

On 4 December, `gb01_ps4-cp2a-userdebug` completed its initial `m -j6 nothing` pass in 21:10. After adding authenticated ADB TCP, the graph regenerated with `m -j2 nothing` in 27:07 and exit status 0. The generated metadata confirms the local `adb_keys` source and `persist.adb.tcp.port=5555`. The build used Android 17/API 37, `TARGET_ARCH=x86_64`, `TARGET_ARCH_VARIANT=jaguar`, and `TARGET_CPU_VARIANT=generic`. The graph report records the external-kernel OTA metadata warning. No product binaries or product build.prop were compiled by this validation.

See the [product graph report](docs/BOOT28/reports/product-graph-2026-12-04.json) and [PS4 product scaffold](device/sony/ps4/README.md).

The earlier Cuttlefish-reference build completed 8,384 Ninja actions with a successful Soong exit. It built HWC3, Minigbm, Android runtime components, apexd, and nonsecure KeyMint for `aosp_cf_x86_64_pc-cp2a-userdebug`. In that target list, `init` resolved to a FAKE package and `adbd` to a host executable, not device binaries. The build report records those module resolutions and artifact hashes.

The output is a Cuttlefish compile-context build. It is not a PS4 image and has not been installed or booted. See the [Cuttlefish build report](docs/BOOT28/build-reports/targeted-components-2026-12-04.json).

The dedicated PS4 component build then completed 20,435 Ninja steps in 1:30:26. It compiled device first- and second-stage init, device adbd and its APEX, runtime APEX, apexd, HWC3 DRM, Minigbm allocator/mapper, and log persistence for `gb01_ps4-cp2a-userdebug`. Artifact hashes and exact build targets are in the [PS4 build report](docs/BOOT28/build-reports/ps4-targeted-components-2026-12-04.json). A separate `adb_keys` target build compiled the staged local public key into product output. The userdebug product now configures authenticated ADB TCP on 5555; that property was added after the module build and needs to be included in the next product-image build. This does not establish guest authentication or root access. See the [ADB integration report](docs/BOOT28/reports/adb-key-integration-2026-12-04.json). Security HALs were not part of the PS4 component batch. No complete image, QEMU boot, Ruby desktop startup, PS4 HDMI output, or Liverpool acceleration has been established.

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

## Local inputs and security

Do not commit AVB private keys, signing credentials, proprietary Googlebook/Ruby images, user data, PS4 firmware, or generated disk images. These assets must be supplied locally. The project documents hashes and interfaces where possible without publishing restricted inputs.

## Repository history

The repository has one default branch, `cleanroom`. Earlier ChromeOS and OpenFyde materials remain under `docs/legacy`; they describe historical work and are not the active Android build path.
