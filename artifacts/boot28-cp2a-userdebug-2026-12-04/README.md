# BOOT28 Android 17 compiled runtime artifacts

This bundle contains selected open AOSP outputs from the successful PS4 product build. Some files are staged in partition candidates; others remain compiled-only pending compatibility validation. Hashes and original OUT_DIR paths are recorded in `artifact-manifest.json`; selected hashes are checked against the successful target build report during export. The bundle also includes the targeted build report and a Ninja action-journal snapshot. These are compiled artifacts, not proof of Android runtime or PS4 hardware operation.

The bundle excludes disk and partition images, Googlebook Ruby assets, firmware, userdata, ADB authorization material, and private AVB/APEX signing keys. Do not add those inputs to this directory.
