# Documentation index

Use this page to find current project status, setup instructions, and engineering evidence. The [root README](../README.md) summarizes the project for first-time visitors. Current status is maintained in the [BOOT28 handoff](BOOT28/HANDOFF.md); older reports remain dated records of earlier candidates.

## Project status and reproducibility

| Document | Purpose |
|---|---|
| [BOOT28 handoff](BOOT28/HANDOFF.md) | Active source paths, latest build result, evidence limits, and next work |
| [Task ledger](BOOT28-TASK-LEDGER.md) | Completed work, in-progress tasks, and open blockers |
| [Clean-room build guide](BOOT28/CLEANROOM-BUILD.md) | Linux, Arch/CachyOS, Debian, WSL2, Fish, and Bash setup |
| [Source lock](BOOT28/SOURCE-LOCK.md) | Pinned AOSP manifest, kernel base, patches, and local-only inputs |
| [Candidate 017 runtime report](BOOT28/reports/candidate017-jaguar-runtime-2026-12-05.json) | Strict Jaguar TCG runs, APEX bootstrap failure, and causal classification |
| [Jaguar consumer build report](BOOT28/reports/ps4-jaguar-isa-consumer-build-2026-12-05.json) | Coordinated five-consumer build, ELF hashes, Build IDs, and static ISA audit |
| [Cuttlefish component build report](BOOT28/build-reports/targeted-components-2026-12-04.json) | Reference-product build, module resolution, artifact hashes, and scope |
| [PS4 component build report](BOOT28/build-reports/ps4-targeted-components-2026-12-04.json) | Dedicated PS4 build command, artifact hashes, and validation limits |
| [Compiled AOSP artifact bundle](../artifacts/boot28-cp2a-userdebug-2026-12-04/) | Selected PS4 userdebug binaries, hashes, build report, and Ninja action journal; excludes keys and disk images |
| [PS4 product graph report](BOOT28/reports/product-graph-2026-12-04.json) | Dedicated product lunch configuration, graph generation, and remaining package warning |
| [Dependency inventory](BOOT28/DEPENDENCY-INVENTORY.md) | Runtime and product dependencies under investigation |

## Android platform and security

| Document | Purpose |
|---|---|
| [HWC3 link report](BOOT28-HWC3-LINK-REPORT.md) | Android composer build and integration evidence |
| [Security HAL notes](BOOT28-SECURITY-HALS.md) | KeyMint, Gatekeeper, SharedSecret, and software security service configuration |
| [Historical Soong source failure](BOOT28-SOONG-BUILD-BLOCKER.md) | Earlier source-volume I/O failure, superseded by the current successful build |
| [Candidate 011 security and logging](BOOT28/validation/candidate011-opencv-and-debug-logging.md) | Runtime diagnostics and unresolved OpenCV CPU-baseline failure |
| [Security HAL staging gap](BOOT28/validation/security-hal-staging-gap.md) | Missing implementation and registration evidence |
| [Runtime APEX signing gap](BOOT28/validation/runtime-apex-signing-gap.md) | APEX compatibility and signing requirements |

## CPU, graphics, and display

| Document | Purpose |
|---|---|
| [Jaguar ISA audit](BOOT28/ISA-COMPATIBILITY-AUDIT.md) | Unsupported instruction inventory, dispatch checks, and source-backed findings |
| [Minigbm/Jaguar rebuild](BOOT28-MINIGBM-JAGUAR-REBUILD.md) | Android allocator and compiler compatibility notes |
| [Minigbm linear backend](BOOT28/validation/minigbm-amdgpu-linear.md) | Host AMDGPU buffer allocation and RadeonSI interop evidence |
| [Minigbm candidate comparison](BOOT28/validation/minigbm-candidate-path-comparison.md) | Alternative allocator paths and compatibility findings |
| [Minigbm GFX7 audit](BOOT28/validation/minigbm-gfx7-static-audit.md) | Static Liverpool/GFX7 allocation review |
| [HWC3 legacy-KMS patch notes](../patches/aosp17/README.md) | Patch contents, dependencies, and integration details |

## Kernel and device validation

| Document | Purpose |
|---|---|
| [Kernel probe](BOOT28-KERNEL-PROBE.md) | BOOT28 kernel-only boot test and netconsole capture |
| [QEMU probe harness](../scripts/run-boot28-qemu-probe.py) | VM launch profiles and guest diagnostics entry point |
| [Host preflight](BOOT28/validation/host-preflight.md) | Host-side image and candidate checks |
| [Development image candidate](BOOT28/validation/development-image-candidate.md) | Candidate assembly state and release limits |
| [QEMU runtime results](BOOT28/validation/qemu-runtime-candidate-007.md) | Earlier bounded Android boot evidence under QEMU |
| [Graphics and crypto continuation](BOOT28/validation/virtio-and-crypto-continuation.md) | QEMU test path and runtime cryptography work |

## Earlier project work

- [Googlebook Android integration](../googlebook/README.md)
- [ACK kernel build history](../googlebook/ACK-BUILD17.md)
- [BOOT25 graphics and PKG inputs](../googlebook/boot25/README.md)
- [Archived ChromeOS/OpenFyde boot map](legacy/BOOT-MAP.md)

Historical validation reports are not evidence about the current candidate unless the handoff explicitly identifies the same artifact and test conditions.
