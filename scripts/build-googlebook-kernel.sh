#!/usr/bin/env bash
# Googlebook bring-up: retain the original Strawberry PS4 source and known-good
# ChromeOS kernel config. No PS4 source edits or ACK backport patches.
set -euo pipefail
B=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
: "${PS4_SOURCE:?Set PS4_SOURCE to the original Strawberry 7.3.4 source}"
: "${PS4_WORKING_CONFIG:?Set PS4_WORKING_CONFIG to the actual working ChromeOS kernel .config}"
SRC=$(realpath "$PS4_SOURCE")
BASE=$(realpath "$PS4_WORKING_CONFIG")
OUT=$(realpath -m "${GOOGLEBOOK_KERNEL_OUT:-$B/work/googlebook/strawberry-kernel}")
[[ ! -e "$OUT" ]] || { echo "Choose a new output directory; existing builds preserved" >&2; exit 1; }
[[ -f "$SRC/Makefile" && -f "$SRC/build.sh" && -s "$BASE" ]] || exit 1
version=$(awk '$1=="VERSION"{v=$3} $1=="PATCHLEVEL"{p=$3} $1=="SUBLEVEL"{s=$3} END{print v "." p "." s}' "$SRC/Makefile")
[[ "$version" == 7.3.4 ]] || { echo "Expected original Strawberry 7.3.4" >&2; exit 1; }
for tool in make clang ld.lld flex bison bc perl python3; do
  command -v "$tool" >/dev/null || { echo "Missing $tool" >&2; exit 1; }
done
for sym in X86_PS4 PS4_ICCNODE USB_XHCI_AEOLIA DRM_AMDGPU DRM_AMDGPU_CIK; do
  grep -qx "CONFIG_$sym=y" "$BASE" || { echo "Working config missing CONFIG_$sym=y" >&2; exit 1; }
done
mkdir -p "$OUT"
cp "$BASE" "$OUT/config.working"
cp "$BASE" "$OUT/.config"
cfg() { "$SRC/scripts/config" --file "$OUT/.config" "$@"; }
# Only adjust Android-facing kernel features. Preserve all PS4 platform and
# graphics settings, and the full original firmware list.
required=(ANDROID_BINDER_IPC ANDROID_BINDERFS BLK_DEV_DM DM_VERITY DM_CRYPT EXT4_FS EROFS_FS EROFS_FS_XATTR EROFS_FS_SECURITY EROFS_FS_ZIP DEVTMPFS BLK_DEV_INITRD RD_GZIP RD_LZ4 DMA_SHARED_BUFFER DMABUF_HEAPS DMABUF_HEAPS_SYSTEM SYNC_FILE SECURITY SECURITY_SELINUX TMPFS_XATTR FS_ENCRYPTION)
for sym in "${required[@]}"; do cfg --enable "$sym"; done
cfg --set-str ANDROID_BINDER_DEVICES binder,hwbinder,vndbinder
# Resolve the original embedded firmware from the same source archive.
fw=$(sed -n 's/^CONFIG_EXTRA_FIRMWARE="\(.*\)"/\1/p' "$BASE")
[[ " $fw " == *" amdgpu/liverpool_rlc.bin "* ]] || { echo "Working config lacks Liverpool firmware" >&2; exit 1; }
for blob in $fw; do
  [[ -s "$SRC/extra_firmware/$blob" ]] || { echo "Missing original firmware: $blob" >&2; exit 1; }
done
cfg --set-str EXTRA_FIRMWARE_DIR "$SRC/extra_firmware"
cfg --disable LOCALVERSION_AUTO
cfg --set-str LOCALVERSION "-Strawberry-Googlebook"
# The existing hardware build uses these Jaguar compiler settings.
export KCFLAGS="-march=btver2 -mtune=btver2 -Os"
export KAFLAGS="-march=btver2 -mtune=btver2"
MAKE=(make -C "$SRC" O="$OUT" ARCH=x86_64 LLVM=1 -j"${JOBS:-$(nproc)}" HOSTCFLAGS="-Wno-error=incompatible-pointer-types-discards-qualifiers")
"${MAKE[@]}" olddefconfig
for sym in "${required[@]}"; do
  grep -qx "CONFIG_$sym=y" "$OUT/.config" || { echo "Android requirement did not resolve: CONFIG_$sym" >&2; exit 1; }
done
python3 - "$OUT/config.working" "$OUT/.config" <<'PY'
import sys,re
def config(p):
    return dict(re.findall(r'^(CONFIG_[A-Z0-9_]+)=(.*)$',open(p).read(),re.M))
a,b=map(config,sys.argv[1:])
# Do not allow Kconfig to change the existing platform, GPU, storage,
# interrupt, display, or input choices as a side effect of Android options.
prefixes=('CONFIG_PS4','CONFIG_X86_PS4','CONFIG_AMD_IOMMU','CONFIG_IRQ_REMAP','CONFIG_PCI_MSI','CONFIG_DRM','CONFIG_FB','CONFIG_FRAMEBUFFER','CONFIG_USB','CONFIG_HID','CONFIG_SATA','CONFIG_ATA','CONFIG_SCSI','CONFIG_EXTRA_FIRMWARE')
diff=[(k,a.get(k),b.get(k)) for k in sorted(a.keys()|b.keys()) if k.startswith(prefixes) and k!='CONFIG_EXTRA_FIRMWARE_DIR' and a.get(k)!=b.get(k)]
if diff:
    for k,x,y in diff: print(f'{k}: {x} -> {y}',file=sys.stderr)
    raise SystemExit('Unexpected hardware configuration changes; review before building')
PY
"$SRC/scripts/diffconfig" "$OUT/config.working" "$OUT/.config" > "$OUT/config.diff"
if [[ "${1:-}" == --compile ]]; then
  "${MAKE[@]}" bzImage
  mkdir "$OUT/out"
  cp "$OUT/arch/x86/boot/bzImage" "$OUT/.config" "$OUT/out/"
  (cd "$OUT/out" && sha256sum bzImage > SHA256SUMS)
  echo "Candidate: $OUT/out/bzImage"
else
  echo "Configuration audit only: $OUT/config.diff"
fi
echo "Reuse the original working loader and boot files. Do not use the custom ACK loader."
echo "Android userspace, vendor module ABI and graphics HAL compatibility remain unverified."
