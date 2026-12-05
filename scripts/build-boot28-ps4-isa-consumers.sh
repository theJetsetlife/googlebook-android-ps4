#!/usr/bin/env bash
set -Eeuo pipefail

usage() {
  cat <<'EOF'
Usage: build-boot28-ps4-isa-consumers.sh AOSP_ROOT OUT_DIR [JOBS]

Build the five PS4 userdebug binaries that embed the affected Abseil hash and
their APEX bootstrap client against the same protobuf headers and libraries.
Record the installed files and their checksums under OUT_DIR.
The AOSP tree must already be bootstrapped from the pinned cleanroom manifest,
have the `core` patches applied, and have device/sony/ps4 staged with its local
userdebug adb_keys public key.
EOF
}

fail() {
  printf 'BOOT28 consumer build: %s\n' "$*" >&2
  exit 2
}

if [[ ${1:-} == -h || ${1:-} == --help ]]; then
  usage
  exit 0
fi
[[ $# -ge 2 && $# -le 3 ]] || { usage >&2; exit 2; }

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
AOSP_ROOT="$(cd "$1" 2>/dev/null && pwd -P)" || fail "AOSP_ROOT does not exist: $1"
mkdir -p "$2"
OUT_DIR="$(cd "$2" && pwd -P)"
JOBS="${3:-6}"
[[ $JOBS =~ ^[1-9][0-9]*$ ]] || fail "JOBS must be a positive integer"

[[ -f "$AOSP_ROOT/.repo/manifest.xml" ]] || fail "not an initialized Repo checkout: $AOSP_ROOT"
[[ -x "$AOSP_ROOT/build/soong/soong_ui.bash" ]] || fail "missing AOSP Soong entry point"
[[ -f "$AOSP_ROOT/device/sony/ps4/gb01_ps4.mk" ]] || fail "PS4 userdebug product is not staged"
[[ -f "$AOSP_ROOT/device/sony/ps4/adb_keys" ]] || fail "the local userdebug adb_keys public key is not staged"
[[ -L "$AOSP_ROOT/out" ]] || fail "AOSP_ROOT/out must be the cleanroom-managed symlink to OUT_DIR"
[[ "$(readlink -f "$AOSP_ROOT/out")" == "$OUT_DIR" ]] || fail "AOSP_ROOT/out does not point to OUT_DIR"

command -v repo >/dev/null || fail "Repo launcher is missing from PATH"
command -v python3 >/dev/null || fail "python3 is missing from PATH"

RUN_ID="$(date -u +%Y%m%dT%H%M%SZ)"
RECORD_DIR="$OUT_DIR/boot28-build-evidence/ps4-jaguar-isa-consumers/$RUN_ID"
mkdir -p "$RECORD_DIR"

cd "$PROJECT_ROOT"
sha256sum -c docs/BOOT28/source-inputs.sha256 > "$RECORD_DIR/source-input-check.txt" \
  || fail "a tracked pinned input hash does not match source-inputs.sha256"

cd "$AOSP_ROOT"
repo manifest -r -o "$RECORD_DIR/resolved-manifest.xml"
repo version > "$RECORD_DIR/repo-version.txt" 2>&1
repo status > "$RECORD_DIR/repo-status.txt"
python3 "$PROJECT_ROOT/scripts/report-boot28-source-parity.py" \
  --aosp-root "$AOSP_ROOT" \
  --resolved-manifest "$RECORD_DIR/resolved-manifest.xml" \
  --output "$RECORD_DIR/source-parity.json" \
  > "$RECORD_DIR/source-parity-summary.txt" \
  || fail "resolved AOSP source or one or more core patches do not match the cleanroom lock"

TARGETS=(libprotobuf-cpp-full libprotobuf-cpp-lite pbtombstone service.incremental libGLESv2_angle apexd)

{
  printf 'recorded_utc_start=%s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  printf 'project_commit=%s\n' "$(git -C "$PROJECT_ROOT" rev-parse HEAD)"
  printf 'project_branch=%s\n' "$(git -C "$PROJECT_ROOT" branch --show-current)"
  printf 'pinned_manifest_sha256=%s\n' "$(sha256sum "$PROJECT_ROOT/docs/BOOT28/aosp/manifests/android17-full-pinned.xml" | cut -d' ' -f1)"
  printf 'resolved_manifest_sha256=%s\n' "$(sha256sum "$RECORD_DIR/resolved-manifest.xml" | cut -d' ' -f1)"
  printf 'aosp_root=%s\n' "$AOSP_ROOT"
  printf 'out_dir=%s\n' "$OUT_DIR"
  printf 'jobs=%s\n' "$JOBS"
  printf 'targets=%s\n' "${TARGETS[*]}"
  printf '\n--- host ---\n'
  uname -a
  if [[ -r /etc/os-release ]]; then cat /etc/os-release; fi
  printf '\n--- Java ---\n'
  java -version 2>&1 || true
} > "$RECORD_DIR/build-environment.txt"

source build/envsetup.sh
lunch gb01_ps4-cp2a-userdebug
{
  printf 'TARGET_PRODUCT=%s\n' "$(get_build_var TARGET_PRODUCT)"
  printf 'TARGET_BUILD_VARIANT=%s\n' "$(get_build_var TARGET_BUILD_VARIANT)"
  printf 'TARGET_ARCH=%s\n' "$(get_build_var TARGET_ARCH)"
  printf 'TARGET_ARCH_VARIANT=%s\n' "$(get_build_var TARGET_ARCH_VARIANT)"
  printf 'TARGET_CPU_VARIANT=%s\n' "$(get_build_var TARGET_CPU_VARIANT)"
  printf 'OUT_DIR=%s\n' "$(get_build_var OUT_DIR)"
} > "$RECORD_DIR/product-build-configuration.txt"

START_EPOCH="$(date +%s)"
set +e
m -j"$JOBS" "${TARGETS[@]}" 2>&1 | tee "$RECORD_DIR/build.log"
BUILD_STATUS=${PIPESTATUS[0]}
set -e
END_EPOCH="$(date +%s)"
(( BUILD_STATUS == 0 )) || fail "AOSP build exited with status $BUILD_STATUS; see $RECORD_DIR/build.log"

ARTIFACTS=(
  "target/product/ps4/system/lib64/libprotobuf-cpp-full-6.33.5-absl20260526.so"
  "target/product/ps4/system/lib64/libprotobuf-cpp-lite-6.33.5-absl20260526.so"
  "target/product/ps4/system/bin/pbtombstone"
  "target/product/ps4/system/lib64/service.incremental.so"
  "target/product/ps4/system/lib64/libGLESv2_angle.so"
  "target/product/ps4/system/bin/apexd"
)
for relative in "${ARTIFACTS[@]}"; do
  [[ -f "$OUT_DIR/$relative" && ! -L "$OUT_DIR/$relative" ]] \
    || fail "expected installed PS4 output is missing or redirected: $OUT_DIR/$relative"
done

(
  cd "$OUT_DIR"
  sha256sum "${ARTIFACTS[@]}" > "$RECORD_DIR/artifact-sha256.txt"
  stat --printf='%n\t%s bytes\n' "${ARTIFACTS[@]}" > "$RECORD_DIR/artifact-sizes.tsv"
)

{
  printf 'build_status=0\n'
  printf 'elapsed_seconds=%s\n' "$(( END_EPOCH - START_EPOCH ))"
  printf 'recorded_utc_end=%s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  printf 'artifact_sha256=%s\n' "$RECORD_DIR/artifact-sha256.txt"
  printf 'ninja_summary:\n'
  grep -E 'ninja: .*Build Succeeded|#### build completed successfully' "$RECORD_DIR/build.log" || true
} > "$RECORD_DIR/build-summary.txt"

printf 'Build succeeded. Reproducibility evidence: %s\n' "$RECORD_DIR"
