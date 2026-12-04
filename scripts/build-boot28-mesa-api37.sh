#!/usr/bin/env bash
set -euo pipefail

script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
project_root=$(cd -- "$script_dir/.." && pwd -P)

: "${BOOT28_MESA_API37_WORK:?Set BOOT28_MESA_API37_WORK to a fresh project-HDD build directory}"
: "${BOOT28_MESA_API37_VENDOR:?Set BOOT28_MESA_API37_VENDOR to the local Ruby 16452207 vendor tree}"
: "${BOOT28_MESA_API37_OUT:?Set BOOT28_MESA_API37_OUT to a new API 37 graphics-candidate directory}"
: "${BOOT28_MESA_API37_NDK:?Set BOOT28_MESA_API37_NDK to the verified NDK r30 installation}"

ndk_dir=$(realpath -e -- "$BOOT28_MESA_API37_NDK")
work_dir=$(realpath -m -- "$BOOT28_MESA_API37_WORK")
vendor_dir=$(realpath -e -- "$BOOT28_MESA_API37_VENDOR")
out_dir=$(realpath -m -- "$BOOT28_MESA_API37_OUT")
jobs=${BOOT28_MESA_API37_JOBS:-2}
expected_revision='30.0.16248370'
expected_archive_sha1='5107f898313790e449e87eee2183d9a20602dee9'
expected_archive_sha256='753611f410d002cfcd3f3dc2ef49aad532089d3180b436c060a90bf0fcb64df2'

grep -Fxq "Pkg.Revision = $expected_revision" "$ndk_dir/source.properties"
test -x "$ndk_dir/toolchains/llvm/prebuilt/linux-x86_64/bin/x86_64-linux-android37-clang"
test -x "$ndk_dir/toolchains/llvm/prebuilt/linux-x86_64/bin/x86_64-linux-android37-clang++"
test -d "$ndk_dir/toolchains/llvm/prebuilt/linux-x86_64/sysroot/usr/lib/x86_64-linux-android/37"
python3 - "$ndk_dir/meta/platforms.json" <<'PY'
import json
import sys
with open(sys.argv[1], encoding="utf-8") as stream:
    if int(json.load(stream).get("max", 0)) < 37:
        raise SystemExit("NDK metadata does not advertise API 37")
PY

ndk_archive=${BOOT28_MESA_API37_NDK_ARCHIVE:-$(dirname -- "$ndk_dir")/android-ndk-r30-linux.zip}
test -f "$ndk_archive"
test "$(stat -c '%s' -- "$ndk_archive")" = 738633529
printf '%s  %s\n' "$expected_archive_sha1" "$ndk_archive" | sha1sum --check --status
printf '%s  %s\n' "$expected_archive_sha256" "$ndk_archive" | sha256sum --check --status

(
    cd -- "$project_root/mesa/26.3.1"
    sha256sum --check SHA256SUMS
)

builder_args=(
    --work "$work_dir"
    --vendor "$vendor_dir"
    --out "$out_dir"
    --ndk "$ndk_dir"
    --jobs "$jobs"
    --backend native
    --api-level 37
)

exec python3 "$project_root/googlebook/boot25/build-graphics.py" "${builder_args[@]}"
