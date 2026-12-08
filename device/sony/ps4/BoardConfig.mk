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

# The PS4 Linux loader supplies the ACK kernel and starts the Android
# initramfs. Do not select a PC bootloader or Cuttlefish kernel here.
TARGET_NO_BOOTLOADER := true
TARGET_NO_KERNEL := true

# Do not add TARGET_NATIVE_BRIDGE_ARCH until the Ruby bridge binary and its
# Jaguar compatibility have been validated as local inputs.
