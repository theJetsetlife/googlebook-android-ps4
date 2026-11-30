#!/usr/bin/env bash
# Import r150 AMD fyDroid + Notialis r4; r144 is an explicit fallback.
set -euo pipefail
B=${BUILD_ROOT:-$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)}
case "${OPENFYDE_RELEASE:-r150-r4}" in
  r150-r4)
    release=r150-r4
    NAME=amd64-openfyde_apu-r150-fydroid-notialis-r4.img.xz
    EXPECTED=23d97db0bdfff285ade4d31c78a34a0e
    CHECK=md5sum
    URL=${OPENFYDE_IMAGE_URL:-}
    ;;
  r144)
    release=r144
    NAME=amd64-openfyde_apu-r144.bin.xz
    EXPECTED=de7376e9d1ddadcdd7ad863d2561c37f6d5c24c22f262900252ee19d621f5bb4
    CHECK=sha256sum
    URL=https://github.com/openFyde/overlay-amd64-openfyde_apu/releases/download/r144/$NAME
    ;;
  *) echo "Unknown OPENFYDE_RELEASE" >&2; exit 2;;
esac
DEST=${OPENFYDE_IMAGE_DIR:-$B/dl/openfyde/$release}
mkdir -p "$DEST"
work=$(mktemp -d "$DEST/.fetch.XXXXXXXX")
trap 'rm -rf -- "$work"' EXIT
verify() { printf '%s  %s\n' "$EXPECTED" "$1" | "$CHECK" -c --status; }
if [ -n "${1:-}" ]; then
    cp -- "$1" "$work/$NAME"
elif [ ! -f "$DEST/$NAME" ]; then
    [ -n "$URL" ] || { echo "No independently verified r150 direct URL available. Supply the published AMD archive as argument or set OPENFYDE_IMAGE_URL to its verified HTTPS URL." >&2; exit 2; }
    curl --fail --location --retry 3 --proto '=https' --proto-redir '=https' "$URL" -o "$work/$NAME"
fi
if [ -f "$work/$NAME" ]; then
    verify "$work/$NAME" || { echo "Published image checksum mismatch" >&2; exit 1; }
    xz -t "$work/$NAME"
    mv -- "$work/$NAME" "$DEST/$NAME"
fi
verify "$DEST/$NAME" || { echo "Cached image checksum mismatch" >&2; exit 1; }
xz -t "$DEST/$NAME"
raw="$DEST/${NAME%.xz}"
xz -dc "$DEST/$NAME" > "$work/image.bin"
chmod a-w "$work/image.bin"
mv -f -- "$work/image.bin" "$raw"
(cd "$DEST" && sha256sum "$NAME" > SHA256SUMS.local)
echo "Matched published $CHECK checksum; local SHA-256 recorded (not an upstream signature)." >&2
if command -v sgdisk >/dev/null; then
    sgdisk -p "$raw" >&2
    sgdisk -v "$raw" >&2
fi
printf '%s\n' "$raw"
