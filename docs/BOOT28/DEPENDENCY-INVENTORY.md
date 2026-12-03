# BOOT28 target dependency inventory

Updated 2026-12-02. The operator resumed the BOOT28 goal. This inventory uses the retained Android 17 `aosp_cf_x86_64_pc-cp2a-userdebug` configuration with `TARGET_ARCH_VARIANT=jaguar` and `ALLOW_MISSING_DEPENDENCIES=true`. It queries the generated Ninja target closure without compiling or executing any build action. The generated graph was rebuilt in an isolated copy-on-write source/output workspace on healthy NVMe storage. The original clean checkout and cached output were left intact.

The selected six-target closure contained 10,778 actions and 13 distinct Soong missing-dependency diagnostics. Per-target queries show the following:

| Target | Actions | Missing providers |
| --- | ---: | --- |
| `com.android.runtime` | 7,976 | `libpng`, `libnative_bridge_support_accessor_headers`, `libnative_bridge_guest_state_accessor`, `dlmalloc`, `libcpu_features`, `libartpalette-system`, `libmemunreachable`, `libpcre2`, `libzopfli`, `apksig`, `bouncycastle-unbundled`, `bouncycastle-bcpkix-unbundled` |
| `android.hardware.composer.hwc3-service.drm` | 2,770 | None |
| `android.hardware.graphics.allocator-service.minigbm` | 3 | `libdmabufheap` |
| `android.hardware.graphics.mapper@4.0-impl.minigbm` | 1,283 | `libdmabufheap`, `libpcre2` |
| `gralloc.minigbm` | 3 | `libdmabufheap` |
| `android.hardware.security.keymint-service.nonsecure` | 2,650 | `libpcre2` |

The action counts overlap across targets and must not be added. Three-action closures are Soong error actions; they do not show that those binaries were otherwise ready to compile. HWC3's graph is dependency clean and its existing compiled binary remains the stronger build evidence. The software KeyMint target is only one selected security HAL; this report does not establish all security HALs or runtime service registration.

The [initial combined report](validation/target-dependency-inventory.json) and [per-target runtime report](validation/target-deps-runtime.json) record the exact Ninja queries. The reproducer is [boot28-target-graph-inventory.py](../../scripts/boot28-target-graph-inventory.py). It parses Soong error actions from `ninja -t commands`, which traverses the requested closure even for cached outputs. It does not classify absent output files as missing source dependencies. The graph was regenerated after the later retrieval of `jni_headers`, `libcap`, `libvixld`, and `liblz4`; those providers no longer appear in the selected closures.

The project manifest identifies individual AOSP projects for the remaining provider names. Clean committed copies of `external/libpng`, `external/cpu_features`, `external/dlmalloc`, `external/pcre`, `external/zopfli`, `external/bouncycastle`, and `frameworks/libs/native_bridge_support` were available in the healthy local `aosp17-healthy` checkout. `system/memory/libdmabufheap` was available in the healthy BOOT28 source snapshot. Their exact commit IDs and destination are in the [local recovery report](validation/local-aosp-project-recovery.json). They were archived into the isolated source copy; no full AOSP sync was performed.

A targeted Repo sync of only these missing projects failed because `android.googlesource.com` did not resolve in the current command environment. No older or unrelated fork was substituted.

After the eight local recoveries, Soong regenerated the graph successfully. The [second combined report](validation/target-dependency-inventory-after-local-recovery.json) has 11,400 actions and four missing-dependency diagnostics. [Per-target reports](validation/target-deps-runtime-after-local-recovery.json) show that all four are in `com.android.runtime`: `libincfs-utils`, `libartpalette-system`, `libmemunreachable`, and `apksig`. HWC3, the three selected Minigbm targets, and software KeyMint have no missing-provider actions in the refreshed graph. A Ninja dry run for the Minigbm and KeyMint targets succeeded and scheduled 853 actions; the targeted compilation is underway.

The four corresponding project working directories were absent, but their exact `aosp/android17-release` commit objects were present in the healthy local Repo store. `system/incremental_delivery`, `system/libartpalette`, `system/memory/libmemunreachable`, and `tools/apksig` were archived into a separate staging directory, then added to the isolated source copy after the Minigbm/KeyMint build completed. The commit IDs are in the [remaining project recovery report](validation/remaining-aosp-project-recovery.json).

The next graph exposed three missing file inputs: the JDK 8 `jce.jar` and `rt.jar` used by host Java tools, and compiler-rt's `cfi_blocklist.txt`. Their exact files were extracted from the healthy local `aosp/android17-release` Repo objects; hashes and source commits are in the [input recovery report](validation/final-aosp-input-recovery.json). The final [target closure report](validation/target-dependency-inventory-final.json) contains 11,568 actions and **zero missing-dependency diagnostics** across all six selected targets. A Ninja dry run for runtime plus Minigbm scheduled 3,688 actions without a missing input error. That targeted build is underway. Zero graph diagnostics does not prove compilation will pass.

The initial focused Minigbm and software KeyMint build completed all 853 actions. The generic Minigbm flags omitted `DRV_AMDGPU`, which excludes the AMDGPU backend from the compiled backend list despite `amdgpu.c` appearing in the source filegroup. The [BOOT28 Minigbm patch](../../patches/aosp17/0005-minigbm-amdgpu-backend.patch) enables that backend in the isolated source copy. The regenerated `amdgpu.c` compile command includes both `-DDRV_AMDGPU` and `-march=btver2`. The patched binaries are being rebuilt in the runtime plus Minigbm batch; no PS4 GPU result is claimed.

The graph scan does not validate ELF ABI, Jaguar instruction compatibility, AVB trust, APEX signing, Android boot, PS4 hardware, or graphics performance. The separate signed `vbmeta_a` vendor digest mismatch remains a boot gate.
