PRODUCT_MAKEFILES := \
    $(LOCAL_DIR)/gb01_ps4.mk

# This target is deliberately userdebug-only while the boot and service
# integration remains under development. There is no release lunch choice.
COMMON_LUNCH_CHOICES := \
    gb01_ps4-cp2a-userdebug
