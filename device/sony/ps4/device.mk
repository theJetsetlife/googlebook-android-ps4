# Common PS4 product integration. Keep the original Ruby system/vendor inputs
# local and opt them in only after their import manifest has been checked.

$(call inherit-product-if-exists, vendor/gb01/ruby/ruby.mk)

# AOSP logpersist.start provides its own init service and bounded log rotation.
# It stores logs under /data/misc/logd after /data is mounted, including the
# all-buffer log stream used to retain AVC diagnostics during development.
PRODUCT_PACKAGES += \
    logpersist.start

PRODUCT_SYSTEM_PROPERTIES += \
    persist.logd.logpersistd=logcatd \
    persist.logd.logpersistd.buffer=all \
    persist.logd.logpersistd.size=32 \
    persist.logd.logpersistd.rotate_kbytes=4096
