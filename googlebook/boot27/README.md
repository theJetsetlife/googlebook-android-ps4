# BOOT27 display compatibility candidate batch — Android 17 Ruby / API 37

This branch starts at experimental de1c6303ae4b4e8de6d487bbe969b9bc84a28928.
BOOT26's exact kernel working tree is not published there. Apply against the local
BOOT26 ACK 6.18.21 checkout, NOT the older BOOT24 snapshot. This batch is not a
compiled kernel or a completed HWC3 port.

The Android TV v0.1 project is a hardware reference ONLY. Keep Ruby, Android 17
AIDL composer3, current API 37 minigbm, Mesa 26.3.1, Jaguar emulation, and SELinux.
No Android TV HAL binaries or Android 16 userspace are included.

## Batch

- 0001: only DCE8 primary-plane formats section from upstream patch 0003.
  Non-atomic universal plane API matches Linux v6.18; confirm PS4 scanout
  programming and CRTC error handling in local source.
- 0002: limit PS4 bridge modes to 1920x1080 and 148.5 MHz.
- 0003: discard invalid firmware EDID and use fallback when EDID yields no modes.
- 0004 (opt-in): Baikal PLL fallback; needs existing amdgpu_ps4_is_baikal().
- 0005 (opt-in): bridge logs; depends on existing retry/DPCD code.

All patches preserve upstream authorship and are pinned by blob SHA in
sources.json. The full upstream series targets Linux 7.2, so conflicts are
expected. Optional patches are not enabled without explicit opt-in.

## Fish shell: stage first

```fish
git fetch origin boot27-hardware-batch
git switch boot27-hardware-batch
python3 googlebook/boot27/stage-display.py --kernel ~/android-kernel-ps4 --out ~/GB01/boot27-display-check
cat ~/GB01/boot27-display-check/report.json
```

Only when all entries are staged/already present and the combined patch
passes git apply --check, apply explicitly using a NEW output directory:

```fish
python3 googlebook/boot27/stage-display.py --kernel ~/android-kernel-ps4 --out ~/GB01/boot27-display-apply --apply --expect-report ~/GB01/boot27-display-check/report.json
```

Do not build/deploy if any conflict exists. The program never uses fuzzy patch
application, never writes the raw disk, and does not alter configuration or
userspace. A partial output patch when conflicts exist is for review only.
Confirm the current checkout is actually BOOT26; version check alone cannot
establish that.

## Android 17 follow-up, not implemented here

The real composer3 backend must retain the API 37 interface and Ruby buffer ABI.
Validate CLIENT composition and present the imported client target through
drmModeSetCrtc/drmModePageFlip, retain the displayed FB until flip completion,
handle acquire/present fences and vsync, and use stable buffer identity rather
than fd integers. Reject incompatible modifiers/layouts, don't fake fences.
Use AIDL contract and exact currently built composer source before implementing
the backend. Do not bypass framebuffer validation.

BPF JIT namespace exposure and memfd/ashmem compatibility from patch 0003
are deliberately excluded until compared with ACK Android-specific
implementation and runtime errors. Do not import Linux 7.2 global sysctl
registration into ACK without review of privilege checks and namespace lifetime.
Mesa raster patches require comparison to existing pinned Mesa 26.3.1 PS4 changes.

References:
- https://github.com/odiecay/android-tv-ps4/tree/v0.1/releases/android16/kernel/patches
- https://github.com/torvalds/linux/blob/v6.18/drivers/gpu/drm/drm_modeset_helper.c
- https://github.com/torvalds/linux/blob/v6.18/include/drm/drm_plane_helper.h
- https://source.android.com/docs/core/graphics/aidl-hwc
- https://android.googlesource.com/platform/hardware/interfaces/+/refs/heads/android17-release/graphics/composer/aidl/android/hardware/graphics/composer3/DisplayCommand.aidl

No compile or hardware validation is claimed. Retain known-good BOOT26 media.

The stager pins exact patch blobs, checkout HEAD, target-file hashes and the combined diff. Explicit application requires a matching successful dry-run report. This is a source staging gate, not a hardware test.
