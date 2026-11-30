#!/usr/bin/env bash
# Acquire the official openFyde AMD image without touching existing release artifacts.
set -euo pipefail
B=${BUILD_ROOT:-$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)}
DEST=${OPENFYDE_IMAGE_DIR:-$B/dl/openfyde/r144}
NAME=amd64-openfyde_apu-r144.bin.xz
SHA=de7376e9d1ddadcdd7ad863d2561c37f6d5c24c22f262900252ee19d621f5bb4
URL=https://github.com/openFyde/overlay-amd64-openfyde_apu/releases/download/r144/$NAME
mkdir -p "$DEST"
work=$(mktemp -d "$DEST/.fetch.XXXXXXXX")
trap 'rm -rf -- "$work"' EXIT
verify() { printf '%s  %s\n' "$SHA" "$1" | sha256sum -c --status; }
if [ ! -f "$DEST/$NAME" ]; then
    curl --fail --location --retry 3 --proto '=https' "$URL" -o "$work/$NAME"
    verify "$work/$NAME" || { echo "Official image SHA-256 mismatch" >&2; exit 1; }
    mv -- "$work/$NAME" "$DEST/$NAME"
fi
verify "$DEST/$NAME" || { echo "Cached image SHA-256 mismatch" >&2; exit 1; }
xz -t "$DEST/$NAME"
raw="$DEST/${NAME%.xz}"
# Recreate from the verified archive; do not trust an old, possibly modified raw image.
xz -dc "$DEST/$NAME" > "$work/image.bin"
chmod a-w "$work/image.bin"
mv -f -- "$work/image.bin" "$raw"
printf '%s  %s\n' "$SHA" "$NAME" > "$DEST/SHA256SUMS"
echo "Verified upstream openFyde archive: $DEST/$NAME" >&2
echo "Raw image: $raw" >&2
if command -v sgdisk >/dev/null; then
    sgdisk -p "$raw" >&2
    sgdisk -v "$raw" >&2
fi
printf '%s\n' "$raw"
