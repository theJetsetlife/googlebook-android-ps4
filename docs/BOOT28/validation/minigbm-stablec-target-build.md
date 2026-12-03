# Minigbm Stable-C target build evidence

The pinned Android 17 source manifest now includes eight projects retrieved to
resolve missing Soong declarations or product sources: `packages/modules/Wifi`,
`frameworks/opt/car/services`, `external/okhttp`, `external/apache-xml`,
`packages/modules/StatsD`, `system/usb`,
`system/connectivity/wificond`, `packages/modules/Nfc`, and
`packages/modules/Telephony`. Their exact revisions are recorded in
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
that initial global bootstrap error. Without `ALLOW_MISSING_DEPENDENCIES`,
bootstrap next fails on the `nfc_service_fuzzer` binding: synced
`packages/modules/Nfc` and `hardware/interfaces/nfc` contain no module with
that name. No local exemption or placeholder fuzzer was added.

With `ALLOW_MISSING_DEPENDENCIES=true`, Soong proceeds past that missing
fuzzer but reports API-surface errors in the exact pinned Android 17 source:
`wifi-service-pre-jarjar` (system-server API) depends on
`telephony_flags_core_java_exported_lib` (private API), and Telephony's
`framework-telecom-pre-jarjar` (module API) depends on three private-API
aconfig libraries. Adding the pinned `packages/modules/Telephony` source did
not clear those mismatches. Do not treat the successful direct target actions
as product-graph validation. No complete product image was assembled.
