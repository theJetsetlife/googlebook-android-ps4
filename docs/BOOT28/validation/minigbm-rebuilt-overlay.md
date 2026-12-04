# Regenerated Minigbm vendor candidate

The preserved HWC3 vendor overlay was copied to
`/home/majorxghost/BOOT28-work/android17-generated/candidate-vendor-overlay-minigbm-rebuilt`.
The original overlay, the tiled Mesa GBM candidate, and the validated linear
snapshot were left intact. The new copy replaces five graphics artifacts with
outputs from the regenerated Android 17 Jaguar graph:

- `libminigbm_gralloc.so`, including compiled `dri_gbm.c` and `amdgpu.c`.
- `libminigbm_gralloc4_utils.so`.
- Stable-C `mapper.minigbm.so`.
- Legacy `gralloc.minigbm.so`.
- `android.hardware.graphics.allocator-service.minigbm`.

The overlay retains Mesa 26.3.1's `libgbm_mesa.so`. Its SONAME and the GBM
symbols used by `dri_gbm.c` match. The vendor default and `sphal` namespaces
search `/vendor/${LIB}` and permit vendor paths, so the candidate's
`/vendor/lib64/libgbm_mesa.so` location supports the `dlopen` lookup. This is
static linker-path evidence; Android runtime `dlopen` is not yet tested.

The candidate keeps `debug.minigbm.amdgpu.linear_only=true`. The GBM allocator
was compiled, but the candidate will use the linear allocator by default while
PS4 GFX7 layout and legacy KMS behavior remain unvalidated. This avoids forcing
tiling on Liverpool/Gladius.

The rebuilt allocator service depends on both Minigbm shared libraries, and the
Stable-C mapper and legacy gralloc module depend on the rebuilt
`libminigbm_gralloc.so`. A static `DT_NEEDED` inventory found every dependency
in the candidate vendor overlay/base, retained Ruby system partitions, or
active APEX contents. The existing base `allocator.rc`, allocator VINTF
manifest, and mapper VINTF manifest were retained byte-for-byte. The base
allocator executable path resolves to `hal_graphics_allocator_default_exec`
in the pinned vendor file contexts; the packed tar also carries that SELinux
label in its PAX metadata.

The vendor candidate was packed at
`/home/majorxghost/BOOT28-work/BOOT28/reports/vendor-minigbm-rebuilt.tar`.
SHA-256: `869b32802ffc75fd0f6d622493f08a8f177da5a4de7401f9adf0c404805e6255`.
The packer's archive metadata and rebuilt artifact hashes were inspected. A
full extract-and-xattr verification could not run because this workspace does
not permit setting `security.selinux` xattrs as the current user. The packed
archive's label metadata was verified directly instead.

This is an unsigned vendor candidate, not a bootable or AVB-verified image. It
has not been booted on Android or PS4, and no physical storage was written.
Detailed paths, hashes, and verification scope are in the adjacent JSON file.

## Reproduction

These commands are POSIX-shell compatible and can be run from Bash, Fish, or
another POSIX shell with the same inputs used to create the staged candidate:

```bash
python3 /home/majorxghost/BOOT28-work/boot28-publish-current/scripts/stage-minigbm-vendor-candidate.py --source-overlay /home/majorxghost/BOOT28-work/android17-generated/candidate-vendor-overlay --build-vendor /home/majorxghost/BOOT28-work/aosp-graph-isolated/out/target/product/vsoc_x86_64_only/vendor --base-vendor-data /home/majorxghost/BOOT28-work/BOOT28/vendor-base-data --output /home/majorxghost/BOOT28-work/android17-generated/candidate-vendor-overlay-minigbm-rebuilt
python3 /home/majorxghost/BOOT28-work/BOOT28/source/pack-vendor.py /home/majorxghost/BOOT28-work/BOOT28/vendor-base-data /home/majorxghost/BOOT28-work/BOOT28/verify-base /home/majorxghost/BOOT28-work/android17-generated/candidate-vendor-overlay-minigbm-rebuilt /home/majorxghost/BOOT28-work/BOOT28/reports/vendor-minigbm-rebuilt.tar
```
