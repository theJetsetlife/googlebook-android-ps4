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

The [combined report](validation/target-dependency-inventory.json) and [per-target reports](validation/target-deps-runtime.json) record the exact Ninja queries. The reproducer is [boot28-target-graph-inventory.py](../../scripts/boot28-target-graph-inventory.py). It parses Soong error actions from `ninja -t commands`, which traverses the requested closure even for cached outputs. It does not classify absent output files as missing source dependencies. The graph was regenerated after the later retrieval of `jni_headers`, `libcap`, `libvixld`, and `liblz4`; those providers no longer appear in the selected closures.

The project manifest identifies individual AOSP projects for the remaining provider names. Clean committed copies of `external/libpng`, `external/cpu_features`, `external/dlmalloc`, `external/pcre`, `external/zopfli`, `external/bouncycastle`, and `frameworks/libs/native_bridge_support` were available in the healthy local `aosp17-healthy` checkout. `system/memory/libdmabufheap` was available in the healthy BOOT28 source snapshot. Their exact commit IDs and destination are in the [local recovery report](validation/local-aosp-project-recovery.json). They were archived into the isolated source copy; no full AOSP sync was performed.

A targeted Repo sync of only these missing projects failed because `android.googlesource.com` did not resolve in the current command environment. Three required project paths were still absent from healthy local sources at this check: `system/memory/libmemunreachable`, `system/libartpalette`, and `tools/apksig`. No older or unrelated fork was substituted. The graph regeneration after the eight local recoveries was still running when this report was written. Its result must be checked before starting compilation or narrowing the remaining provider list.

The graph scan does not validate ELF ABI, Jaguar instruction compatibility, AVB trust, APEX signing, Android boot, PS4 hardware, or graphics performance. The separate signed `vbmeta_a` vendor digest mismatch remains a boot gate.
