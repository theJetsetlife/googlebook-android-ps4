# Minigbm AMDGPU allocation paths

There are two distinct Android Minigbm builds in the retained candidates.

The current AOSP target build has the small `amdgpu-linear` fallback patch
(`0005-minigbm-amdgpu-linear-backend.patch`). It allocates linear dumb buffers.
Its host test proved 1920×1080 PRIME export/import and RadeonSI EGL render and
readback on Renoir. It did not exercise PS4 hardware or tiled allocations.

The preserved `vendor-directory-soong-hwc3` candidate instead contains a
Mesa-GBM-backed AMDGPU Minigbm library. Its binary includes the strings
`libgbm_mesa.so` and `debug.minigbm.amdgpu.linear_only`, matching the source
design in `0006-minigbm-amdgpu-mesa-gbm-allocator.patch`: use Mesa GBM for
driver-chosen tiled buffers, retaining a linear fallback. The overlay's mapper,
allocator, `libgbm_mesa.so`, and Minigbm hashes are recorded in the adjacent
JSON evidence. This candidate remains intact.

The GBM patch applies cleanly to the pinned `external/minigbm` revision
`ce79bbee67b3e2ea7abb110e1415e9ceceaa6471` after the linear fallback patch.
However, the existing cached Ninja graph predates its `Android.bp` source and
flag changes, so a direct build through that graph did not compile `dri_gbm.c`
or prove the tiled path. Regenerating the whole Soong graph currently encounters
the documented Android 17 fuzzer/API-surface blockers. The existing candidate
is stronger integration evidence than the linear-only build, but still lacks
reproducible source-to-binary proof and PS4 runtime verification.

## Current decision

Preserve both candidates. Use the Mesa-GBM-backed candidate as the tiled
allocation design to reproduce; keep the linear build as a separately verified
fallback. Do not claim hardware acceleration on PS4 until the exact allocator,
mapper, Mesa GBM, and HWC3 stack is exercised on the console.
