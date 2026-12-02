# Googlebook Android 17 for PlayStation 4

This repository’s GitHub slug is retained from an earlier project name. The active target is **Googlebook Android 17 (API 37) on PS4**, using the Ruby desktop environment.

## Target architecture

- AMD Jaguar x86_64 with Jaguar-compatible userspace binaries
- PS4 ACK 6.18.21 kernel and existing PS4 hardware support
- AMDGPU with Mesa 26.3.1 RadeonSI (OpenGL) and RADV (Vulkan)
- Minigbm and Android AIDL HWC3 using the PS4 legacy KMS backend
- Native Android desktop and gaming target at 1920×1080, with 60 FPS as the performance target

## Current status

BOOT28 integration is in progress. The HWC3 integration is applied to the Android 17 source checkout. Soong graph validation has not completed: module discovery encounters an input/output error in the mounted Android source tree. No BOOT28 Android userspace image or successful BOOT28 hardware test is claimed.

## Development notes

- [Googlebook integration and boot plan](googlebook/README.md)
- [ACK 6.18.21 hardware baseline](googlebook/ACK-BUILD17.md)
- [BOOT25 graphics integration](googlebook/boot25/README.md)
- [BOOT27 KMS audit](googlebook/boot27/KMS-AUDIT.md)
- [BOOT28 Minigbm/Jaguar rebuild notes](docs/BOOT28-MINIGBM-JAGUAR-REBUILD.md)
- [BOOT28 security HAL notes](docs/BOOT28-SECURITY-HALS.md)
- [Archived earlier project README](docs/LEGACY-PS4-CHROMEOS.md)

The archived README records the former release workflow; it is not the active Android build or boot path.
