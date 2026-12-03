# Minigbm Stable-C target build evidence

The pinned Android 17 source manifest now includes eight projects retrieved to
resolve missing Soong declarations or product sources: `packages/modules/Wifi`,
`frameworks/opt/car/services`, `external/okhttp`, `external/apache-xml`,
`packages/modules/StatsD`, `system/usb`,
`system/connectivity/wificond`, and `packages/modules/Nfc`. Their exact revisions are recorded in
`aosp/manifests/clean-android17-release.xml`.

Using the existing generated Soong/Ninja graph for
`aosp_cf_x86_64_pc-cp2a-userdebug` with the Jaguar architecture variant, the
Stable-C mapper target completed 1459/1459 actions and the AIDL allocator
service completed 34/34 actions. Logs are retained on the build host at:

- `/home/majorxghost/BOOT28-work/BOOT28/reports/minigbm-stablec-mapper-direct-build.log`
- `/home/majorxghost/BOOT28-work/BOOT28/reports/minigbm-allocator-service-direct-build.log`

The installed outputs and SHA-256 values are recorded in
`minigbm-stablec-target-build.json`. They differ from the preserved integrated
vendor-directory candidate. That candidate remains unchanged because it also
contains the allocator init service, VINTF declarations, and SELinux metadata.
The direct module builds install binaries only; they do not prove product
packaging, service startup, device allocation, HWC3 presentation, or PS4
hardware operation.

Fetching `system/usb` supplied Android 17's `aoad` and `aoad_fuzzer`, clearing
that initial global bootstrap error. Bootstrap now stops at the next global
binding, `nfc_service_fuzzer`. The synced `packages/modules/Nfc` and
`hardware/interfaces/nfc` sources contain no module with that name, so this is
a source or binding inconsistency rather than another absent project identified
so far. No local exemption or placeholder fuzzer was added. Direct target
actions remain evidence for compilation only; no complete product image was
assembled in this step.
