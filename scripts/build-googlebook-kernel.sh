#!/usr/bin/env bash
# Configure/build a PS4-ported Android Common Kernel from the recovered config.
# Fails on unported ACK rather than silently producing a generic PC kernel.
set -euo pipefail
B=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
# Host build tools, unrelated to the ChromeOS Flex operating system.
missing=()
for tool in make gcc flex bison bc perl python3 git; do
  command -v "$tool" >/dev/null 2>&1 || missing+=("$tool")
done
if (( ${#missing[@]} )); then
  printf 'Missing host kernel build tools: %s\n' "${missing[*]}" >&2
  echo 'CachyOS/Arch: sudo pacman -S --needed base-devel flex bison bc perl python git openssl libelf' >&2
  exit 1
fi
: "${ACK_PS4_SOURCE:?Set ACK_PS4_SOURCE to your reviewed PS4 port of the pinned ACK}"
WORK=${GOOGLEBOOK_WORK:-$B/work/googlebook}
SRC=$(realpath "$ACK_PS4_SOURCE")
WORK=$(realpath "$WORK")
OUT=${GOOGLEBOOK_KERNEL_OUT:-$WORK/ps4-kernel}
CONFIG="$WORK/recovery-inspection/kernel.config"
KERNEL="$WORK/recovery-inspection/boot_a/kernel"
CLANG="$WORK/ack/clang-r584948c/bin"
[ -s "$CONFIG" ] && [ -s "$KERNEL" ] || { echo "Run googlebook/prepare.py inspect first" >&2; exit 1; }
[ -x "$CLANG/clang" ] || { echo "Run googlebook/prepare.py ack first" >&2; exit 1; }
[ ! -e "$OUT" ] || { echo "Choose a new GOOGLEBOOK_KERNEL_OUT; existing build preserved" >&2; exit 1; }
python3 - "$B/googlebook/sources.json" "$SRC" <<'PY'
import json, pathlib, subprocess, sys
lock=json.load(open(sys.argv[1]))
src=pathlib.Path(sys.argv[2])
missing=[p for p in lock["ps4_source_paths"] if not (src/p).is_file()]
if missing:
    sys.exit("PS4 driver port incomplete:\n"+"\n".join(missing))
# A reviewed Git port must descend from the exact ACK recovery revision.
subprocess.run(["git","-C",str(src),"merge-base","--is-ancestor",lock["ack"]["revision"],"HEAD"],check=True)
PY
# Do not reuse a configuration from a different recovery.
python3 - "$WORK/gbrunch/tools" "$KERNEL" "$CONFIG" <<'PY'
import pathlib,sys
sys.path.insert(0,sys.argv[1])
from build_amd_kernel_modules import verify_embedded_config
verify_embedded_config(pathlib.Path(sys.argv[2]).read_bytes(),pathlib.Path(sys.argv[3]).read_text())
PY
mkdir -p "$OUT"
OUT=$(realpath "$OUT")
cp "$CONFIG" "$OUT/.config"
while read -r op name value; do
  case "$op" in
    enable) "$SRC/scripts/config" --file "$OUT/.config" --enable "$name" ;;
    set-str) "$SRC/scripts/config" --file "$OUT/.config" --set-str "$name" "$value" ;;
    ''|'#'*) ;;
    *) echo "Unexpected config operation $op" >&2; exit 1 ;;
  esac
done < "$B/googlebook/ps4-ack.cfg"
"$SRC/scripts/config" --file "$OUT/.config" --set-str CONFIG_LOCALVERSION "-googlebook-ps4"
"$SRC/scripts/config" --file "$OUT/.config" --disable CONFIG_LOCALVERSION_AUTO
export LD_LIBRARY_PATH="$WORK/ack/clang-r584948c/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export KCFLAGS="-march=btver2 -mtune=btver2"
MAKE=(make -C "$SRC" O="$OUT" ARCH=x86_64 LLVM="$CLANG/" HOSTCFLAGS="-Wno-error=unused-but-set-global" -j"${JOBS:-$(nproc)}")
"${MAKE[@]}" olddefconfig
python3 "$B/scripts/check-kernel-config.py" "$OUT/.config" "$B/googlebook/ps4-ack.cfg"
if [ "${1:-}" = --compile ]; then
    "${MAKE[@]}" bzImage modules
    sha256sum "$OUT/arch/x86/boot/bzImage" > "$OUT/bzImage.sha256"
else
    echo "Configuration only. Pass --compile with a fresh output directory to build."
fi
echo "Candidate only: Android KMI/module and physical hardware tests still required."
