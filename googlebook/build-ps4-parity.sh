#!/usr/bin/env bash
# Incremental candidate from a successfully built and verified hardware kernel.
set -euo pipefail
B=$(cd "$(dirname "$0")" && pwd -P)
if [[ $# != 5 ]]; then
  echo "Usage: $0 ACK_TREE REFERENCE_TREE EXISTING_COMPLETE_CFG NEW_OUTPUT_DIR hardware-ccp|android" >&2
  exit 2
fi
A=$(realpath "$1")
R=$(realpath "$2")
C=$(realpath "$3")
O=$(realpath -m "$4")
case "$5" in
  hardware-ccp) F="$B/ps4-ack-ccp.cfg";;
  android) F="$B/ps4-ack-android.cfg";;
  *) echo "Unknown candidate mode" >&2; exit 2;;
esac
[[ -f "$A/.config" && -s "$A/arch/x86/boot/bzImage" && -s "$A/vmlinux" && -f "$C" ]] || { echo "Missing previous successful build or profile" >&2; exit 1; }
[[ ! -e "$O" && "$O" != "$A" && "$O" != "$A/"* && "$O" != "$R" && "$O" != "$R/"* ]] || { echo "Choose a new external output directory" >&2; exit 1; }
mkdir -p "$O/previous" "$O/review"
cd "$A"
exec > >(tee "$O/build.log") 2>&1
scripts/extract-ikconfig arch/x86/boot/bzImage > "$O/previous/config.embedded"
python3 "$B/check-ack-hardware.py" "$O/previous/config.embedded" --platform-fragment "$C"
cp .config "$O/previous/config.local"
cp arch/x86/boot/bzImage vmlinux System.map "$O/previous/"
python3 "$B/sync-ps4-irq.py" "$A" --check
python3 "$B/sync-ps4-sdhci.py" "$A" --check
python3 "$B/sync-ps4-decompressor.py" "$A" --check
python3 "$B/sync-ps4-ccp.py" "$A" "$R" --apply
python3 "$B/sync-ps4-ccp.py" "$A" "$R" --check
cat "$C" "$B/ps4-ack-peripherals.cfg" "$F" > "$O/complete.cfg"
bash scripts/kconfig/merge_config.sh -m -O "$O/review" "$O/previous/config.embedded" "$B/ps4-ack-hardware.cfg" "$O/complete.cfg"
make LLVM=1 ARCH=x86_64 KCONFIG_CONFIG="$O/review/.config" olddefconfig
python3 "$B/check-ack-hardware.py" "$O/review/.config" --platform-fragment "$O/complete.cfg"
cp "$O/review/.config" .config
cp .config "$O/config.resolved"
# Retain prior objects; Kbuild recompiles changed dependencies.
make LLVM=1 ARCH=x86_64 KCFLAGS="-march=btver2 -mtune=btver2 -Os" \
  KAFLAGS="-march=btver2 -mtune=btver2" \
  HOSTCFLAGS="-Wno-error=unused-but-set-global" -j"$(nproc)" bzImage
scripts/extract-ikconfig arch/x86/boot/bzImage > "$O/config.embedded"
python3 "$B/check-ack-hardware.py" "$O/config.embedded" --platform-fragment "$O/complete.cfg"
cmp "$O/config.resolved" "$O/config.embedded"
cp arch/x86/boot/bzImage vmlinux System.map "$O/"
(cd "$O" && sha256sum bzImage vmlinux System.map config.embedded > SHA256SUMS)
echo "Built $5 candidate: $O/bzImage"
echo "Physical hardware and Android vendor ABI remain unverified."
