# BOOT28 PS4 x86_64 board scaffold.
# Kernel/loader packaging and actual image extents remain external and
# unvalidated; the existing PS4 ACK kernel is not rebuilt by this target.

TARGET_BOARD_PLATFORM := ps4
TARGET_BOOTLOADER_BOARD_NAME := PS4
TARGET_ARCH := x86_64
TARGET_ARCH_VARIANT := jaguar
TARGET_CPU_VARIANT := generic
TARGET_CPU_VARIANT_RUNTIME := generic
TARGET_CPU_ABI := x86_64

# Ahead-of-time compilation and the generated dalvik.vm.isa.x86_64.features
# property use the Jaguar feature set; AVX2 and BMI2 are absent on this CPU.
DEX2OAT_TARGET_INSTRUCTION_SET_FEATURES := ssse3,sse4.1,sse4.2,avx,popcnt

# The PS4 Linux loader supplies the ACK kernel and starts the Android
# initramfs. Do not select a PC bootloader or Cuttlefish kernel here.
TARGET_NO_BOOTLOADER := true
TARGET_NO_KERNEL := true

# ro.hwui.use_vulkan: HWUI renders with GL on Mesa RadeonSI until RADV is verified on
# the PS4 GPU (see device.mk).
TARGET_USES_VULKAN := false

# Android's ARM64 native bridge runs ARM64 app code on the x86_64 Jaguar
# platform. The final system candidate verifies the donor bridge ELF, exported
# NativeBridgeItf, binfmt handlers, and guest runtime files. Physical app/JNI
# compatibility remains a G03/G04 acceptance gate.
TARGET_NATIVE_BRIDGE_ARCH := arm64
TARGET_NATIVE_BRIDGE_ARCH_VARIANT := armv8-a
TARGET_NATIVE_BRIDGE_ABI := arm64-v8a
