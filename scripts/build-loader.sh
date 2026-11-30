#!/usr/bin/env bash
# Build the upstream AIO loader from source, never from a converted reference ELF.
# The original source tree and the previously installed loader are not changed.
set -euo pipefail
B=${BUILD_ROOT:-$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)}
SOURCE=${LOADER_SOURCE_DIR:-$B/ps4-linux-loader-master}
VRAM=${1:-$(cat "$B/out/vram.txt")}
case "$VRAM" in 32|64|128|256|512|1024|2048|2560|3072|4096) ;; *) echo "Unsupported VRAM: $VRAM" >&2; exit 1;; esac
for tool in make gcc ld ar objcopy yasm python3 sha256sum; do
  command -v "$tool" >/dev/null || { echo "Missing loader build dependency: $tool" >&2; exit 1; }
done
OUT="$B/out/loader/v25.3"
mkdir -p "$OUT"
work=$(mktemp -d "$OUT/.build.XXXXXXXX")
trap 'rm -rf -- "$work"' EXIT
if [ -n "${LOADER_SOURCE_ZIP:-}" ]; then
  python3 - "$LOADER_SOURCE_ZIP" "$work" <<'PY'
import hashlib, pathlib, sys, zipfile
archive, dest = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
expected = "77b2cddd888d312ec757bdd9b131307d81c386630f232f5b6fbd14c9726bde7e"
if hashlib.sha256(archive.read_bytes()).hexdigest() != expected:
    raise SystemExit("Source archive SHA-256 does not match the supplied v25.3 archive")
with zipfile.ZipFile(archive) as z:
    if z.testzip():
        raise SystemExit("Damaged source archive")
    z.extractall(dest)
PY
  src="$work/ps4-linux-loader-master"
else
  [ -f "$SOURCE/linux/Makefile" ] || { echo "Loader source missing: $SOURCE" >&2; exit 1; }
  src="$work/source"
  mkdir "$src"
  cp -a "$SOURCE/." "$src/"
fi
[ -f "$src/linux/Makefile" ] && [ -f "$src/lib/Makefile" ] || { echo "Incomplete loader source" >&2; exit 1; }
# Build contract from the supplied v25.3 archive. Reject a different Makefile,
# rather than silently substituting a different upstream build recipe.
recipe=$(sha256sum "$src/linux/Makefile" | awk '{print $1}')
[ "$recipe" = e934695988739735d48332335e7e30899ab7fae70372d0779a539dfc73e39499 ] || {
  echo "Loader Makefile differs from the supplied v25.3 source; review local changes first." >&2; exit 1;
}
make -C "$src/linux" clean >&2
make -C "$src/linux" "payloads/linux-${VRAM}mb.bin" >&2
artifact="$src/linux/payloads/linux-${VRAM}mb.bin"
[ -s "$artifact" ] || { echo "Loader build did not produce a BIN" >&2; exit 1; }
python3 - "$artifact" <<'PY'
import pathlib, sys
p = pathlib.Path(sys.argv[1])
if not 0 < p.stat().st_size <= 512 * 1024:
    raise SystemExit("Loader exceeds existing installer payload buffer")
with p.open("rb") as f:
    if f.read(4) == b"\x7fELF":
        raise SystemExit("Expected raw BIN output, not ELF")
PY
# The artifact name and VRAM are determined by the upstream build target,
# not by fixed byte positions in a previous version's binary.
name="linux-${VRAM}mb.bin"
cp "$artifact" "$work/$name"
sha256sum "$work/$name" | awk '{print $1}' > "$work/$name.sha256"
mv -f "$work/$name" "$OUT/$name"
mv -f "$work/$name.sha256" "$OUT/$name.sha256"
printf '%s\n' "$OUT/$name"
