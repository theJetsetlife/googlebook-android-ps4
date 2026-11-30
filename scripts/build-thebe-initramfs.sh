#!/usr/bin/env bash
# Build Thebe from the supplied upstream source, then apply the ChromeOS overlay.
set -euo pipefail
B=${BUILD_ROOT:-$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)}
VARIANT=${VARIANT:-release}
case "$VARIANT" in release|debug) ;; *) echo "Invalid VARIANT" >&2; exit 1;; esac
OUT=${1:-$B/out/initramfs-$VARIANT.cpio.gz}
SOURCE=${THEBE_SOURCE_DIR:-$B/thebe-initramfs-latest}
mkdir -p "$(dirname "$OUT")"
work=$(mktemp -d "$(dirname "$OUT")/.thebe-build.XXXXXXXX")
trap 'rm -rf -- "$work"' EXIT
if [ -n "${THEBE_SOURCE_ARCHIVE:-}" ]; then
    expected=14ce98046aa669f7b285e45493ae2ac895ba9eda787995318900af559ebbe5ab
    [ "$(sha256sum "$THEBE_SOURCE_ARCHIVE" | awk '{print $1}')" = "$expected" ] || { echo "Unexpected Thebe archive SHA-256" >&2; exit 1; }
    tar -xzf "$THEBE_SOURCE_ARCHIVE" -C "$work"
    src="$work/thebe-initramfs-latest"
else
    [ -f "$SOURCE/build.sh" ] && [ -f "$SOURCE/rootfs/init" ] || { echo "Missing Thebe source: $SOURCE" >&2; exit 1; }
    src="$work/source"
    mkdir "$src"
    cp -a "$SOURCE/." "$src/"
fi
# Use upstream's own gzip build and symlink/permission restoration.
(cd "$src" && sh build.sh gz)
STAGE="$work/stage"
mkdir "$STAGE"
(cd "$STAGE" && gzip -dc "$src/dist/initramfs.cpio.gz" | cpio -idm --quiet --no-absolute-filenames)
for f in bin/functions/all.sh bin/functions/common.sh bin/functions/install.sh bin/functions/ps4.sh; do
    [ -f "$STAGE/$f" ] || { echo "Thebe interface missing: $f" >&2; exit 1; }
done
cp -a "$B/initramfs/overlay/." "$STAGE/"
cp -a "$B/initramfs/overlay-$VARIANT/." "$STAGE/"
install -m 755 "$B/initramfs/thebe/init" "$STAGE/init"
install -m 644 "$B/initramfs/thebe/compat.sh" "$STAGE/functions/00-thebe-compat.sh"
# Thebe removed pv; ChromeOS first-install progress depends on it.
install -m 755 "$B/initramfs/src/bin/pv" "$STAGE/bin/pv"
install -m 755 "$B/dl/alpine/x/usr/sbin/dmsetup.static" "$STAGE/bin/dmsetup"
mkdir -p "$STAGE/lib/firmware"
echo "$VARIANT" > "$STAGE/PS4_VARIANT"
echo Thebe > "$STAGE/PS4_INITRAMFS_BASE"
if [ "$VARIANT" = debug ]; then
    install -m 755 "$B/initramfs/src/bin/dropbear" "$STAGE/bin/dropbear"
    install -m 755 "$B/initramfs/src/bin/dropbearkey" "$STAGE/bin/dropbearkey"
    if [ -n "${DEBUG_KEY_DIR:-}" ]; then
        install -d -m 700 "$STAGE/etc/ps4-debug"
        install -m 600 "$DEBUG_KEY_DIR/authorized_keys" "$DEBUG_KEY_DIR/host_key" "$STAGE/etc/ps4-debug/"
    fi
    for f in authorized_keys host_key; do
        [ -s "$STAGE/etc/ps4-debug/$f" ] || { echo "Debug build requires DEBUG_KEY_DIR with $f" >&2; exit 1; }
    done
else
    for f in bin/dropbear bin/dropbearkey functions/46-debug-ssh.sh functions/48-chromeos-debug.sh etc/ps4-debug; do
        [ ! -e "$STAGE/$f" ] || { echo "Release contains debug file: $f" >&2; exit 1; }
    done
fi
if find "$STAGE/lib/firmware" -type f ! -name .keep | grep .; then
    echo "Initramfs must not carry firmware files" >&2; exit 1
fi
for f in "$STAGE"/init "$STAGE"/bin/functions/*.sh "$STAGE"/functions/*.sh "$STAGE"/hooks/*/*; do
    "$STAGE/bin/busybox" sh -n "$f"
done
chmod +x "$STAGE"/hooks/*/*
for f in bin/busybox bin/cryptsetup bin/pv bin/dmsetup bin/gpt-grow-state bin/loop-partscan sbin/mkfs.ext4; do
    [ -x "$STAGE/$f" ] || { echo "Missing executable: $f" >&2; exit 1; }
done
applets=$("$STAGE/bin/busybox" --list)
for a in xz ntpd ip udhcpc switch_root mountpoint losetup blkid blockdev md5sum; do
    grep -Fxq "$a" <<< "$applets" || { echo "Missing BusyBox applet: $a" >&2; exit 1; }
done
(cd "$STAGE" && find . -mindepth 1 -print0 | LC_ALL=C sort -z | cpio --null -o -H newc -R 0:0 --quiet | gzip -9) > "$work/initramfs.cpio.gz"
gzip -t "$work/initramfs.cpio.gz"
mv -f "$work/initramfs.cpio.gz" "$OUT"
echo "Thebe initramfs ($VARIANT): $OUT ($(stat -c %s "$OUT") bytes)"
