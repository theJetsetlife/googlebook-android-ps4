# Historical BOOT28 Soong build graph check: source read failure

Date observed: 2026-12-02

This records a read I/O error observed in the earlier source checkout; it does
not diagnose a physical drive failure. It is superseded by the successful
targeted build on the active project-HDD checkout recorded in
[`HANDOFF.md`](BOOT28/HANDOFF.md), and is not the current build blocker.

## Result

The Android 17 product environment was initialized from the existing checkout
and the requested Soong graph check was started with six jobs:

```fish
set -gx OUT_DIR "$HOME/GB01/aosp-out"
bash -c 'source build/envsetup.sh && lunch aosp_cf_x86_64_pc-cp2a-userdebug && m -j6 nothing'
```

Equivalent Bash command:

```bash
export OUT_DIR="$HOME/GB01/aosp-out"
bash -c 'source build/envsetup.sh && lunch aosp_cf_x86_64_pc-cp2a-userdebug && m -j6 nothing'
```

`lunch` selected the x86_64 userdebug product. `m nothing` exited with status 1
while Soong's module finder enumerated:

```text
system/software_defined_vehicle/middleware/sdv_comms/defaults
```

The reported failure was `readdirent: input/output error`. The checkout is on
an ext4 volume mounted with `errors=remount-ro`; the build output directory is
under the healthy `/home` filesystem. No filesystem repair, remount, or source
recovery operation was attempted.

## Impact

This prevents Soong from completing global module discovery. It does not show
that HWC3 source integration is invalid, and it does not establish that the
reported SDV package is a dependency of the Googlebook product. The existing
manual Android 17 HWC3 link report remains a separate link experiment, not a
Soong build or runtime result.

## Subsequent result

The active Android 17 checkout was recovered on the project HDD. Soong's graph
check and the targeted HWC3/runtime component build subsequently completed
successfully; current details and hashes are in the
[engineering handoff](BOOT28/HANDOFF.md). The original affected volume was not
repaired or used as the active source tree.

## Build truth

- Product selection: completed.
- Historical `m -j6 nothing`: failed during module discovery with an I/O error.
- Current `m nothing`: completed successfully on the recovered full checkout.
- BOOT28 HWC3 Soong module: not built by this historical command; it has since compiled successfully in the active targeted build.
- HWC3 manual link: tracked separately in `BOOT28-HWC3-LINK-REPORT.md`.
- Physical PS4 boot, desktop, graphics, and gaming: not tested.
