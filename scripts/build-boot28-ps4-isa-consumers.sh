#!/usr/bin/env bash
set -Eeuo pipefail

usage() {
  cat <<'EOF'
Usage: build-boot28-ps4-isa-consumers.sh AOSP_ROOT OUT_DIR [JOBS]

Build the five PS4 ENG binaries that embed the affected Abseil hash and
their APEX bootstrap client against the same protobuf headers and libraries.
Record the installed files and their checksums under OUT_DIR.
The AOSP tree must already be bootstrapped from the pinned cleanroom manifest,
have the `core` patches applied, and have device/sony/ps4 staged with its local
ENG adb_keys public key.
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
[[ -f "$AOSP_ROOT/device/sony/ps4/gb01_ps4.mk" ]] || fail "PS4 ENG product is not staged"
[[ -f "$AOSP_ROOT/device/sony/ps4/adb_keys" ]] || fail "the local ENG adb_keys public key is not staged"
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
  --repo-status "$RECORD_DIR/repo-status.txt" \
  --resolved-manifest "$RECORD_DIR/resolved-manifest.xml" \
  --output "$RECORD_DIR/source-parity.json" \
  > "$RECORD_DIR/source-parity-summary.txt" \
  || fail "resolved AOSP source or one or more core patches do not match the cleanroom lock"

TARGETS=(libprotobuf-cpp-full libprotobuf-cpp-lite pbtombstone service.incremental libGLESv2_angle apexd init_first_stage init_second_stage out/target/product/ps4/ramdisk.img out/target/product/ps4/ramdisk/init out/target/product/ps4/ramdisk/boot28-debug-enable out/target/product/ps4/ramdisk/system/bin/snapuserd_ramdisk out/target/product/ps4/ramdisk/system/bin/toolbox_ramdisk out/target/product/ps4/ramdisk/system/etc/init/snapuserd.rc out/target/product/ps4/ramdisk/system/etc/ramdisk/build.prop out/target/product/ps4/vendor_ramdisk/fstab.android-desktop out/target/product/ps4/vendor_ramdisk/system/bin/linker64 out/target/product/ps4/vendor_ramdisk/system/bin/resize2fs out/target/product/ps4/vendor_ramdisk/system/bin/tune2fs out/host/linux-x86/bin/mkbootfs out/target/product/ps4/system/etc/fs_config_dirs out/target/product/ps4/system/etc/fs_config_files out/target/product/ps4/oem/etc/fs_config_dirs out/target/product/ps4/oem/etc/fs_config_files out/target/product/ps4/system/product/etc/fs_config_dirs out/target/product/ps4/system/product/etc/fs_config_files out/target/product/ps4/system/system_ext/etc/fs_config_dirs out/target/product/ps4/system/system_ext/etc/fs_config_files out/target/product/ps4/system/vendor/etc/fs_config_dirs out/target/product/ps4/system/vendor/etc/fs_config_files out/target/product/ps4/system/vendor/odm/etc/fs_config_dirs out/target/product/ps4/system/vendor/odm/etc/fs_config_files out/target/product/ps4/vendor_ramdisk/system/lib64/ld-android.so out/target/product/ps4/vendor_ramdisk/system/lib64/libMmdProperties.so out/target/product/ps4/vendor_ramdisk/system/lib64/libbase.so out/target/product/ps4/vendor_ramdisk/system/lib64/libc++.so out/target/product/ps4/vendor_ramdisk/system/lib64/libc.so out/target/product/ps4/vendor_ramdisk/system/lib64/libclang_rt.asan-x86_64-android.so out/target/product/ps4/vendor_ramdisk/system/lib64/libclang_rt.ubsan_standalone-x86_64-android.so out/target/product/ps4/vendor_ramdisk/system/lib64/libcrypto.so out/target/product/ps4/vendor_ramdisk/system/lib64/libcrypto_for_testing.so out/target/product/ps4/vendor_ramdisk/system/lib64/libcrypto_utils.so out/target/product/ps4/vendor_ramdisk/system/lib64/libcutils.so out/target/product/ps4/vendor_ramdisk/system/lib64/libcutils_sockets.so out/target/product/ps4/vendor_ramdisk/system/lib64/libdebuggerd_tombstone_proto_to_text.so out/target/product/ps4/vendor_ramdisk/system/lib64/libdl.so out/target/product/ps4/vendor_ramdisk/system/lib64/libdl_android.so out/target/product/ps4/vendor_ramdisk/system/lib64/libdm_flags_cc_lib.so out/target/product/ps4/vendor_ramdisk/system/lib64/libext2_blkid.so out/target/product/ps4/vendor_ramdisk/system/lib64/libext2_com_err.so out/target/product/ps4/vendor_ramdisk/system/lib64/libext2_e2p.so out/target/product/ps4/vendor_ramdisk/system/lib64/libext2_quota.so out/target/product/ps4/vendor_ramdisk/system/lib64/libext2_uuid.so out/target/product/ps4/vendor_ramdisk/system/lib64/libext2fs.so out/target/product/ps4/vendor_ramdisk/system/lib64/libext4_utils.so out/target/product/ps4/vendor_ramdisk/system/lib64/libfec.so out/target/product/ps4/vendor_ramdisk/system/lib64/libfec_rs.so out/target/product/ps4/vendor_ramdisk/system/lib64/libfs_mgr.so out/target/product/ps4/vendor_ramdisk/system/lib64/libfscrypt.so out/target/product/ps4/vendor_ramdisk/system/lib64/libgflags.so out/target/product/ps4/vendor_ramdisk/system/lib64/libgsi.so out/target/product/ps4/vendor_ramdisk/system/lib64/libjsoncpp.so out/target/product/ps4/vendor_ramdisk/system/lib64/liblog.so out/target/product/ps4/vendor_ramdisk/system/lib64/liblogwrap.so out/target/product/ps4/vendor_ramdisk/system/lib64/liblp.so out/target/product/ps4/vendor_ramdisk/system/lib64/liblz4.so out/target/product/ps4/vendor_ramdisk/system/lib64/liblzma.so out/target/product/ps4/vendor_ramdisk/system/lib64/libm.so out/target/product/ps4/vendor_ramdisk/system/lib64/libpackagelistparser.so out/target/product/ps4/vendor_ramdisk/system/lib64/libpcre2.so out/target/product/ps4/vendor_ramdisk/system/lib64/libprocessgroup.so out/target/product/ps4/vendor_ramdisk/system/lib64/libprocinfo.so out/target/product/ps4/vendor_ramdisk/system/lib64/libprotobuf-cpp-lite-6.33.5-absl20260526.so out/target/product/ps4/vendor_ramdisk/system/lib64/libselinux.so out/target/product/ps4/vendor_ramdisk/system/lib64/libsnapshot_flags_cc_lib.so out/target/product/ps4/vendor_ramdisk/system/lib64/libsparse.so out/target/product/ps4/vendor_ramdisk/system/lib64/libsquashfs_utils.so out/target/product/ps4/vendor_ramdisk/system/lib64/libstdc++.so out/target/product/ps4/vendor_ramdisk/system/lib64/libunwindstack.so out/target/product/ps4/vendor_ramdisk/system/lib64/liburing_cpp.so out/target/product/ps4/vendor_ramdisk/system/lib64/libz.so out/target/product/ps4/vendor_ramdisk/system/lib64/libziparchive.so out/target/product/ps4/vendor_ramdisk/system/lib64/libzstd.so out/target/product/ps4/vendor_ramdisk/system/lib64/pw_allocator.so out/target/product/ps4/vendor_ramdisk/system/lib64/pw_checksum.so out/target/product/ps4/vendor_ramdisk/system/lib64/pw_hdlc.so out/target/product/ps4/vendor_ramdisk/system/lib64/pw_metric.so out/target/product/ps4/vendor_ramdisk/system/lib64/pw_snapshot_service_pwpb.so out/target/product/ps4/vendor_ramdisk/system/lib64/pw_stream_interval_reader.so out/target/product/ps4/vendor_ramdisk/system/lib64/pw_trace.so out/target/product/ps4/vendor_ramdisk/system/lib64/pw_trace_decoder.so out/target/product/ps4/vendor_ramdisk/system/lib64/zlib_google_compression_utils_portable.so
  out/host/linux-x86/bin/avbtool
  out/host/linux-x86/bin/fec
  out/host/linux-x86/bin/lpdump
  out/host/linux-x86/bin/lpunpack
  out/host/linux-x86/bin/mkbootimg
  out/host/linux-x86/bin/unpack_bootimg
  out/target/product/ps4/system/apex/com.android.adbd.capex
  out/soong/.intermediates/build/make/tools/otatools_package/otatools-package/linux_glibc_x86_64/gen/otatools.zip
  out/target/product/ps4/system/apex/com.android.runtime.apex
  out/target/product/ps4/system/bin/apexd
  out/target/product/ps4/system/bin/bootstrap/linker64
  out/target/product/ps4/system/bin/init
  out/target/product/ps4/system/bin/logcatd
  out/target/product/ps4/system/bin/logpersist.cat
  out/target/product/ps4/system/bin/logpersist.start
  out/target/product/ps4/system/bin/logpersist.stop
  out/target/product/ps4/system/build.prop
  out/target/product/ps4/system/etc/init/logcatd.rc
  out/target/product/ps4/system/etc/init/hw/init.boot28-ps4.rc
  out/target/product/ps4/system/etc/init/timberslide.rc
  out/target/product/ps4/system/etc/init/udsattestation.rc
  out/target/product/ps4/system/etc/init/misctrl.rc
  out/target/product/ps4/system/etc/init/bert_collector.rc
  out/target/product/ps4/system/vendor/etc/init/suspend_notification_service.rc
  out/target/product/ps4/system/vendor/etc/init/suspend_diagnostics.rc
  out/target/product/ps4/system/vendor/etc/init/touchpad-inhibitor-service.rc
  out/target/product/ps4/system/vendor/etc/init/hal_desktop_charge_control_default.rc
  out/target/product/ps4/system/vendor/etc/init/storage_metrics_service.rc
  out/target/product/ps4/system/vendor/etc/init/android.hardware.health-service.android-desktop.rc
  out/target/product/ps4/system/vendor/etc/init/android.hardware.camera.provider@2.7-service-legacy-wrapper.rc
  out/target/product/ps4/system/vendor/etc/init/android.hardware.camera.provider-usb-service.android-desktop.rc
  out/target/product/ps4/system/vendor/bin/crossystem.ps4
  out/target/product/ps4/system/vendor/bin/hw/android.hardware.camera.provider-V1-external-service
  out/target/product/ps4/system/vendor/etc/init/android.hardware.camera.provider-V1-external-service.rc
  out/target/product/ps4/system/vendor/etc/vintf/manifest/android.hardware.camera.provider.external.xml
  out/target/product/ps4/system/vendor/etc/permissions/android.hardware.camera.external.xml
  out/target/product/ps4/system/vendor/lib64/android.hardware.camera.device-V1-ndk.so
  out/target/product/ps4/system/vendor/lib64/android.hardware.camera.metadata-V1-ndk.so
  out/target/product/ps4/system/vendor/lib64/android.hardware.camera.provider-V1-external-impl.so
  out/target/product/ps4/system/vendor/lib64/android.hardware.camera.provider-V1-ndk.so
  out/target/product/ps4/system/vendor/lib64/camera.device-external-impl.so
  out/target/product/ps4/system/vendor/bin/hw/vendor.google.desktop.ec-executor
  out/target/product/ps4/system/vendor/etc/init/ec-executor.rc
  out/target/product/ps4/system/vendor/etc/vintf/manifest/vendor.google.desktop.ec-executor.xml
  out/target/product/ps4/system/etc/bpf/bpfRingbufProg.bpf
  out/target/product/ps4/system/etc/bpf/memevents/bpfMemEventsTest.bpf
  out/target/product/ps4/system/lib64/bootstrap/libc.so
  out/target/product/ps4/system/lib64/bootstrap/libdl.so
  out/target/product/ps4/system/lib64/bootstrap/libdl_android.so
  out/target/product/ps4/system/lib64/bootstrap/libm.so
  out/target/product/ps4/system/product/etc/build.prop
  out/target/product/ps4/system/product/etc/security/adb_keys
  out/target/product/ps4/system/system_ext/etc/build.prop
  out/target/product/ps4/system/vendor/bin/hw/android.hardware.composer.hwc3-service.drm
  out/target/product/ps4/system/vendor/bin/hw/android.hardware.graphics.allocator-service.minigbm
  out/target/product/ps4/system/vendor/build.prop
  out/target/product/ps4/system/vendor/odm/etc/build.prop
  out/target/product/ps4/system/vendor/lib64/drm_hwcomposer_atom_reporter.so
  out/target/product/ps4/system/vendor/lib64/hw/gralloc.minigbm.so
  out/target/product/ps4/system/vendor/lib64/hw/mapper.minigbm.so
  out/target/product/ps4/system/vendor/lib64/libminigbm_gralloc.so
  out/target/product/ps4/system/vendor/lib64/libminigbm_gralloc4_utils.so
  out/target/product/ps4/system/vendor/lib64/egl/libEGL_mesa.so
  out/target/product/ps4/system/vendor/lib64/egl/libGLESv1_CM_mesa.so
  out/target/product/ps4/system/vendor/lib64/egl/libGLESv2_mesa.so
  out/target/product/ps4/system/vendor/lib64/libgallium_dri.so
  out/target/product/ps4/system/vendor/lib64/libgbm_mesa.so
  out/target/product/ps4/system/vendor/lib64/gbm/dri_gbm.so
  out/target/product/ps4/system/vendor/lib64/hw/vulkan.radeon.so
  out/target/product/ps4/system/vendor/lib64/libcrypto.so
  out/target/product/ps4/system/vendor/lib64/libssl.so
)

R01_TARGETS=(
  libcrypto
  libssl
  libz
  libhwui
  out/target/product/ps4/system/lib64/libcrypto.so
  out/target/product/ps4/system/lib64/libssl.so
  out/target/product/ps4/system/lib64/libz.so
  out/target/product/ps4/system/lib64/libhwui.so
  out/target/product/ps4/vendor_ramdisk/system/lib64/libcrypto.so
  out/target/product/ps4/vendor_ramdisk/system/lib64/libz.so
  out/target/product/ps4/apex/com.android.adbd/lib64/libcrypto.so
  out/target/product/ps4/apex/com.android.bt/lib64/libcrypto.so
  out/target/product/ps4/apex/com.android.configinfrastructure/lib64/libcrypto.so
  out/target/product/ps4/apex/com.android.configinfrastructure/lib64/libssl.so
  out/target/product/ps4/apex/com.android.conscrypt/lib64/libcrypto.so
  out/target/product/ps4/apex/com.android.conscrypt/lib64/libssl.so
  out/target/product/ps4/apex/com.android.ondevicepersonalization/lib64/libcrypto.so
  out/target/product/ps4/apex/com.android.tethering/lib64/libcrypto.so
  out/target/product/ps4/apex/com.android.tethering/lib64/libssl.so
  out/target/product/ps4/apex/com.android.wifi/lib64/libcrypto.so
  out/target/product/ps4/apex/com.android.wifi/lib64/libssl.so
)
TARGETS+=("${R01_TARGETS[@]}")

# K04 storage protection and exFAT utilities must be part of the same primary
# native ENG inventory as the R01 libraries, never supplied by a supplement.
K04_TARGETS=(
  vold
  fsck.exfat
  mkfs.exfat
  out/target/product/ps4/system/bin/vold
  out/target/product/ps4/system/bin/fsck.exfat
  out/target/product/ps4/system/bin/mkfs.exfat
)
TARGETS+=("${K04_TARGETS[@]}")

N3_TARGETS=(
  libaudioprocessing
  libaudioutils
  libblas
  libFFTEm
  out/target/product/ps4/system/lib64/libaudioprocessing.so
  out/target/product/ps4/system/lib64/libaudioutils.so
  out/target/product/ps4/system/lib64/libblas.so
  out/target/product/ps4/system/lib64/libFFTEm.so
)
TARGETS+=("${N3_TARGETS[@]}")

# PS4-native EC executor that replaces the ChromeOS embedded controller service.
TARGETS+=(vendor.google.desktop.ec-executor.ps4)
TARGETS+=(crossystem.ps4)
# AOSP external camera provider and its feature and VINTF files.
TARGETS+=(android.hardware.camera.provider-V1-external-service android.hardware.camera.provider.external.ps4.xml android.hardware.camera.external.ps4.xml)
# Pinned Mesa vendor libraries staged at vendor/boot28/mesa (mesa/26.3.1/aosp).
TARGETS+=(boot28_libEGL_mesa boot28_libGLESv1_CM_mesa boot28_libGLESv2_mesa boot28_libgallium_dri boot28_libgbm_mesa boot28_dri_gbm boot28_vulkan_radeon)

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

export TARGET_RELEASE=cp2a
source build/envsetup.sh
lunch gb01_ps4-cp2a-eng

[[ "$(get_build_var TARGET_PRODUCT)" == "gb01_ps4" ]] || fail "incorrect TARGET_PRODUCT"
[[ "$TARGET_RELEASE" == "cp2a" ]] || fail "incorrect TARGET_RELEASE"
[[ "$(get_build_var TARGET_BUILD_VARIANT)" == "eng" ]] || fail "ENG compilation is mandatory"
[[ "$(get_build_var TARGET_ARCH)" == "x86_64" ]] || fail "x86_64 architecture is mandatory"
[[ "$(get_build_var TARGET_ARCH_VARIANT)" == "jaguar" ]] || fail "Jaguar architecture variant is mandatory"
[[ "$(get_build_var TARGET_CPU_VARIANT)" == "generic" ]] || fail "generic runtime CPU dispatch is mandatory"
{
  printf 'TARGET_PRODUCT=%s\n' "$(get_build_var TARGET_PRODUCT)"
  printf 'TARGET_RELEASE=%s\n' "$TARGET_RELEASE"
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


# BOOT28 strict ENG normal ramdisk acceptance
RAMDISK_ROOT="$OUT_DIR/target/product/ps4/ramdisk"

[[ -d "$RAMDISK_ROOT/debug_ramdisk" ]]     || fail "Normal ramdisk is missing debug_ramdisk mount point"

[[ -f "$RAMDISK_ROOT/init" && ! -L "$RAMDISK_ROOT/init" ]]     || fail "Missing compiled ENG first-stage init"

for directory in "$RAMDISK_ROOT" "$RAMDISK_ROOT/first_stage_ramdisk"; do
    for name in force_debuggable adb_debug.prop userdebug_plat_sepolicy.cil; do
        [[ ! -e "$directory/$name" && ! -L "$directory/$name" ]]             || fail "Unexpected debug override in normal ENG ramdisk: $directory/$name"
    done
done


# Record the complete generated ENG ramdisk staging tree.
python3 "$PROJECT_ROOT/scripts/boot28_eng_ramdisk.py"     --root "$RAMDISK_ROOT"     --image "$OUT_DIR/target/product/ps4/ramdisk.img" --node-list "$AOSP_ROOT/system/core/rootdir/ramdisk_node_list"     --output "$RECORD_DIR/ramdisk-inventory.json"     || fail "ENG ramdisk inventory rejected"

# Require the ENG diagnostic activation marker.
cmp "$AOSP_ROOT/device/sony/ps4/ramdisk/boot28-debug-enable"     "$RAMDISK_ROOT/boot28-debug-enable"     || fail "Missing or mismatched ENG debug activation marker"

ARTIFACTS=(
  "target/product/ps4/system/lib64/libprotobuf-cpp-full-6.33.5-absl20260526.so"
  "target/product/ps4/system/lib64/libprotobuf-cpp-lite-6.33.5-absl20260526.so"
  "target/product/ps4/system/bin/pbtombstone"
  "target/product/ps4/system/lib64/service.incremental.so"
  "target/product/ps4/system/lib64/libGLESv2_angle.so"
  "target/product/ps4/system/bin/apexd"
  "target/product/ps4/ramdisk.img"
  "target/product/ps4/ramdisk/init"
  "target/product/ps4/ramdisk/system/bin/snapuserd_ramdisk"
  "target/product/ps4/ramdisk/system/bin/toolbox_ramdisk"
  "target/product/ps4/ramdisk/system/etc/init/snapuserd.rc"
  "target/product/ps4/ramdisk/system/etc/ramdisk/build.prop"
  "target/product/ps4/ramdisk/boot28-debug-enable"
  "target/product/ps4/system/bin/init"
  "target/product/ps4/vendor_ramdisk/fstab.android-desktop"
  "target/product/ps4/vendor_ramdisk/system/bin/linker64"
  "target/product/ps4/vendor_ramdisk/system/bin/resize2fs"
  "target/product/ps4/vendor_ramdisk/system/bin/tune2fs"
  "target/product/ps4/system/etc/fs_config_dirs"
  "target/product/ps4/system/etc/fs_config_files"
  "target/product/ps4/oem/etc/fs_config_dirs"
  "target/product/ps4/oem/etc/fs_config_files"
  "target/product/ps4/system/product/etc/fs_config_dirs"
  "target/product/ps4/system/product/etc/fs_config_files"
  "target/product/ps4/system/system_ext/etc/fs_config_dirs"
  "target/product/ps4/system/system_ext/etc/fs_config_files"
  "target/product/ps4/system/vendor/etc/fs_config_dirs"
  "target/product/ps4/system/vendor/etc/fs_config_files"
  "target/product/ps4/system/vendor/odm/etc/fs_config_dirs"
  "target/product/ps4/system/vendor/odm/etc/fs_config_files"
  "target/product/ps4/vendor_ramdisk/system/lib64/ld-android.so"
  "target/product/ps4/vendor_ramdisk/system/lib64/libMmdProperties.so"
  "target/product/ps4/vendor_ramdisk/system/lib64/libbase.so"
  "target/product/ps4/vendor_ramdisk/system/lib64/libc++.so"
  "target/product/ps4/vendor_ramdisk/system/lib64/libc.so"
  "target/product/ps4/vendor_ramdisk/system/lib64/libclang_rt.asan-x86_64-android.so"
  "target/product/ps4/vendor_ramdisk/system/lib64/libclang_rt.ubsan_standalone-x86_64-android.so"
  "target/product/ps4/vendor_ramdisk/system/lib64/libcrypto.so"
  "target/product/ps4/vendor_ramdisk/system/lib64/libcrypto_for_testing.so"
  "target/product/ps4/vendor_ramdisk/system/lib64/libcrypto_utils.so"
  "target/product/ps4/vendor_ramdisk/system/lib64/libcutils.so"
  "target/product/ps4/vendor_ramdisk/system/lib64/libcutils_sockets.so"
  "target/product/ps4/vendor_ramdisk/system/lib64/libdebuggerd_tombstone_proto_to_text.so"
  "target/product/ps4/vendor_ramdisk/system/lib64/libdl.so"
  "target/product/ps4/vendor_ramdisk/system/lib64/libdl_android.so"
  "target/product/ps4/vendor_ramdisk/system/lib64/libdm_flags_cc_lib.so"
  "target/product/ps4/vendor_ramdisk/system/lib64/libext2_blkid.so"
  "target/product/ps4/vendor_ramdisk/system/lib64/libext2_com_err.so"
  "target/product/ps4/vendor_ramdisk/system/lib64/libext2_e2p.so"
  "target/product/ps4/vendor_ramdisk/system/lib64/libext2_quota.so"
  "target/product/ps4/vendor_ramdisk/system/lib64/libext2_uuid.so"
  "target/product/ps4/vendor_ramdisk/system/lib64/libext2fs.so"
  "target/product/ps4/vendor_ramdisk/system/lib64/libext4_utils.so"
  "target/product/ps4/vendor_ramdisk/system/lib64/libfec.so"
  "target/product/ps4/vendor_ramdisk/system/lib64/libfec_rs.so"
  "target/product/ps4/vendor_ramdisk/system/lib64/libfs_mgr.so"
  "target/product/ps4/vendor_ramdisk/system/lib64/libfscrypt.so"
  "target/product/ps4/vendor_ramdisk/system/lib64/libgflags.so"
  "target/product/ps4/vendor_ramdisk/system/lib64/libgsi.so"
  "target/product/ps4/vendor_ramdisk/system/lib64/libjsoncpp.so"
  "target/product/ps4/vendor_ramdisk/system/lib64/liblog.so"
  "target/product/ps4/vendor_ramdisk/system/lib64/liblogwrap.so"
  "target/product/ps4/vendor_ramdisk/system/lib64/liblp.so"
  "target/product/ps4/vendor_ramdisk/system/lib64/liblz4.so"
  "target/product/ps4/vendor_ramdisk/system/lib64/liblzma.so"
  "target/product/ps4/vendor_ramdisk/system/lib64/libm.so"
  "target/product/ps4/vendor_ramdisk/system/lib64/libpackagelistparser.so"
  "target/product/ps4/vendor_ramdisk/system/lib64/libpcre2.so"
  "target/product/ps4/vendor_ramdisk/system/lib64/libprocessgroup.so"
  "target/product/ps4/vendor_ramdisk/system/lib64/libprocinfo.so"
  "target/product/ps4/vendor_ramdisk/system/lib64/libprotobuf-cpp-lite-6.33.5-absl20260526.so"
  "target/product/ps4/vendor_ramdisk/system/lib64/libselinux.so"
  "target/product/ps4/vendor_ramdisk/system/lib64/libsnapshot_flags_cc_lib.so"
  "target/product/ps4/vendor_ramdisk/system/lib64/libsparse.so"
  "target/product/ps4/vendor_ramdisk/system/lib64/libsquashfs_utils.so"
  "target/product/ps4/vendor_ramdisk/system/lib64/libstdc++.so"
  "target/product/ps4/vendor_ramdisk/system/lib64/libunwindstack.so"
  "target/product/ps4/vendor_ramdisk/system/lib64/liburing_cpp.so"
  "target/product/ps4/vendor_ramdisk/system/lib64/libz.so"
  "target/product/ps4/vendor_ramdisk/system/lib64/libziparchive.so"
  "target/product/ps4/vendor_ramdisk/system/lib64/libzstd.so"
  "target/product/ps4/vendor_ramdisk/system/lib64/pw_allocator.so"
  "target/product/ps4/vendor_ramdisk/system/lib64/pw_checksum.so"
  "target/product/ps4/vendor_ramdisk/system/lib64/pw_hdlc.so"
  "target/product/ps4/vendor_ramdisk/system/lib64/pw_metric.so"
  "target/product/ps4/vendor_ramdisk/system/lib64/pw_snapshot_service_pwpb.so"
  "target/product/ps4/vendor_ramdisk/system/lib64/pw_stream_interval_reader.so"
  "target/product/ps4/vendor_ramdisk/system/lib64/pw_trace.so"
  "target/product/ps4/vendor_ramdisk/system/lib64/pw_trace_decoder.so"
  "target/product/ps4/vendor_ramdisk/system/lib64/zlib_google_compression_utils_portable.so"

  target/product/ps4/system/apex/com.android.adbd.capex
  target/product/ps4/system/apex/com.android.runtime.apex
  target/product/ps4/system/bin/bootstrap/linker64
  target/product/ps4/system/bin/logcatd
  target/product/ps4/system/bin/logpersist.start
  target/product/ps4/system/build.prop
  target/product/ps4/system/etc/init/logcatd.rc
  target/product/ps4/system/etc/init/hw/init.boot28-ps4.rc
  target/product/ps4/system/etc/init/timberslide.rc
  target/product/ps4/system/etc/init/udsattestation.rc
  target/product/ps4/system/etc/init/misctrl.rc
  target/product/ps4/system/etc/init/bert_collector.rc
  target/product/ps4/system/vendor/etc/init/suspend_notification_service.rc
  target/product/ps4/system/vendor/etc/init/suspend_diagnostics.rc
  target/product/ps4/system/vendor/etc/init/touchpad-inhibitor-service.rc
  target/product/ps4/system/vendor/etc/init/hal_desktop_charge_control_default.rc
  target/product/ps4/system/vendor/etc/init/storage_metrics_service.rc
  target/product/ps4/system/vendor/etc/init/android.hardware.health-service.android-desktop.rc
  target/product/ps4/system/vendor/etc/init/android.hardware.camera.provider@2.7-service-legacy-wrapper.rc
  target/product/ps4/system/vendor/etc/init/android.hardware.camera.provider-usb-service.android-desktop.rc
  target/product/ps4/system/vendor/bin/crossystem.ps4
  target/product/ps4/system/vendor/bin/hw/android.hardware.camera.provider-V1-external-service
  target/product/ps4/system/vendor/etc/init/android.hardware.camera.provider-V1-external-service.rc
  target/product/ps4/system/vendor/etc/vintf/manifest/android.hardware.camera.provider.external.xml
  target/product/ps4/system/vendor/etc/permissions/android.hardware.camera.external.xml
  target/product/ps4/system/vendor/lib64/android.hardware.camera.device-V1-ndk.so
  target/product/ps4/system/vendor/lib64/android.hardware.camera.metadata-V1-ndk.so
  target/product/ps4/system/vendor/lib64/android.hardware.camera.provider-V1-external-impl.so
  target/product/ps4/system/vendor/lib64/android.hardware.camera.provider-V1-ndk.so
  target/product/ps4/system/vendor/lib64/camera.device-external-impl.so
  target/product/ps4/system/vendor/bin/hw/vendor.google.desktop.ec-executor
  target/product/ps4/system/vendor/etc/init/ec-executor.rc
  target/product/ps4/system/vendor/etc/vintf/manifest/vendor.google.desktop.ec-executor.xml
  target/product/ps4/system/vendor/lib64/egl/libEGL_mesa.so
  target/product/ps4/system/vendor/lib64/egl/libGLESv1_CM_mesa.so
  target/product/ps4/system/vendor/lib64/egl/libGLESv2_mesa.so
  target/product/ps4/system/vendor/lib64/libgallium_dri.so
  target/product/ps4/system/vendor/lib64/libgbm_mesa.so
  target/product/ps4/system/vendor/lib64/gbm/dri_gbm.so
  target/product/ps4/system/vendor/lib64/hw/vulkan.radeon.so
  target/product/ps4/system/vendor/lib64/libcrypto.so
  target/product/ps4/system/vendor/lib64/libssl.so
  target/product/ps4/system/etc/bpf/bpfRingbufProg.bpf
  target/product/ps4/system/etc/bpf/memevents/bpfMemEventsTest.bpf
  target/product/ps4/system/lib64/bootstrap/libc.so
  target/product/ps4/system/lib64/bootstrap/libdl.so
  target/product/ps4/system/lib64/bootstrap/libdl_android.so
  target/product/ps4/system/lib64/bootstrap/libm.so
  target/product/ps4/system/product/etc/build.prop
  target/product/ps4/system/product/etc/security/adb_keys
  target/product/ps4/system/system_ext/etc/build.prop
  target/product/ps4/system/vendor/bin/hw/android.hardware.composer.hwc3-service.drm
  target/product/ps4/system/vendor/bin/hw/android.hardware.graphics.allocator-service.minigbm
  target/product/ps4/system/vendor/build.prop
  target/product/ps4/system/vendor/odm/etc/build.prop
  target/product/ps4/system/vendor/lib64/drm_hwcomposer_atom_reporter.so
  target/product/ps4/system/vendor/lib64/hw/gralloc.minigbm.so
  target/product/ps4/system/vendor/lib64/hw/mapper.minigbm.so
  target/product/ps4/system/vendor/lib64/libminigbm_gralloc.so
  target/product/ps4/system/vendor/lib64/libminigbm_gralloc4_utils.so
)

R01_ARTIFACTS=(
  target/product/ps4/system/lib64/libcrypto.so
  target/product/ps4/system/lib64/libssl.so
  target/product/ps4/system/lib64/libz.so
  target/product/ps4/system/lib64/libhwui.so
  target/product/ps4/apex/com.android.adbd/lib64/libcrypto.so
  target/product/ps4/apex/com.android.bt/lib64/libcrypto.so
  target/product/ps4/apex/com.android.configinfrastructure/lib64/libcrypto.so
  target/product/ps4/apex/com.android.configinfrastructure/lib64/libssl.so
  target/product/ps4/apex/com.android.conscrypt/lib64/libcrypto.so
  target/product/ps4/apex/com.android.conscrypt/lib64/libssl.so
  target/product/ps4/apex/com.android.ondevicepersonalization/lib64/libcrypto.so
  target/product/ps4/apex/com.android.tethering/lib64/libcrypto.so
  target/product/ps4/apex/com.android.tethering/lib64/libssl.so
  target/product/ps4/apex/com.android.wifi/lib64/libcrypto.so
  target/product/ps4/apex/com.android.wifi/lib64/libssl.so
)
ARTIFACTS+=("${R01_ARTIFACTS[@]}")

K04_ARTIFACTS=(
  target/product/ps4/system/bin/vold
  target/product/ps4/system/bin/fsck.exfat
  target/product/ps4/system/bin/mkfs.exfat
)
ARTIFACTS+=("${K04_ARTIFACTS[@]}")

N3_ARTIFACTS=(
  target/product/ps4/system/lib64/libaudioprocessing.so
  target/product/ps4/system/lib64/libaudioutils.so
  target/product/ps4/system/lib64/libblas.so
  target/product/ps4/system/lib64/libFFTEm.so
)
ARTIFACTS+=("${N3_ARTIFACTS[@]}")

declare -A SEEN_ARTIFACTS=()

for relative in "${ARTIFACTS[@]}"; do
  [[ -z "${SEEN_ARTIFACTS[$relative]+x}" ]] \
    || fail "duplicate artifact path configured: $relative"
  SEEN_ARTIFACTS[$relative]=1
done

for relative in "${ARTIFACTS[@]}"; do
  [[ -f "$OUT_DIR/$relative" && ! -L "$OUT_DIR/$relative" ]] \
    || fail "expected installed PS4 output is missing or redirected: $OUT_DIR/$relative"
done

(
  cd "$OUT_DIR"
  test -f "$OUT_DIR/soong/.intermediates/build/make/tools/otatools_package/otatools-package/linux_glibc_x86_64/gen/otatools.zip" || exit 1
  test ! -L "$OUT_DIR/soong/.intermediates/build/make/tools/otatools_package/otatools-package/linux_glibc_x86_64/gen/otatools.zip" || exit 1
  test -s "$OUT_DIR/soong/.intermediates/build/make/tools/otatools_package/otatools-package/linux_glibc_x86_64/gen/otatools.zip" || exit 1
  (cd "$OUT_DIR" && sha256sum -- soong/.intermediates/build/make/tools/otatools_package/otatools-package/linux_glibc_x86_64/gen/otatools.zip) > "$RECORD_DIR/signing-toolchain-sha256.txt" || exit 1
  sha256sum "${ARTIFACTS[@]}" > "$RECORD_DIR/artifact-sha256.txt"
  python3 "$PROJECT_ROOT/scripts/boot28_eng_build_inventory.py" --out "$OUT_DIR" --evidence "$RECORD_DIR" || fail "ENG build inventory rejected"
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
