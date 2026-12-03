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

The four corresponding project working directories were absent, but their exact `aosp/android17-release` commit objects were present in the healthy local Repo store. `system/incremental_delivery`, `system/libartpalette`, `system/memory/libmemunreachable`, and `tools/apksig` have been archived into a separate staging directory. The commit IDs and staging paths are in the [remaining project recovery report](validation/remaining-aosp-project-recovery.json). They have not yet been added to the active isolated source copy while the targeted Minigbm/KeyMint build runs. Once that build ends, add them, refresh the module list and Soong graph, and repeat the bounded runtime closure query before compilation.

The graph scan does not validate ELF ABI, Jaguar instruction compatibility, AVB trust, APEX signing, Android boot, PS4 hardware, or graphics performance. The separate signed `vbmeta_a` vendor digest mismatch remains a boot gate.
