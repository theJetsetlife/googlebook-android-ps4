# GB01 BOOT25 — Googlebook OS on PS4: graphics and PKG inputs

Experimental Android 17 / Ruby build 16452207, ACK 6.18.21 #24, PS4 Baikal
(Liverpool). BOOT25 is a userspace milestone, not a new kernel. Do not use
the legacy openFyde installer or its STATE resize logic for this GPT image.

## Status and scope

The BOOT25 hardware run successfully mounted the replacement GBVENDOR with
SELinux enforcing. The AMD graphics allocator and DRM composer each started
once and did not exit during the captured run (~294 seconds). Mesa 26.3.1
compiled all 1,589 Ninja steps; the original Fix 4 build required a separate
Android HAL packaging correction (EGL subdirectory, RADV filename, SONAME,
and HMI export). The two minigbm consumer checks found all 49 and 22 required
symbols. This is not proof of a fully working graphics ABI or visible GPU
rendering. SurfaceFlinger aborted six times and netd exited with status 1
18 times, triggering Zygote restarts. Desktop readiness remains blocked.

The exact original build recipe is retained as build-graphics-reference.py.
The preferred build-graphics.py is portable-1.1, with the corrected
stage_graphics.py integrated. Changing script provenance intentionally
invalidates older portable cache keys; use a new workspace for that case.
The vendor-image.py used in the successful hardware test is retained,
including metadata verification, symlink mode normalization and LZ4HC
cluster/fragment/deduplication fitting.

## Host requirements

Linux x86-64, Python 3.11+ (with venv), GCC/G++, git, curl, ninja, pkg-config,
binutils, patch, unzip, tar, xz, flex, bison, Bash, standard coreutils,
patchelf, util-linux (sfdisk, blkid, mount, loop), erofs-utils, e2fsprogs.
The host must be able to preserve Android security.selinux xattrs. Build
graphics as the normal user; offline filesystem mounting requires sudo.
Keep sufficient free space for a raw image copy, source trees and build
outputs. Use paths without whitespace, quotes or backslashes.

## Reproduce the graphics stack and stage an offline PKG seed

Use the original, locally assembled **stock** GBRUNCH RAW image, not a disk
device, an already patched image, or an official recovery ZIP directly.
See ../sources.json and ../prepare.py for the recovery and source locks.
GBRUNCH assembly must retain its normal partition layout and UUIDs.
Google recovery data, vendor binaries, firmware and user data are not
distributed in this repository. Obtain them locally from authorized sources.

From the repository checkout, set up the variables in Fish or Bash using the matching example below.

```fish
set gb (pwd)/googlebook/boot25
set work ~/GB01/pkg-boot25-build
set raw ~/GB01/GB01-android.raw

sudo python3 "$gb/prepare-pkg-inputs.py" snapshot --raw "$raw" --work "$work"

python3 "$gb/build-graphics.py" --work "$work/build" --vendor "$work/vendor-build" --jobs 2 2>&1 | tee "$work/build.log"

sudo python3 "$gb/vendor-image.py" image --work "$work" --candidate "$work/build/candidate"
```

The same build and image-staging steps in Bash are:

```bash
gb="$(pwd)/googlebook/boot25"
work="$HOME/GB01/pkg-boot25-build"
raw="$HOME/GB01/GB01-android.raw"

sudo python3 "$gb/prepare-pkg-inputs.py" snapshot --raw "$raw" --work "$work"
python3 "$gb/build-graphics.py" --work "$work/build" --vendor "$work/vendor-build" --jobs 2 2>&1 | tee "$work/build.log"
sudo python3 "$gb/vendor-image.py" image --work "$work" --candidate "$work/build/candidate"
```

Snapshot creates separate stock metadata-preserving and readable build trees.
The graphics builder acquires its sources without requiring another local
repository checkout. It preserves the PS4 GPU/vertex-fetch patches, builds
against Bionic with Jaguar-safe flags, and validates the staged ELF files.
Image preparation tries 64 KiB, 256 KiB and 1 MiB LZ4HC clusters with
deduplication/fragments and checks the partition capacity; no truncation.

To reuse the completed legacy compilation without rebuilding:

```sh
python3 "$gb/stage_graphics.py" --minigbm /path/to/minigbm-build/out --mesa /path/to/mesa-install/vendor --vendor "$work/vendor-build" --out "$work/build/candidate"
```

Only use actual matched build outputs; this path records external provenance
rather than claiming an independently reproducible source build. Do not
overwrite an existing candidate or image.

The tested boot set must come from BOOT24. Supply the **embedded configuration
from that exact bzImage**, not a generic ACK config or an unrelated current
.config. For example, using the matching kernel source checkout:

```sh
bash ~/android-kernel-ps4/scripts/extract-ikconfig ~/GB01/boot-jaguar-boot24/bzImage > ~/GB01/boot24.config

sudo python3 "$gb/prepare-pkg-inputs.py" assemble --raw "$raw" --work "$work" --boot24 ~/GB01/boot-jaguar-boot24 --kernel-config ~/GB01/boot24.config --out ~/GB01/pkg-boot25-inputs
```

This new, untested-on-full-image offline assembly path clones the input raw
image, writes only the verified GBVENDOR extent in the clone, and applies
the narrow eight-directive OEM module correction to a temporary ext4 image
before copying it back into the clone. It verifies the original vendor hash,
partition bounds, partition UUIDs, output size, readback hashes and the GPT
layout. It never writes a physical device. It is not a complete installer.

Expected output:
```text
pkg-boot25-inputs/
  googlebook.raw
  boot/
    bzImage
    initramfs.cpio.gz
    bootargs.txt
    vram.txt
    GB01.json
    SHA256SUMS
  kernel.config
  vendor-image.json
  manifest.json
```

## Validation

```sh
python3 "$gb/build-graphics.py" --self-test
python3 "$gb/stage_graphics.py" --self-test
python3 "$gb/prepare-pkg-inputs.py" self-test
```

19 portable synthetic regression checks passed, as did the staging layout,
HMI, SONAME and rejection fixtures (mock ELF tools), and offline module and
extent-copy fixtures. Full offline loop-mounted raw assembly and a clean
portable-1.1 build have not yet run. The previous Fix 4 build and vendor
image, not the newly integrated path, are the hardware-tested reference.

## Reproducibility limits and PKG release gates

- Pin sources using source-lock.json; keep the generated candidate and image
  manifests, compiler and dependency versions, archive hashes and complete
  build logs. The NDK and libdrm version URLs are pinned, but their independently
  trusted archive checksums are not yet locked. This is a repeatable recipe,
  not a bit-identical reproducible binary claim. EROFS UUIDs and timestamps
  and ext4 journal data may vary.
- Capture the exact BOOT24 ACK working source changes (including untracked
  source files), resolved configuration, compiler and firmware inventory
  with hashes, and initramfs generation recipe before claiming a
  reproducible kernel/boot build. The repository's existing Build 17
  source is not equivalent to the hardware-tested #24. Do not publish
  firmware, recovery contents or private keys.
- Capture the actual candidate manifest and EROFS report from the BOOT25
  hardware run to identify exact binary hashes. The current report is a
  source/procedure baseline, not proof of byte-identical hardware assets.
- Complete SurfaceFlinger, netd/BPF, Zygote/SystemServer and boot completion
  validation before production release. Confirm visible desktop, input,
  and graphics capability declarations independently.
- Design a separate Googlebook-specific installer/loader path for the
  Android GPT partition layout, preserving external-disk targeting and
  rollback. The existing scripts/make-pkg.sh and installer are for openFyde,
  and remain untouched. Do not package the new raw seed with that installer.
- Review upstream licenses and source/notice obligations before distributing
  Mesa, minigbm, statically linked elfutils/libdrm or other binaries; no
  proprietary inputs or compiled binaries are committed by this change.

