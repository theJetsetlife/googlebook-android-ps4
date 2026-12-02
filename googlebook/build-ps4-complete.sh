#!/usr/bin/env bash
# Complete PS4 hardware integration candidate; never deploy to a console.
set -euo pipefail
B=$(cd "$(dirname "$0")/.." && pwd -P)
if [[ $# != 4 ]]; then
  echo "Usage: $0 ACK_TREE STRAWBERRY_7.3.4_TREE WORKING_CONFIG NEW_OUTPUT_DIR" >&2
  exit 2
fi
A=$(realpath "$1")
R=$(realpath "$2")
C=$(realpath "$3")
O=$(realpath -m "$4")
[[ -f "$A/.config" && -f "$C" && -f "$R/Makefile" ]] || { echo "Missing source or config" >&2; exit 1; }
[[ "$A" != "$R" && "$O" != "$A" && "$O" != "$R" && "$O" != "$A/"* && "$O" != "$R/"* ]] || { echo "Use separate source, reference and output directories" >&2; exit 1; }
[[ ! -e "$O" ]] || { echo "Output already exists; use a new directory" >&2; exit 1; }
for t in python3 git make clang ld.lld llvm-nm llvm-objcopy flex bison zstd; do
  command -v "$t" >/dev/null || { echo "Missing build tool: $t" >&2; exit 1; }
done
git -C "$A" merge-base --is-ancestor 3938c8d97142d5cf31543aa96f864a2cf832dda0 HEAD
mkdir -p "$O"
cp "$A/.config" "$O/config.before"
git -C "$A" diff HEAD > "$O/source.before.diff"
git -C "$A" status --short > "$O/source.before.status"
exec > >(tee "$O/build.log") 2>&1
# Preview all stages first. Fail on an unexpected source anchor.
python3 "$B/googlebook/sync-ps4-irq.py" "$A" > "$O/irq.preview"
python3 "$B/googlebook/sync-ps4-sdhci.py" "$A" > "$O/sdhci.preview"
python3 "$B/googlebook/sync-ps4-decompressor.py" "$A" > "$O/decompressor.preview"
python3 "$B/googlebook/sync-ps4-ccp.py" "$A" "$R" > "$O/ccp.preview"
python3 "$B/googlebook/sync-ps4-platform.py" "$A" "$R" "$C" "$O/firmware" > "$O/platform.preview"
python3 "$B/googlebook/sync-ps4-codecs.py" "$A" "$R" > "$O/codecs.preview"
python3 "$B/googlebook/sync-ps4-mediatek.py" "$A" "$R"
python3 "$B/googlebook/sync-ps4-irq.py" "$A" --apply > "$O/irq.applied"
python3 "$B/googlebook/sync-ps4-sdhci.py" "$A" --apply > "$O/sdhci.applied"
python3 "$B/googlebook/sync-ps4-decompressor.py" "$A" --apply > "$O/decompressor.applied"
python3 "$B/googlebook/sync-ps4-ccp.py" "$A" "$R" --apply > "$O/ccp.applied"
python3 "$B/googlebook/sync-ps4-platform.py" "$A" "$R" "$C" "$O/firmware" --apply > "$O/platform.applied"
python3 "$B/googlebook/sync-ps4-codecs.py" "$A" "$R" --apply > "$O/codecs.applied"
python3 "$B/googlebook/sync-ps4-mediatek.py" "$A" "$R" --apply
python3 "$B/googlebook/sync-ps4-irq.py" "$A" --check
python3 "$B/googlebook/sync-ps4-sdhci.py" "$A" --check
python3 "$B/googlebook/sync-ps4-decompressor.py" "$A" --check
python3 "$B/googlebook/sync-ps4-ccp.py" "$A" "$R" --check
(cd "$O/firmware" && sha256sum -c SHA256SUMS)
cat "$O/firmware/platform.cfg" > "$O/complete.cfg"
cat "$B/googlebook/ps4-ack-peripherals.cfg" >> "$O/complete.cfg"
echo "# CONFIG_PS4_CCP is not set" >> "$O/complete.cfg"
cat >> "$O/complete.cfg" <<'CFG'
CONFIG_WLAN=y
CONFIG_WLAN_VENDOR_MEDIATEK=y
CONFIG_CFG80211=y
CONFIG_CFG80211_WEXT=y
CONFIG_WEXT_CORE=y
CONFIG_WEXT_PROC=y
CONFIG_MT76X8=y
CONFIG_MT6632=y
CONFIG_BT_MTKSDIO=y
CONFIG_KERNEL_ZSTD=y
CONFIG_LTO_CLANG_THIN=y
CFG
cd "$A"
mkdir "$O/review"
bash scripts/kconfig/merge_config.sh -m -O "$O/review" .config "$B/googlebook/ps4-ack-hardware.cfg" "$O/complete.cfg"
make LLVM=1 ARCH=x86_64 KCONFIG_CONFIG="$O/review/.config" olddefconfig
python3 "$B/googlebook/check-ack-hardware.py" "$O/review/.config" --platform-fragment "$O/complete.cfg"
cp "$O/review/.config" .config
cp .config "$O/config.resolved"
git diff HEAD > "$O/source.after.diff"
git status --short > "$O/source.after.status"
make LLVM=1 ARCH=x86_64 clean
make LLVM=1 ARCH=x86_64 KCFLAGS="-march=btver2 -mtune=btver2 -Os" \
  KAFLAGS="-march=btver2 -mtune=btver2" \
  HOSTCFLAGS="-Wno-error=unused-but-set-global" -j"$(nproc)" bzImage
scripts/extract-ikconfig arch/x86/boot/bzImage > "$O/config.embedded"
python3 "$B/googlebook/check-ack-hardware.py" "$O/config.embedded" --platform-fragment "$O/complete.cfg"
cmp .config "$O/config.resolved"
for f in arch/x86/boot/bzImage vmlinux System.map; do
  [[ -s "$f" ]] || { echo "Missing artifact: $f" >&2; exit 1; }
  cp "$f" "$O/"
done
(cd "$O" && sha256sum bzImage vmlinux System.map config.embedded > SHA256SUMS)
echo "Candidate built and verified: $O/bzImage"
echo "Physical hardware, CCP storage acceleration and Android vendor ABI are not validated."
