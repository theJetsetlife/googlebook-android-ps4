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
    logpersist.start

# PS4 AMDGPU currently exposes legacy KMS. HWC3's patched legacy backend is
# selected with overlays disabled, while Minigbm uses a verified linear scanout
# fallback. Mesa GBM and any Ruby-native allocator libraries remain separate
# integration inputs and are not replaced by these packages.
PRODUCT_VENDOR_PROPERTIES += \
    dalvik.vm.isa.x86_64.variant=generic \
    ro.bionic.cpu_variant=generic \
    ro.product.board=PS4 \
    ro.board.platform=PS4 \
    ro.hardware.hwcomposer=drm \
    ro.vendor.hwc.use_overlay_planes=false \
    ro.vendor.hwc.drm.present_fence_not_reliable=true \
    debug.minigbm.amdgpu.linear_only=true

PRODUCT_SYSTEM_PROPERTIES += \
    persist.logd.logpersistd=logcatd \
    persist.logd.logpersistd.buffer=all \
    persist.logd.logpersistd.size=32 \
    persist.logd.logpersistd.rotate_kbytes=4096

# This product is userdebug-only. ADB remains key-authenticated and is exposed
# through the PS4 Ethernet interface on the local network.
PRODUCT_PRODUCT_PROPERTIES += \
    persist.adb.tcp.port=5555
