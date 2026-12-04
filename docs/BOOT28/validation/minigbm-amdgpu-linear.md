# Minigbm AMDGPU linear backend validation

## Change

`patches/aosp17/0005-minigbm-amdgpu-linear-backend.patch` registers Minigbm's
existing dumb-buffer backend under DRM driver name `amdgpu` when the Android
generic target is built without `DRV_AMDGPU`. Its allocations use the existing
linear format combinations and DRM dumb-buffer ioctls. Android 17's Minigbm
generic source list does not build the `dri.c` RadeonSI path; enabling the
legacy `amdgpu.c` backend would depend on a DRI interface that does not match
the staged Mesa headers. The linear path keeps Android buffer allocation and
DRM scanout sharing available without claiming tiled GPU allocations.

The source base is `external/minigbm` commit
`ce79bbee67b3e2ea7abb110e1415e9ceceaa6471` from the pinned Android 17
checkout.

## Android target build

The pinned Android 17 `external/minigbm` source was patched in the isolated
checkout and the Minigbm allocator, mapper, and gralloc targets completed all
42 Ninja actions in
`/home/majorxghost/BOOT28-work/BOOT28/reports/minigbm-linear-build.log`.
The Jaguar compile command includes `-march=btver2`.

Built product artifact SHA-256 values:

| Artifact | SHA-256 |
|---|---|
| `vendor/lib64/libminigbm_gralloc.so` | `a1de6e21186c2921b9b3f02b5c27edbbe8c122a3c8f1aceb51ee2b29e1747e35` |
| `vendor/lib64/hw/android.hardware.graphics.mapper@4.0-impl.minigbm.so` | `e94b6d7a376fb5cc9bec12e61c79435cb9e3b0f6ef4f23762b7bb94ee5a7a6f3` |
| `vendor/bin/hw/android.hardware.graphics.allocator-service.minigbm` | `453b25a775072ef8c93cbbededcd2063a6a55d144015aa2d24836fbf6588061f` |

## Host allocation and sharing smoke test

The same Minigbm source was built as a host `libgbm.so.1`, then a small
`-march=btver2` client allocated a 1920x1080 XRGB8888 buffer on `/dev/dri/card1`,
mapped and filled it, exported it as a PRIME fd, imported it into a second
Minigbm device instance, and checked the imported stride and contents.

Result:

```text
device=/dev/dri/card1 format=XRGB8888 size=1920x1080 stride=7680 modifier=0x0000000000000000 prime_fd=4
prime_import=pass import_stride=7680 mapped_bytes=8294400 content=pass
```

The same Minigbm allocation was also imported into Mesa through
`EGL_EXT_image_dma_buf_import`, attached to an FBO, cleared red by RadeonSI,
and mapped again through Minigbm. The sampled XRGB8888 pixel matched the GPU
clear:

```text
renderer=AMD Radeon Graphics (radeonsi, renoir, ACO, DRM 3.64, 7.3.6-3-cachyos) format=XRGB8888 size=1920x1080 stride=7680 pixel=0000ff00 result=pass
```

The smoke-test client is in `tests/minigbm/amdgpu-linear-prime-smoke.c`. On a
Linux host with Clang, `pkg-config`, libdrm development files, and permission
to open an AMDGPU DRM primary node, repeat the source build and test from Fish:

```fish
set -gx AOSP "$HOME/BOOT28/aosp-source/android17-full"
set -gx PROJECT (git rev-parse --show-toplevel)
set -gx OUT "$HOME/BOOT28/host-build/minigbm-amdgpu"
mkdir -p "$OUT"
make -C "$AOSP/external/minigbm" OUT="$OUT" MODE=dbg PKG_CONFIG=pkg-config -j6 all
ln -sf libminigbm.so.1.0.0 "$OUT/libgbm.so.1"
clang -march=btver2 -Wall -Wextra -Werror -I "$AOSP/external/minigbm" "$PROJECT/tests/minigbm/amdgpu-linear-prime-smoke.c" -L "$OUT" -Wl,-rpath,"$OUT" -lgbm -o "$OUT/amdgpu-linear-prime-smoke"
"$OUT/amdgpu-linear-prime-smoke" /dev/dri/card1
```

Equivalent Bash setup and commands:

```bash
export AOSP="$HOME/BOOT28/aosp-source/android17-full"
export PROJECT="$(git rev-parse --show-toplevel)"
export OUT="$HOME/BOOT28/host-build/minigbm-amdgpu"
mkdir -p "$OUT"
make -C "$AOSP/external/minigbm" OUT="$OUT" MODE=dbg PKG_CONFIG=pkg-config -j6 all
ln -sf libminigbm.so.1.0.0 "$OUT/libgbm.so.1"
clang -march=btver2 -Wall -Wextra -Werror -I "$AOSP/external/minigbm" "$PROJECT/tests/minigbm/amdgpu-linear-prime-smoke.c" -L "$OUT" -Wl,-rpath,"$OUT" -lgbm -o "$OUT/amdgpu-linear-prime-smoke"
"$OUT/amdgpu-linear-prime-smoke" /dev/dri/card1
```

After building `libgbm.so.1` above, reproduce the EGL interop check with the
client in `tests/minigbm/amdgpu-egl-dmabuf-smoke.c`. In Fish:

```fish
clang -Wall -Wextra -Werror -I /usr/include/libdrm -I "$AOSP/external/minigbm" "$PROJECT/tests/minigbm/amdgpu-egl-dmabuf-smoke.c" -L "$OUT" -Wl,-rpath,"$OUT" -lgbm -lEGL -lGLESv2 -ldrm -o "$OUT/amdgpu-egl-dmabuf-smoke"
set -lx EGL_PLATFORM surfaceless
"$OUT/amdgpu-egl-dmabuf-smoke" /dev/dri/card1
```

In Bash, pass the environment value to the test process:

```bash
clang -Wall -Wextra -Werror -I /usr/include/libdrm -I "$AOSP/external/minigbm" "$PROJECT/tests/minigbm/amdgpu-egl-dmabuf-smoke.c" -L "$OUT" -Wl,-rpath,"$OUT" -lgbm -lEGL -lGLESv2 -ldrm -o "$OUT/amdgpu-egl-dmabuf-smoke"
EGL_PLATFORM=surfaceless "$OUT/amdgpu-egl-dmabuf-smoke" /dev/dri/card1
```

The generated client's dynamic linker resolves `libgbm.so.1` from `OUT`; it
must not accidentally resolve the host Mesa GBM library.

The host device was AMD PCI `1002:1636`, handled by the host AMDGPU driver. It
is not PS4 Liverpool hardware. This verifies linear Minigbm allocation,
CPU mapping, PRIME export/import and shared contents on an AMDGPU device. The
follow-up EGL test verifies Mesa 26.3.1 RadeonSI can render into that imported
linear buffer and expose the result to Minigbm's CPU mapping. Neither test
verifies the Android AIDL service/mapper in a booted Android system, DRM
framebuffer creation, HWC3 presentation, physical HDMI scanout, PS4 driver
behavior, RADV, or frame rate.

## Current conclusion

The build and host buffer-sharing path work. The Android service stack and
PS4 display path remain unverified. Keep this as the linear compatibility
backend while validating it on the PS4; do not describe it as proof of
hardware-accelerated 3D or as a replacement for Mesa's own rendering
allocations.
