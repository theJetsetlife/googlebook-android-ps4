# Build drive format readiness

This checklist records, for each top-level folder of the BOOT28 build drive, whether its contents can be recovered without the drive. The drive may be formatted only when every folder is either **restorable** (from Git or a private release) or **disposable** (rebuildable, superseded or diagnostic only), and the operator has reviewed the folders marked **not uploaded**.

Private releases on this repository:

| Release | Lock | Contents |
|---|---|---|
| `boot28-ruby-base-candidate016-2026-12-05` | [`ruby-image-bundle-candidate016-2026-12-05.json`](ruby-image-bundle-candidate016-2026-12-05.json) | Ruby base images |
| `boot28-cleanroom-inputs-candidate024q-virgl-010-2026-12-07` | [`cleanroom-input-bundle-candidate024q-virgl-010-2026-12-07.json`](cleanroom-input-bundle-candidate024q-virgl-010-2026-12-07.json) | The 20 derived inputs of candidate024q-virgl-010; QEMU firmware; QEMU kernel `.config` and build log; preserved working-desktop evidence |
| `boot28-cleanroom-android-ps4-extras-2026-12-07` | [`cleanroom-android-ps4-extras-2026-12-07.json`](cleanroom-android-ps4-extras-2026-12-07.json) | `device/sony/ps4` scaffold snapshots; Android build files from the `linux-psx` checkout |

With these releases, `scripts/inventory-boot28-cleanroom.py` reports all 31 inputs of `candidate024q-virgl-010` as covered. [`CLEANROOM-BUILD.md`](CLEANROOM-BUILD.md) describes the restore.

## Restore verification, 7 December 2026

A build root was restored into an empty folder from the GitHub releases alone with `scripts/restore-boot28-cleanroom.py`:

- the 12 Ruby images verified;
- all 100 input-bundle entries were restored, with every chunk and file checked by SHA-256;
- `scripts/inventory-boot28-cleanroom.py` against the restored root, with full hashing, found 31 of 31 recipe inputs present and no mismatches.

The images were not rebuilt from the restored root; the operator chose verification only.

## Folders

| Folder | Status | Recovery |
|---|---|---|
| `aosp-source/android17-full` | disposable | The working AOSP tree. It matches the pinned manifest (1,087 projects) with patches 0001–0017 and `device/sony/ps4`; recreate it with `scripts/bootstrap-boot28-cleanroom.py`. |
| `projects/android/gb01/aosp-out` | disposable | Soong output of that tree; rebuild. The inputs taken from it (libhwui) are uploaded. |
| `cleanroom-bundles/` | restorable | All three bundles are uploaded and verified by asset name and size. |
| `preserved/desktop-working-candidate024q-virgl-010-2026-12-07` | restorable | In the cleanroom input release. |
| `candidates/` (inputs of 010) | restorable | Candidate 022 system image, Candidate 023 disk, VirGL libraries and QEMU initramfs are in the input release. |
| `candidates/` (all other runs) | disposable | Historical candidates and probe runs. Their results are recorded in `HANDOFF.md` and `reports/`. |
| `inputs/` | restorable / disposable | BoringSSL, zlib and libhwui `f991911f` are uploaded. The older libhwui variants (`79e22fca`, `bf2c51f3`) and `ruby-system-apex-c022` are superseded. |
| `kernel/boot28-qemu-android-base-rust-20261206-005` | restorable | bzImage and build log are in the input release; `.config` is also committed under `googlebook/kernel-config/`. Other kernel builds are superseded. |
| `qemu/source-11.1.3-osxsave` | restorable | Binary and `pc-bios` are uploaded. The source is pinned by `qemu/qemu-11.1.3-osxsave.{json,patch}`. |
| `qemu/` (run folders), `qemu-candidate011-*` | disposable | Historical probe runs. |
| `tools/fec-host` | restorable | `fec` is in the input release. |
| `tools/isa-audit-*`, `cache/`, `analysis/`, `work/` | disposable | Caches and intermediate extracts. |
| `builds/mesa-api37` | disposable | Mesa/minigbm build tree. Its VirGL outputs are uploaded; `scripts/build-boot28-mesa-api37.sh` rebuilds them. |
| `toolchains/android-ndk-r30*` | disposable | Published by Google; download again. |
| `reports/` | disposable | Per-candidate run evidence; summaries are in `docs/BOOT28/reports/` and `HANDOFF.md`. |
| `archives/git` | disposable | Old Git bundles of this repository; GitHub holds the history. |
| `archives/aosp-ps4-product-backups-2026-12-04`, `archives/nvme-cleanup-2026-12-04`, `archives/source-parity-2026-12-04` | disposable | Superseded product backups and audit captures. |
| `projects/ps4/graphics/gpu-batch-assets` | restorable | Committed under `googlebook/patches/ps4-gpu-batch/`. |
| `projects/ps4/testkit/ring0-package` | restorable | Committed under `googlebook/escape-velocity-test1/`. |
| `projects/ps4/builds/ps4build/linux-psx` | restorable | An upstream checkout with no local commits; its three untracked Android files are in the extras release. The rest of `builds/ps4build` is build output. |
| `projects/ps4/sdk`, `firmware`, `misc`, `udat99999`, `linux`, `hardware`, `eidos`, `lakka`, `kernel` | **not uploaded** | Not Android-on-PS4 material, or proprietary/console-specific (Sony SDK, update PUPs, SAMU flash dump). The operator chose to keep these out of the releases. Back them up elsewhere before formatting if they are still wanted. |

## Not on the build drive

The development signing keys (AVB, APEX) and the ADB key are kept off the build drive and outside Git and the releases. Formatting the drive does not affect them; back them up separately.
