#!/usr/bin/env bash
# Create a regular-file FAT32 filesystem for the existing 64 MiB EFI-SYSTEM slot.
set -euo pipefail
if [[ $# != 2 ]]; then
  echo 'Usage: prepare-boot28-fat32.sh BOOT_BUNDLE NEW_FAT32_IMAGE' >&2
  exit 2
fi
bundle=$(realpath "$1")
image=$(realpath -m "$2")
[[ ! -e "$image" ]] || { echo 'Output already exists' >&2; exit 1; }
for name in bzImage initramfs.cpio.gz bootargs.txt vram.txt; do
  [[ -s "$bundle/$name" ]] || { echo "Missing $name" >&2; exit 1; }
done
truncate -s 67108864 "$image"
mkfs.fat -F 32 -n BOOT28 "$image"
mcopy -i "$image" "$bundle/bzImage" "$bundle/initramfs.cpio.gz" \
  "$bundle/bootargs.txt" "$bundle/vram.txt" ::/
mdir -i "$image" ::/
