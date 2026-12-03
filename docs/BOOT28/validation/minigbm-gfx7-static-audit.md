# Minigbm Mesa GBM GFX7 compatibility audit

Scope: static review of patch `0006-minigbm-amdgpu-mesa-gbm-allocator.patch` in the regenerated Android 17 source tree, plus the staged candidate's linear-only property. This is a source audit, not a PS4 hardware validation.

## Findings

- **Tiling is not requested by the BOOT28 candidate by default.** Its vendor property sets `debug.minigbm.amdgpu.linear_only=true`. `dri_init()` checks this option before creating/loading the Mesa GBM device, leaving allocation on the existing linear AMDGPU path. Modifier-based creation exists only when the option is disabled and a caller supplies modifiers.
- **The Mesa GBM path does not advertise guessed modifiers.** `dri_query_modifiers()` returns false because the public GBM interface used here cannot enumerate them. The allocator therefore does not claim arbitrary Mesa modifiers to HWC/KMS. This avoids asserting that Liverpool/Gladius scanout supports a layout.
- **Layout metadata is propagated per plane.** Allocation records GBM plane count, stride, offset, modifier, and DMA-BUF size; import stores the supplied plane metadata. Mapping imports a PRIME FD with those offsets and strides, calls Mesa GBM's map/unmap API, and lets that implementation perform any required detiling/writeback. The map callback maps the complete image and returns the requested plane's stride.
- **PRIME ownership is explicit.** The Mesa GBM allocation is exported to a DMA-BUF, imported into Minigbm's DRM fd, and the temporary FD and GBM BO are closed/destroyed. Mapping creates a temporary Mesa GBM import from Minigbm's GEM handle and releases it after unmap. Kernel GEM handles retain the allocation across the original Mesa BO destruction.
- **Linear fallback remains independent.** If the Mesa GBM library/device is unavailable or linear-only is set, the established Minigbm AMDGPU dumb-buffer path remains active. The candidate's current property selects this path.

## Limits and open checks

- The source's AMD DCC plane-count handling recognizes metadata and optional retile planes, but this does not establish that the PS4 display engine or legacy KMS accepts any such modifier. No tiled modifier is enabled in the staged candidate.
- `libgbm_mesa.so` namespace lookup is supported by static Android 17 linker configuration and the candidate's `/vendor/lib64` placement. Runtime `dlopen()` from the allocator process remains untested.
- Map/unmap synchronization relies on Mesa GBM's public mapping contract. No kernel fence, cache-coherency, or display-vs-render synchronization test has run on PS4.
- The allocator obtains the exported DMA-BUF size with `lseek(fd, 0, SEEK_END)`, matching Minigbm's existing PRIME import helper. This was not exercised against PS4's kernel/exporter.
- The static audit found no justified code change that could be validated safely without a PS4 GFX7 target. Preserve the linear-only candidate until runtime modifier, legacy KMS framebuffer, PRIME lifetime, and mapping/synchronization tests pass on Liverpool/Gladius.

## Verification record

The regenerated `libminigbm_gralloc.so` compiled both `dri_gbm.c` and `amdgpu.c` with `DRV_AMDGPU` enabled and Jaguar `-march=btver2`; Stable-C mapper, legacy gralloc, and AIDL allocator were rebuilt against it. See [graph/build evidence](soong-aconfig-and-minigbm-graph.md) and [staged candidate evidence](minigbm-rebuilt-overlay.md). This audit does not claim PS4 hardware validation, successful Android runtime loading, or boot/image acceptance.
