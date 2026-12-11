# BOOT28 PS4 Android product scaffold

This tree establishes a separate AOSP product identity for the PS4 while
keeping the existing `aosp_cf_x86_64_pc` target available as an independent
compile and virtualization reference. The PS4 product passed Soong graph
generation and `m -j6 nothing`; a later targeted build compiled selected PS4
components. This is not a complete or boot-tested PS4 product image.

## Implemented in this scaffold

- Registers `gb01_ps4-cp2a-userdebug` with AOSP product discovery. The
  `cp2a` release identifier follows Android 17's product-release-variant lunch
  format.
- Passed `lunch gb01_ps4-cp2a-userdebug` and `m -j6 nothing` on 4 December
  2026. Soong and Make/Kati generated their product graphs with exit status 0;
  see the [product graph report](../../../docs/BOOT28/reports/product-graph-2026-12-04.json).
- Uses x86_64, the Jaguar architecture variant, and generic CPU runtime
  dispatch. The existing PS4 ACK kernel and loader remain external inputs.
- Identifies the retail product as Sony PlayStation 4 (`PS4`) while keeping
  Android's internal `PRODUCT_DEVICE` and board-platform selectors lowercase
  (`ps4`). Uses the generic Bionic and ART CPU variants so the image does not
  advertise Panther Lake instructions on Jaguar. The product is configured for
  a 64-bit-only app ABI.
- Enables Android's ARM64 native bridge for `arm64-v8a` applications using the
  donor's Berberis `libndk_translation.so`, ARM64 binfmt handlers, and guest
  runtime. Candidate assembly now checks the selected properties, ELF machine
  types, exported `NativeBridgeItf`, and handler paths. A small operator-run
  smoke test was reported on a physical PS4; Android app/JNI compatibility,
  Houdini behavior, game compatibility, and sustained stability have not been
  established and remain G03/G04 acceptance items.
- Records the Ruby-observed Android API 37 and dynamic-partition mode.
- Provides the two direct PS4 partition mappings supported by the local
  layout: `GBVENDOR` as EROFS at `/vendor` and `GBRUNCH` as ext4 at `/oem`.
- Selects AOSP HWC3 with the PS4 legacy KMS backend, Minigbm's AIDL allocator
  and stable-C mapper, and `logpersist.start` with bounded rotation and all log
  buffers. HWC3 overlays are disabled and linear scanout is selected.
- On 8 December, the targeted Android 17 HWC3 service build compiled a fallback
  from legacy KMS page-flip `EINVAL` to synchronous `drmModeSetCrtc`. REA/Ghidra
  inspection confirmed the recovery path is present in that executable. The
  updated service and PS4/Jaguar vendor properties are now packed into a
  GBVENDOR EROFS candidate; its uid/gid, mode, timestamp and SELinux metadata
  roundtrip passed. The image is not yet written to the HDD or retested on PS4.
- Provides a development-only SELinux permissive boot-argument fragment and a
  minimal `GBLOG` mount action based on the existing staged integration.
- Stages a local Android-format ADB public key through `PRODUCT_ADB_KEYS`; the
  `adb_keys` module compiled and its product-partition output matches the staged
  source. The userdebug product requests authenticated TCP ADB on port 5555.
  Its PS4 vendor init rule explicitly requests `tcp:5555`, avoiding AOSP adbd's
  VSOCK fallback used by QEMU. Native network reachability still needs hardware
  boot evidence.
- Provides an empty VINTF device manifest with the observed Ruby target level.
  It makes no HAL claims.
- Provides a hash-checked local Ruby configuration-input manifest. Signing keys
  stay local. The original Ruby base disk and partition images are distributed
  separately as versioned assets of the private GitHub release, outside normal
  Git commits.

## Not yet established

- The PS4 hardware test has reached Android Setup. Boot animation, active HDMI
  picture and network ADB have been observed, but setup has ANR'd and display
  stability remains under test. Stable setup completion and desktop readiness
  are not established.
- Kati warned that OTA VINTF kernel requirements are enabled while this product
  supplies its kernel externally. Define verified prebuilt-kernel metadata or
  resolve the OTA requirement before image/package assembly.
- The fstab is not selected by a first-stage init/ramdisk configuration. System,
  product, system_ext, userdata and metadata entries are omitted until their
  exact filesystems, extents, slot behavior and AVB descriptors are verified.
- `GBLOG` mounting and SELinux behavior are not tested. `logpersist.start` is
  sourced from AOSP and configured here, but its operation has not been tested
  on the PS4 candidate.
- Offline image inspection confirms `ro.debuggable=1`, `ro.secure=1`, the
  authenticated product ADB key and the TCP/5555 property. Hardware tests have
  observed network ADB, but its availability and complete boot stability still
  need confirmation across startup.
- Audio, networking, USB, KeyMint, Gatekeeper, SharedSecret, SecureClock, and
  Weaver integration remains pending. HWC3 and Minigbm are selected with their
  upstream module-provided init and VINTF fragments; runtime registration and
  policy compatibility remain unverified.
- The 8 December HWC3 service build was a targeted component build, not a full
  product image build. Its verified GBVENDOR candidate has not yet replaced the
  current partition on the external HDD.
- This product scaffold does not itself stage Ruby system/app/library payloads,
  firmware, or signing keys. The required Googlebook/Ruby base disk and source
  partitions are included in the private release bundle described below. The
  optional `vendor/gb01/ruby/ruby.mk` hook has no implementation until its
  inputs and ABI are reviewed.
- The final QEMU-to-PS4 runtime mapping and evidence are recorded in the
  [runtime crosswalk](../../../docs/BOOT28/ps4-qemu-runtime-crosswalk.md).

## Local Ruby source inputs

`local-imports.example.json` is the tracked template. The command below creates
the ignored `local-imports.json` and calculates hashes for the vendor identity,
source fstab and VINTF reference files. Set `BOOT28_RUBY_IMPORT_ROOT` to the
local directory containing `vendor-extracted/` first:

```fish
set -gx BOOT28_RUBY_IMPORT_ROOT $HOME/GB01
python3 scripts/stage-boot28-ps4-product.py --write-local-manifest
```

```bash
export BOOT28_RUBY_IMPORT_ROOT="$HOME/GB01"
python3 scripts/stage-boot28-ps4-product.py --write-local-manifest
```

Manifest generation refuses to overwrite an existing local manifest. It hashes
only the required configuration files; it does not copy them or the donor image
into AOSP. The `imports` list must remain empty until each proposed binary or
configuration file has a documented compatibility decision.

The complete Googlebook/Ruby raw disk, system/product/vendor/boot partition
images, and physical GBVENDOR image are required separately from this three-file
reference manifest. Their actual bytes are included in the private GitHub
release bundle documented in
[`docs/BOOT28/CLEANROOM-BUILD.md`](../../../docs/BOOT28/CLEANROOM-BUILD.md).
Restore and verify that bundle before image-candidate assembly; do not treat an
empty `imports` list as permission to omit the base images.

## Stage into AOSP after validation

The staging script requires a Repo checkout with the Android build tree and
Cuttlefish reference product, validates the local input manifest, and refuses
to replace a different existing `device/sony/ps4` directory. Supply the local
Android-format public key from `adbkey.pub`; the script installs only that
public key as `device/sony/ps4/adb_keys`, which AOSP places at
`/product/etc/security/adb_keys` for `userdebug`. The matching private key stays
on the host. Neither key is committed. `--apply` is the only mode that writes
to AOSP:

```fish
set -gx AOSP_ROOT /path/to/android17-full
python3 scripts/stage-boot28-ps4-product.py --aosp-root $AOSP_ROOT --adb-public-key $HOME/.android/adbkey.pub
python3 scripts/stage-boot28-ps4-product.py --aosp-root $AOSP_ROOT --adb-public-key $HOME/.android/adbkey.pub --apply
```

```bash
export AOSP_ROOT=/path/to/android17-full
python3 scripts/stage-boot28-ps4-product.py --aosp-root "$AOSP_ROOT" --adb-public-key "$HOME/.android/adbkey.pub"
python3 scripts/stage-boot28-ps4-product.py --aosp-root "$AOSP_ROOT" --adb-public-key "$HOME/.android/adbkey.pub" --apply
```

The first command performs checks and prints the plan. The second stages the
product makefiles, board settings, fstab/init/VINTF source, boot-argument
fragment, and supplied public ADB key. It does not stage proprietary assets,
README files, or other documentation, and it does not alter Cuttlefish files.
The ADB key is excluded from the Git tree and is never copied from the host's
private-key file. The product graph is available for module discovery and
targeted compilation; graph success does not establish ADB authentication until
the resulting image is booted and the host key is accepted.

Set `AOSP_ROOT` to the existing Android 17 Repo checkout. The script checks
for the build system and independent Cuttlefish PC reference before it accepts
the workspace.

To upgrade a recognized earlier scaffold, first use
`--replace-managed-scaffold` without `--apply` to check the exact prior tree.
Then repeat with both `--replace-managed-scaffold` and `--apply`. Backups are
stored under `.boot28-local-backups/` at the AOSP root, outside Android product
discovery. The staging tool recognizes and relocates its earlier sibling
backup from `device/sony/ps4.boot28-pre-adbkeys`; it refuses to move an
unrecognized tree or overwrite an existing backup.
