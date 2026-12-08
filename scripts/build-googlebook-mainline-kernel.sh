#!/usr/bin/env bash
set -euo pipefail

ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
: "${PS4_MAINLINE_SOURCE:?Set PS4_MAINLINE_SOURCE to the patched Android common checkout}"
: "${PS4_FIRMWARE_DIR:?Set PS4_FIRMWARE_DIR to the existing authorized firmware directory}"
SRC=$(realpath "$PS4_MAINLINE_SOURCE")
FW=$(realpath "$PS4_FIRMWARE_DIR")
OUT=$(realpath -m "${PS4_KERNEL_OUT:-$ROOT/out/android-mainline-7.3.0}")

[[ -f "$SRC/Makefile" && -d "$SRC/drivers/ps4" ]] || {
  echo 'Missing patched PS4 kernel source' >&2; exit 1;
}
[[ $(make -s -C "$SRC" kernelversion) == 7.3.0 ]] || {
  echo 'Expected Android common mainline Linux 7.3.0' >&2; exit 1;
}
git -C "$SRC" merge-base --is-ancestor \
  f560422e05b78b2bd66b55ff70e3a4de104e0c65 HEAD || {
  echo 'Incorrect Android common mainline base' >&2; exit 1;
}

cp "$ROOT/googlebook/android-mainline-build28.config" "$SRC/.config"
"$SRC/scripts/config" --file "$SRC/.config" --set-str EXTRA_FIRMWARE_DIR "$FW"
python3 - "$SRC/.config" "$FW" <<'PY'
from pathlib import Path
import re, sys
config = Path(sys.argv[1]).read_text()
firmware = Path(sys.argv[2])
names = re.search(r'^CONFIG_EXTRA_FIRMWARE="(.*)"$', config, re.M).group(1).split()
missing = [name for name in names if not (firmware / name).is_file()]
if missing:
    raise SystemExit('Missing firmware: ' + ', '.join(missing))
PY

make -C "$SRC" LLVM=1 HOSTCC=gcc HOSTLD=gcc olddefconfig
make -C "$SRC" LLVM=1 HOSTCC=gcc HOSTLD=gcc -j"${JOBS:-8}" bzImage modules
mkdir -p "$OUT"
cp "$SRC/arch/x86/boot/bzImage" "$OUT/bzImage"
cp "$SRC/.config" "$OUT/.config"
find "$SRC" -type f -name '*.ko' -print > "$OUT/modules.list"
(cd "$OUT" && sha256sum bzImage .config > SHA256SUMS)
echo "PS4 mainline kernel: $OUT/bzImage"
