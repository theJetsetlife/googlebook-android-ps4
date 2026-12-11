# BOOT28 PS4 product scaffold. See README.md before staging this tree.
# This target describes AOSP's system/product build context; it is not yet a
# complete, bootable PS4 image or a replacement for the Ruby donor partitions.

$(call inherit-product, $(SRC_TARGET_DIR)/product/core_64_bit_only.mk)
$(call inherit-product, $(SRC_TARGET_DIR)/product/generic_system.mk)
$(call inherit-product, $(SRC_TARGET_DIR)/product/aosp_product.mk)
$(call inherit-product, device/sony/ps4/device.mk)

PRODUCT_NAME := gb01_ps4
PRODUCT_DEVICE := ps4
PRODUCT_BRAND := Sony
PRODUCT_MODEL := PlayStation 4
PRODUCT_MANUFACTURER := Sony

TARGET_SUPPORTS_32_BIT_APPS := false
TARGET_SUPPORTS_64_BIT_APPS := true

# Ruby reports API 37 and dynamic partitions. The final framework manifest,
# logical-partition groups, and image extents still require validation against
# the read-only donor image before a product image can be assembled.
PRODUCT_SHIPPING_API_LEVEL := 37
PRODUCT_USE_DYNAMIC_PARTITIONS := true

# ARM64 native-bridge build configuration lives in BoardConfig.mk and its
# runtime properties live in device.mk. App/JNI compatibility and physical
# stability still require G03/G04 acceptance on the final candidate image.

# BOOT28 K04 removable storage
PRODUCT_PACKAGES += vold fsck.exfat mkfs.exfat
