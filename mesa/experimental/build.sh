#!/usr/bin/env bash
# Mesa 26.3.1 candidate: strict patch application; preserve the 24.0.9 output.
set -euo pipefail
HERE=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
M=$(dirname "$HERE")
VERSION=26.3.1
SHA=4e4e438eac7b840a9383988cbb7c08dad8041da544b9319fc26d319fa7348961
ARCHIVE=${MESA_ARCHIVE:-$M/mesa-$VERSION.tar.xz}
PATCHES=${MESA_PATCH_DIR:-$HERE}
IMG=${MESA_BUILD_IMAGE:-ps4-mesa-experimental:26.3.1}
mkdir -p "$M"
work=$(mktemp -d "$M/.mesa26.XXXXXXXX")
trap 'rm -rf -- "$work"' EXIT
if [ ! -f "$ARCHIVE" ]; then
  curl -fL "https://archive.mesa3d.org/mesa-$VERSION.tar.xz" -o "$work/mesa.tar.xz"
  ARCHIVE="$work/mesa.tar.xz"
fi
[ "$(sha256sum "$ARCHIVE" | awk '{print $1}')" = "$SHA" ] || { echo "Mesa source checksum mismatch" >&2; exit 1; }
tar -xJf "$ARCHIVE" -C "$work"
src="$work/mesa-$VERSION"
[ "$(cat "$src/VERSION")" = "$VERSION" ]
# The imported patches are from DionKill's 26.0.8-based tree. A failed hunk
# requires an actual port; never accept fuzz or quietly build vanilla Mesa.
# CLC is disabled here: the unrelated LLVM CLC compatibility hunk is omitted.
git -C "$src" apply --check --exclude=src/compiler/clc/clc_helpers.cpp "$PATCHES/ps4-mesa.patch"
git -C "$src" apply --exclude=src/compiler/clc/clc_helpers.cpp "$PATCHES/ps4-mesa.patch"
git -C "$src" apply --check "$PATCHES/ps4-vertex-fetch.patch"
git -C "$src" apply "$PATCHES/ps4-vertex-fetch.patch"
if [ -z "${MESA_BUILD_IMAGE:-}" ]; then
  docker build -t "$IMG" "$HERE"
fi
docker run --rm -u "$(id -u):$(id -g)" -v "$work:/work" -w "/work/mesa-$VERSION" "$IMG" bash -euc '
  meson setup /work/build --prefix=/usr --libdir=lib64 --buildtype=release --auto-features=disabled \
    -Db_ndebug=true -Dgallium-drivers=radeonsi -Dvulkan-drivers= -Dplatforms= \
    -Degl-native-platform=surfaceless -Dgbm=disabled -Dglx=disabled -Degl=enabled \
    -Dgles1=disabled -Dgles2=enabled -Dopengl=true -Dglvnd=enabled \
    -Dllvm=enabled -Dshared-llvm=disabled -Damd-use-llvm=true \
    -Dgallium-va=disabled -Dgallium-rusticl=false -Dvideo-codecs= -Dbuild-tests=false \
    -Dzstd=enabled -Dexpat=enabled \
    -Dc_args="-march=x86-64 -mtune=generic" -Dcpp_args="-march=x86-64 -mtune=generic" \
    -Dcpp_link_args="-static-libstdc++ -static-libgcc" -Dc_link_args="-static-libgcc"
  ninja -C /work/build
  DESTDIR=/work/staging ninja -C /work/build install
'
S="$work/staging/usr/lib64"
D="$work/bundle/usr/lib64"
mkdir -p "$D/dri"
# Copy the matched driver + EGL and private Gallium dependencies, not libgbm.
install -m 755 "$S/dri/radeonsi_dri.so" "$D/dri/radeonsi_dri.so"
install -m 755 "$S/libEGL_mesa.so.0" "$D/libEGL_mesa.so.0"
shopt -s nullglob
for f in "$S"/libgallium*.so* "$S"/libglapi.so*; do
  [ -f "$f" ] && install -m 755 "$f" "$D/$(basename "$f")"
done
shopt -u nullglob
printf '%s\n' "$VERSION" > "$work/bundle/MESA_VERSION"
(cd "$work/bundle" && find usr -type f -print0 | LC_ALL=C sort -z | xargs -0 sha256sum > SHA256SUMS)
# Do not overwrite any previous candidate until its complete replacement exists.
OUT="$M/out-$VERSION"
if [ -e "$OUT" ]; then
  backup=$(mktemp -d "$M/.mesa26-backup.XXXXXXXX")
  mv "$OUT" "$backup/previous"
fi
mv "$work/bundle" "$OUT"
echo "Candidate built: $OUT (must pass target ABI checks before packaging)"
