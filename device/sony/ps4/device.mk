# Common PS4 product integration. Keep the original Ruby system/vendor inputs
# local and opt them in only after their import manifest has been checked.

$(call inherit-product-if-exists, vendor/gb01/ruby/ruby.mk)

# Install the operator-supplied ADB public key on debuggable builds. The key is
# staged locally as device/sony/ps4/adb_keys and is never part of this source
# repository. build/make clears PRODUCT_ADB_KEYS for non-debuggable variants.
PRODUCT_ADB_KEYS := device/sony/ps4/adb_keys

# AOSP logpersist.start provides its own init service and bounded log rotation.
# It stores logs under /data/misc/logd after /data is mounted, including the
# all-buffer log stream used to retain AVC diagnostics during development.
PRODUCT_PACKAGES += \
    android.hardware.composer.hwc3-service.drm \
    android.hardware.graphics.allocator-service.minigbm \
    mapper.minigbm \
    vendor.google.desktop.ec-executor.ps4 \
    crossystem.ps4 \
    logpersist.start

# PS4 AMDGPU currently exposes legacy KMS. HWC3's patched legacy backend is
# selected with overlays disabled, while Minigbm uses a verified linear scanout
# fallback.
#
# Mesa 26.3.1 (RadeonSI EGL/GLES, GBM and RADV) is the PS4 GPU driver. Ruby ships
# ANGLE on Intel Vulkan, which cannot run here, so the vendor partition selects
# Mesa. The libraries are pinned prebuilts staged at vendor/boot28/mesa (see
# mesa/26.3.1/aosp). minigbm's amdgpu backend allocates through libgbm_mesa.so.
# SurfaceFlinger and HWUI use the GL renderer until RADV is verified on Liverpool
# (HWUI through TARGET_USES_VULKAN in BoardConfig.mk).
PRODUCT_PACKAGES += \
    boot28_libEGL_mesa \
    boot28_libGLESv1_CM_mesa \
    boot28_libGLESv2_mesa \
    boot28_libgallium_dri \
    boot28_libgbm_mesa \
    boot28_dri_gbm \
    boot28_vulkan_radeon

# Ruby's vendor BoringSSL is built for an x86-64-v3 baseline (SHA-NI, ADX and
# BMI2 assumed at compile time); the source-built vendor variants select those
# paths from CPUID. Both vendor partitions replace Ruby's pair with them.
PRODUCT_PACKAGES += \
    libcrypto.vendor \
    libssl.vendor

PRODUCT_VENDOR_PROPERTIES += \
    ro.hardware.egl=mesa \
    ro.hardware.vulkan=radeon \
    ro.opengles.version=196610 \
    debug.renderengine.backend=skiaglthreaded

PRODUCT_VENDOR_PROPERTIES += \
    dalvik.vm.isa.x86_64.variant=generic \
    ro.bionic.cpu_variant=generic \
    ro.product.board=PS4 \
    ro.hardware.hwcomposer=drm \
    ro.vendor.hwc.use_overlay_planes=false \
    ro.vendor.hwc.drm.present_fence_not_reliable=true \
    debug.minigbm.amdgpu.linear_only=true

PRODUCT_SYSTEM_PROPERTIES += \
    persist.logd.logpersistd=logcatd \
    persist.logd.logpersistd.buffer=all \
    persist.logd.logpersistd.size=32 \
    persist.logd.logpersistd.rotate_kbytes=4096

# Platform settings that Ruby's system build.prop carries and the donor vendor
# userspace depends on. The desktop audio HAL registers its IModule/bluetooth
# instance only when bluetooth.hfp.software_datapath.enabled is true, while its
# VINTF fragment and audio policy XML always declare that module: without the
# property audioserver waits for it forever and system_server aborts when
# SoundTrigger cannot reach the audio policy service.
PRODUCT_SYSTEM_PROPERTIES += \
    bluetooth.hfp.software_datapath.enabled=true \
    bluetooth.sco.managed_by_audio=true \
    bluetooth.power.suspend.hid_wake_up.enabled=true \
    audio.timecheck.timeout_duration_ms=3500 \
    audio.timecheck.second_chance_duration_ms=2500 \
    persist.sys.settings.enable_desktop_ui=true \
    persist.sys.fuse.passthrough.enable=true \
    dalvik.vm.boot-dex2oat-threads=4 \
    dalvik.vm.dex2oat-threads=4 \
    dalvik.vm.background-dex2oat-threads=4 \
    ro.surface_flinger.set_idle_timer_ms=1000 \
    ro.system_settings.service.disable_parallelize_onbootphase=true

# Select Berberis for 64-bit ARM apps on this x86_64-only PS4 product.
# The native bridge and matching ARM64 runtime are carried from the Ruby system
# donor and are checked again when the final system candidate is assembled.
PRODUCT_SYSTEM_PROPERTIES += \
    ro.dalvik.vm.native.bridge=libndk_translation.so \
    ro.dalvik.vm.isa.arm64=x86_64 \
    ro.berberis.is_2nd_native_bridge=true \
    ro.berberis.version=16.0.0

# This product is ENG-only. ADB remains key-authenticated and is exposed
# through the PS4 Ethernet interface on the local network.
PRODUCT_PRODUCT_PROPERTIES += \
    persist.adb.tcp.port=5555

# BOOT28 native ENG early-boot diagnostic activation.
ifeq ($(TARGET_BUILD_VARIANT),eng)
PRODUCT_COPY_FILES += device/sony/ps4/ramdisk/boot28-debug-enable:ramdisk/boot28-debug-enable
endif

# Second-stage init selects this file through androidboot.init_rc.
PRODUCT_COPY_FILES += device/sony/ps4/init/init.boot28-ps4.rc:system/etc/init/hw/init.boot28-ps4.rc

# Service integration: Ruby services whose hardware does not exist on the PlayStation 4 stay
# declared and startable by name, but must not start automatically. Each file documents its evidence.
PRODUCT_COPY_FILES += \
    device/sony/ps4/system/etc/init/timberslide.rc:system/etc/init/timberslide.rc \
    device/sony/ps4/system/etc/init/udsattestation.rc:system/etc/init/udsattestation.rc \
    device/sony/ps4/system/etc/init/misctrl.rc:system/etc/init/misctrl.rc \
    device/sony/ps4/system/etc/init/bert_collector.rc:system/etc/init/bert_collector.rc \
    device/sony/ps4/vendor/etc/init/suspend_notification_service.rc:$(TARGET_COPY_OUT_VENDOR)/etc/init/suspend_notification_service.rc \
    device/sony/ps4/vendor/etc/init/suspend_diagnostics.rc:$(TARGET_COPY_OUT_VENDOR)/etc/init/suspend_diagnostics.rc \
    device/sony/ps4/vendor/etc/init/touchpad-inhibitor-service.rc:$(TARGET_COPY_OUT_VENDOR)/etc/init/touchpad-inhibitor-service.rc \
    device/sony/ps4/vendor/etc/init/hal_desktop_charge_control_default.rc:$(TARGET_COPY_OUT_VENDOR)/etc/init/hal_desktop_charge_control_default.rc \
    device/sony/ps4/vendor/etc/init/storage_metrics_service.rc:$(TARGET_COPY_OUT_VENDOR)/etc/init/storage_metrics_service.rc \
    device/sony/ps4/vendor/etc/init/android.hardware.health-service.android-desktop.rc:$(TARGET_COPY_OUT_VENDOR)/etc/init/android.hardware.health-service.android-desktop.rc \
    device/sony/ps4/vendor/etc/init/android.hardware.camera.provider@2.7-service-legacy-wrapper.rc:$(TARGET_COPY_OUT_VENDOR)/etc/init/android.hardware.camera.provider@2.7-service-legacy-wrapper.rc \
    device/sony/ps4/vendor/etc/init/android.hardware.camera.provider-usb-service.android-desktop.rc:$(TARGET_COPY_OUT_VENDOR)/etc/init/android.hardware.camera.provider-usb-service.android-desktop.rc

# USB (UVC) camera: the AOSP external camera provider reads /dev/video* and watches /dev with
# inotify for hotplug. The donor USB and legacy providers above stay disabled.
PRODUCT_PACKAGES += \
    android.hardware.camera.provider-V1-external-service \
    android.hardware.camera.provider.external.ps4.xml \
    android.hardware.camera.external.ps4.xml

# Complete native ENG generic ramdisk components.
PRODUCT_PACKAGES += init_first_stage snapuserd_ramdisk toolbox_ramdisk ramdisk-build.prop

# Native PS4 first-stage filesystem utilities.
# Build vendor ramdisk variants independently of vendor_boot packaging.
ifeq ($(TARGET_BUILD_VARIANT),eng)
PRODUCT_PACKAGES += linker.vendor_ramdisk
PRODUCT_PACKAGES += resize2fs.vendor_ramdisk
PRODUCT_PACKAGES += tune2fs.vendor_ramdisk
PRODUCT_COPY_FILES += device/sony/ps4/fstab/fstab.android-desktop:vendor_ramdisk/fstab.android-desktop
endif

# Require authenticated ADB on the native ENG platform.
PRODUCT_SYSTEM_PROPERTIES += ro.adb.secure=1
