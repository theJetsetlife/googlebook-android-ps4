#!/usr/bin/env bash
set -euo pipefail

script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
project_root=$(cd -- "$script_dir/.." && pwd -P)

: "${BOOT28_MESA_WORK:?Set BOOT28_MESA_WORK to a user-owned build/cache directory}"
: "${BOOT28_MESA_VENDOR:?Set BOOT28_MESA_VENDOR to the local Ruby 16452207 vendor tree}"
: "${BOOT28_MESA_OUT:?Set BOOT28_MESA_OUT to a new graphics-candidate directory}"

work_dir=$(realpath -m -- "$BOOT28_MESA_WORK")
vendor_dir=$(realpath -e -- "$BOOT28_MESA_VENDOR")
out_dir=$(realpath -m -- "$BOOT28_MESA_OUT")
jobs=${BOOT28_MESA_JOBS:-2}

(
    cd -- "$project_root/mesa/26.3.1"
    sha256sum --check SHA256SUMS
)

builder_args=(
    --work "$work_dir"
    --vendor "$vendor_dir"
    --out "$out_dir"
    --jobs "$jobs"
    --backend native
)
if [[ -n ${BOOT28_MESA_NDK:-} ]]; then
    builder_args+=(--ndk "$(realpath -e -- "$BOOT28_MESA_NDK")")
fi

exec python3 "$project_root/googlebook/boot25/build-graphics.py" "${builder_args[@]}"
