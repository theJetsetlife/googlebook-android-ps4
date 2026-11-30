#!/bin/bash
# Build out/ps4-layer.sqfs: the read-only PS4 system layer that the initramfs stacks
# over ROOT-A's /usr/lib64, /etc/init, /etc/lsb-release and /etc/ui_use_flags.txt. Contents: the PS4-patched Mesa set from mesa/out
# (radeonsi_dri.so + the matching libEGL_mesa.so.0 and libglapi.so.0).
# Goes to /data/linux/boot/ps4-layer.sqfs on the PS4.
set -euo pipefail
B=${BUILD_ROOT:-$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)}
OUT=${LAYER_OUT:-$B/out/ps4-layer.sqfs}
version=${MESA_VERSION:-26.3.1}
case "$version" in
  26.3.1) : "${ROOTA:?Set ROOTA to the extracted openFyde AMD Graphics ROOT-A}" ;;
  *) ROOTA=${ROOTA:-$B/work/reven/root} ;;
esac
case "$version" in
  26.3.1)
    M="$B/mesa/out-$version"
    python3 "$B/mesa/experimental/check-abi.py" "$M" "$ROOTA"
    DRI="$M/usr/lib64/dri/radeonsi_dri.so"
    mapfile -d '' libs < <(find "$M/usr" -type f -print0)
    ;;
  24.0.9)
    M="$B/mesa/out"
    libs=("$M/radeonsi_dri.so" "$M/libEGL_mesa.so.0" "$M/libglapi.so.0")
    DRI="$M/radeonsi_dri.so"
    for f in "${libs[@]}"; do
      [ -f "$f" ] || { echo "Missing $f (build Mesa first)" >&2; exit 1; }
    done
    ;;
  *) echo "Unsupported MESA_VERSION" >&2; exit 1 ;;
esac
# Keep existing conservative Jaguar ISA checks on every packaged library.
n_avx=$(objdump -d --no-show-raw-insn "${libs[@]}" | grep -c -E '%ymm|%zmm|\b(shlx|sarx|shrx|rorx|mulx|pdep|pext|bzhi|vfmadd[0-9a-z]*)\b' || true)
[ "$n_avx" -eq 0 ] || { echo "Mesa contains disallowed instructions" >&2; exit 1; }
maxg=$(objdump -T "${libs[@]}" | grep -o 'GLIBC_[0-9.]*' | sort -Vu | tail -1)
if [ "$version" = 24.0.9 ]; then
  [ "$(printf '%s\nGLIBC_2.41\n' "$maxg" | sort -V | tail -1)" = GLIBC_2.41 ] || { echo "Legacy Mesa requires $maxg" >&2; exit 1; }
fi
[ "$(strings "$DRI" | grep -c -x -E 'LIVERPOOL|GLADIUS')" -ge 2 ] || { echo "radeonsi lacks LIVERPOOL/GLADIUS" >&2; exit 1; }
S=$(mktemp -d); chmod 755 "$S"; trap 'rm -rf "$S"' EXIT
if [ "$version" = 26.3.1 ]; then
  cp -a "$M/usr" "$S/"
else
  install -D -m 755 "$M/radeonsi_dri.so" "$S/usr/lib64/dri/radeonsi_dri.so"
  install -D -m 755 "$M/libEGL_mesa.so.0" "$S/usr/lib64/libEGL_mesa.so.0"
  install -D -m 755 "$M/libglapi.so.0" "$S/usr/lib64/libglapi.so.0"
fi
# Upstart overrides: "manual" = never started automatically. Firmware updaters and the
# disk installer have no business on a PS4.
mkdir -p "$S/etc/init"
for job in boot-update-firmware fwupdtool-update os_install_service; do
  printf '# PS4 layer: job disabled on PS4 (see scripts/make-layer.sh).\nmanual\n' > "$S/etc/init/$job.override"
done
# Updater: updates come from a new recovery image (ROOT-A stays immutable), so ChromeOS's
# A/B updater must never write ROOT-B/KERN-B inside chromeos.img. It still has to RUN:
# OOBE's update step waits for it (~3 min, then "Exiting update after retry check timout").
# So it runs against a dead update server: every check fails at once, nothing downloads.
# etc/lsb-release = ROOT-A's file with only CHROMEOS_AUSERVER changed; the initramfs binds
# it only if the rest matches the installed image byte for byte. If it does not match, the
# initramfs adds etc/init-noupdate (update-engine "manual") instead - never the real server.
# Two ROOT-A files are replaced by patched copies (bind-mounted by the initramfs):
#  etc/lsb-release       only CHROMEOS_AUSERVER -> dead server
#  etc/ui_use_flags.txt  without "os_install_service": session_manager then starts Chrome
#                        without --allow-os-install, so OOBE offers no "Install ChromeOS Flex"
#                        (it would erase a whole disk = the PS4 drive). Verified on the Fat.
# etc/ps4-orig.md5 holds the originals' checksums; the initramfs binds the copies only if
# ROOT-A matches. Otherwise it adds etc/init-noupdate (update-engine "manual") instead.
for f in etc/lsb-release etc/ui_use_flags.txt; do
  [ -f "$ROOTA/$f" ] || { echo "missing $ROOTA/$f (ROOT-A of the image in out/)" >&2; exit 1; }
done
DEAD=https://127.0.0.1:1/service/update2
sed "s#^CHROMEOS_AUSERVER=.*#CHROMEOS_AUSERVER=$DEAD#" "$ROOTA/etc/lsb-release" > "$S/etc/lsb-release"
[ "$(grep -c "^CHROMEOS_AUSERVER=$DEAD\$" "$S/etc/lsb-release")" -eq 1 ] || { echo "lsb-release has no single CHROMEOS_AUSERVER" >&2; exit 1; }
[ "$(diff "$ROOTA/etc/lsb-release" "$S/etc/lsb-release" | grep -c '^[<>]')" -eq 2 ] || { echo "lsb-release: more than AUSERVER changed" >&2; exit 1; }
grep -vx os_install_service "$ROOTA/etc/ui_use_flags.txt" > "$S/etc/ui_use_flags.txt" || true
[ "$(diff "$ROOTA/etc/ui_use_flags.txt" "$S/etc/ui_use_flags.txt" | grep -c '^[<>]')" -eq 1 ] || { echo "ui_use_flags.txt: expected exactly one line (os_install_service) removed" >&2; exit 1; }
chmod 644 "$S/etc/lsb-release" "$S/etc/ui_use_flags.txt"
(cd "$ROOTA" && md5sum etc/lsb-release etc/ui_use_flags.txt) > "$S/etc/ps4-orig.md5"
mkdir -p "$S/etc/init-noupdate"
printf '# PS4 layer: lsb-release does not match ROOT-A, updater kept off.\nmanual\n' > "$S/etc/init-noupdate/update-engine.override"
echo "mesa $version + PS4 Liverpool/Gladius; updater -> dead server, no OS install ($(sed -n 's/^CHROMEOS_RELEASE_BUILDER_PATH=//p' "$ROOTA/etc/lsb-release"), $(date -u +%F))" > "$S/LAYER_VERSION"
mkdir -p "$(dirname "$OUT")"
# SELinux labels (ChromeOS enforces): the same labels the ROOT-A files carry, read from
# ROOT-A with debugfs - /usr/lib64/** cros_system_file, /etc/init/** cros_conf_file.
P=$(mktemp); TMP=$(mktemp -d "$(dirname "$OUT")/.layer.XXXXXXXX"); trap 'rm -rf "$S" "$P" "$TMP"' EXIT
(cd "$S" && find . -mindepth 1 | sed 's|^\./||') | while read -r f; do
  case "$f" in etc|etc/*) ctx=u:object_r:cros_conf_file:s0 ;; *) ctx=u:object_r:cros_system_file:s0 ;; esac
  printf '%s x security.selinux=%s\n' "$f" "$ctx"
done > "$P"
printf '/ x security.selinux=u:object_r:cros_system_file:s0\n' >> "$P"
mksquashfs "$S" "$TMP/ps4-layer.sqfs" -comp xz -all-root -noappend -quiet -xattrs -pf "$P"
mv -f "$TMP/ps4-layer.sqfs" "$OUT"
echo "layer: $OUT ($(stat -c %s "$OUT") bytes), $maxg max"
