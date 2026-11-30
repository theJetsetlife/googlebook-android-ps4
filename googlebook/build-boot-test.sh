#!/usr/bin/env bash
# Diskless PS4 ACK hardware bring-up. No recovery image or disk is modified.
set -euo pipefail
if [[ $# != 4 ]]; then
  echo "Usage: $0 ACK_TREE STRAWBERRY_ARCHIVE THEBE_ARCHIVE NEW_OUTPUT_DIR" >&2
  exit 2
fi
src=$(realpath "$1")
strawberry=$(realpath "$2")
thebe=$(realpath "$3")
out=$(realpath -m "$4")
[[ -f "$src/.config" && -f "$src/arch/x86/boot/bzImage" ]] || { echo "Start with the successful GPU build" >&2; exit 1; }
[[ ! -e "$out" && "$out" != *' '* ]] || { echo "Use a new output directory without spaces" >&2; exit 1; }
for tool in make clang ld.lld tar gzip sha256sum readelf; do
  command -v "$tool" >/dev/null || { echo "Missing $tool" >&2; exit 1; }
done
echo "1907c294af846ccf34197ad6e944734c524362d2c8a90879ff508ba69ab19629  $strawberry" | sha256sum -c -
echo "14ce98046aa669f7b285e45493ae2ac895ba9eda787995318900af559ebbe5ab  $thebe" | sha256sum -c -
mkdir -p "$out/firmware/amdgpu" "$out/usb"
cp "$src/.config" "$out/config.before"
cp "$src/arch/x86/boot/bzImage" "$out/bzImage.before"
# Embed only render-engine firmware; media codecs are not yet ported.
fw=()
for chip in liverpool gladius_a gladius_b; do
  for block in pfp me ce mec mec2; do fw+=("amdgpu/${chip}_${block}.bin"); done
done
for chip in liverpool gladius; do
  for block in rlc sdma sdma1; do fw+=("amdgpu/${chip}_${block}.bin"); done
done
members=()
for blob in "${fw[@]}"; do members+=("linux-v7.3.4/extra_firmware/$blob"); done
tar -xzf "$strawberry" -C "$out/firmware" --strip-components=2 "${members[@]}"
for blob in "${fw[@]}"; do [[ -s "$out/firmware/$blob" ]] || exit 1; done
tar -xOzf "$thebe" thebe-initramfs-latest/rootfs/bin/busybox > "$out/busybox"
chmod 755 "$out/busybox"
if readelf -l "$out/busybox" | grep -q INTERP; then echo "BusyBox is not static" >&2; exit 1; fi
cd "$src"
required=(X86_EXTENDED_PLATFORM X86_PS4 PCI PCI_MSI DRM DRM_AMDGPU DRM_AMDGPU_CIK DRM_FBDEV_EMULATION VT VT_CONSOLE FRAMEBUFFER_CONSOLE USB USB_XHCI_HCD USB_XHCI_AEOLIA SATA_AHCI SCSI BLK_DEV_SD USB_STORAGE HID HID_GENERIC USB_HID BLK_DEV_INITRD RD_GZIP DEVTMPFS PROC_FS SYSFS TMPFS FW_LOADER FAT_FS VFAT_FS NLS_CODEPAGE_437 NLS_ISO8859_1)
for sym in "${required[@]}"; do scripts/config --enable "$sym"; done
scripts/config --set-str EXTRA_FIRMWARE "${fw[*]}"
scripts/config --set-str EXTRA_FIRMWARE_DIR "$out/firmware"
scripts/config --set-str LOCALVERSION "-ps4-boot-test"
scripts/config --disable LOCALVERSION_AUTO
make LLVM=1 HOSTCFLAGS="-Wno-error=unused-but-set-global" olddefconfig
for sym in "${required[@]}"; do
  grep -qx "CONFIG_$sym=y" .config || { echo "Missing built-in CONFIG_$sym" >&2; exit 1; }
done
make LLVM=1 HOSTCFLAGS="-Wno-error=unused-but-set-global" -k -j"${JOBS:-$(nproc)}" bzImage 2>&1 | tee "$out/build.log"
cp .config "$out/config.boot-test"
cp arch/x86/boot/bzImage "$out/usb/bzImage"
cat > "$out/init" <<'INIT'
#!/bin/busybox sh
export PATH=/bin
/bin/busybox --install -s /bin
mount -t proc proc /proc
mount -t sysfs sysfs /sys
mount -t devtmpfs devtmpfs /dev
mount -t tmpfs tmpfs /run
echo "PS4 ACK diagnostic initramfs: reached userspace"
{
  uname -a
  cat /proc/cmdline
  cat /proc/cpuinfo
  cat /proc/interrupts
  echo "PCI devices and drivers:"
  for p in /sys/bus/pci/devices/*; do
    echo "$p"
    cat "$p/vendor" "$p/device" "$p/class"
    ls -l "$p/driver"
  done
  echo "DRM nodes:"
  ls -l /dev/dri /sys/class/drm
  for p in /sys/class/drm/card*-*/status; do
    [ ! -f "$p" ] || { echo "$p"; cat "$p"; }
  done
  echo "Storage:"
  cat /proc/partitions
  echo "USB:"
  ls -l /sys/bus/usb/devices
  echo "Network:"
  ls -l /sys/class/net
  echo "Kernel log:"
  dmesg
} > /run/ps4-boot-report.txt 2>&1
echo "Diagnostics: /run/ps4-boot-report.txt"
echo "No storage has been mounted. Use a dedicated USB stick to save the report."
while true; do
  setsid cttyhack /bin/sh
  sleep 1
done
INIT
# The kernel's own newc generator creates console device nodes without sudo.
cat > "$out/initramfs.list" <<LIST
dir /bin 755 0 0
dir /dev 755 0 0
dir /proc 555 0 0
dir /sys 555 0 0
dir /run 755 0 0
dir /mnt 755 0 0
nod /dev/console 600 0 0 c 5 1
nod /dev/null 666 0 0 c 1 3
file /bin/busybox $out/busybox 755 0 0
file /init $out/init 755 0 0
LIST
usr/gen_init_cpio "$out/initramfs.list" | gzip -9 > "$out/usb/initramfs.cpio.gz"
gzip -t "$out/usb/initramfs.cpio.gz"
printf '%s\n' 'panic=0 clocksource=tsc consoleblank=0 net.ifnames=0 radeon.cik_support=0 amdgpu.cik_support=1 amdgpu.dpm=0 drm.debug=0x1e loglevel=7 ignore_loglevel console=ttyS0,115200n8 console=tty0 rdinit=/init video=HDMI-A-1:1920x1080@60' > "$out/usb/bootargs.txt"
printf '1024\n' > "$out/usb/vram.txt"
(cd "$out/usb" && sha256sum bzImage initramfs.cpio.gz bootargs.txt vram.txt > SHA256SUMS)
echo "Boot-test artifacts: $out/usb"
echo "Copy only to a dedicated existing FAT32 USB volume; this is not an installer."
