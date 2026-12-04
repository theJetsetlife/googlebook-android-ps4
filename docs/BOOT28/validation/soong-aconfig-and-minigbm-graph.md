# Soong Aconfig and Minigbm graph recovery

## Source state

The Android 17 core revisions in the pinned partial manifest match the
`android17-release` source set. The missing graph providers were source projects
omitted from that partial manifest:

| Project | Pinned revision | Provider found |
| --- | --- | --- |
| `hardware/st/nfc` | `55055c3a3a9ba8d8664dbc3ff6eb49563d4875ca` | `nfc_service_fuzzer` in `aidl/Android.bp` |
| `system/vold` | `6d20a0078c2bcaa2499dc5d032f337bfe1182d9e` | `vold_native_service_fuzzer` |
| `external/ot-br-posix` | `03168f06007263a05c2ae3d171a959f40dc6b178` | `ot_daemon_service_fuzzer` |
| `external/junit` | `03edf7d5a0d9c3fb8d4043d029dd3099e6f0f6b0` | `junit-host`, used by `dalvik/dx/junit-tests` |

`hardware/nxp/nfc` and `hardware/samsung/nfc` were checked while locating the
NFC provider and are intentionally absent from the pinned partial manifest.

## Aconfig SDK check

`frameworks/base/AconfigFlags.bp` gives the core framework Aconfig libraries
`sdk_version: "core_platform"` through
`framework-minus-apex-aconfig-java-defaults`. This is deliberate for generated
flag code using framework internals, including the `mode: "exported"` variants.
Wifi and updatable Telecom consume those generated modules from libraries with
`system_server_current` and `module_current` APIs respectively.

Soong already intends to exempt `java_aconfig_library` dependencies from the
ordinary SDK-rank check. The old check tried to identify the Aconfig module by
`CodegenInfoProvider`, but that provider is published during build-action
generation, after this SDK check runs. The failed lookup incorrectly treated
the generated library's intentional `core_platform` API level as an API-surface
violation. Patch `0007-aconfig-java-sdk-check-type.patch` uses the module type
at the check site, retaining the existing exemption and all API validation for
other Java modules.

The active release configuration is CP2A userdebug. It sets
`release_telecom_mainline_module=true` and enables the listed CP2A aconfig
value sets. The Telecom updatable variant is therefore selected as configured;
the API errors were not caused by a mismatched Telecom release flag or source
revision.

## Graph generation limits

After restoring the targeted providers and applying the Soong fix, graph
analysis completed and the Aconfig API-surface errors were absent. A strict
global bootstrap still reports the optional host modules `google-cloud-kms`,
`awssdk-kms`, and `awssdk-url-connection-client` from `tools/apksig`. These are
outside the native graphics target closure. For the targeted graph generation
only, `ALLOW_MISSING_DEPENDENCIES=true` was supplied on the command line; it is
not saved in the product configuration. The generated graph was then used to
build the Minigbm targets directly. A normal full product build remains
unverified.

## Minigbm build evidence

The regenerated graph included patch `0006-minigbm-amdgpu-mesa-gbm-allocator.patch`.
The direct Ninja build produced these observed actions:

- `libminigbm_gralloc`: 26 actions, including `clang dri_gbm.c` and
  `clang amdgpu.c`.
- The compile commands for both files included `-DDRV_AMDGPU`,
  `-march=btver2`, and `-target x86_64-linux-android37`.
- `mapper.minigbm`: rebuilt Stable-C mapper, linked against
  `libminigbm_gralloc.so`.
- `android.hardware.graphics.allocator-service.minigbm`: rebuilt AIDL
  allocator against the same Minigbm graph.

Built vendor outputs:

| Artifact | SHA-256 |
| --- | --- |
| `libminigbm_gralloc.so` | `bd7718c4a5e427b81f69bd5318b32677e20d9cb40082db0d880ef7e6edfe664a` |
| `mapper.minigbm.so` | `b255adfaa753d265b95419f2fa12085977db0802107c75cf0c0617a1d94595d6` |
| `android.hardware.graphics.allocator-service.minigbm` | `453b25a775072ef8c93cbbededcd2063a6a55d144015aa2d24836fbf6588061f` |

The Minigbm library contains the Mesa GBM soname and the linear-only debug
property strings. The preserved vendor candidate's `libgbm_mesa.so` exports
the GBM entry points used by `dri_gbm.c`, has SONAME `libgbm_mesa.so`, and only
needs `libc.so` and `libdl.so`. It remains a separate candidate artifact; the
generated vendor overlay stages it at `/vendor/lib64/libgbm_mesa.so`. Android
17's vendor default and `sphal` namespaces search `/vendor/${LIB}` and permit
vendor library paths, so `dlopen("libgbm_mesa.so")` is allowed when this overlay
is installed. The source tree has no Mesa GBM shared-library Soong module; this
uses the preserved Mesa 26.3.1 candidate binary. Static path and ELF resolution
are supported, while runtime `dlopen` remains untested. The linear allocator
snapshot remains preserved independently.

## Reproduction

From the isolated Android source root, regenerate the graph with the temporary
missing-dependency setting, then use Ninja directly for the focused closure:

```sh
fish -lc 'cd /home/majorxghost/BOOT28-work/aosp-graph-isolated/source; bash -lc "source build/envsetup.sh && lunch aosp_cf_x86_64_pc-cp2a-userdebug && ALLOW_MISSING_DEPENDENCIES=true TARGET_ARCH_VARIANT=jaguar m nothing"'
ninja -f /tmp/BOOT28-minigbm-target.ninja -j8 libminigbm_gralloc
ninja -f /tmp/BOOT28-minigbm-target.ninja -j8 mapper.minigbm android.hardware.graphics.allocator-service.minigbm
```

Equivalent Bash commands for a new checkout are:

```bash
cd /home/majorxghost/BOOT28-work/aosp-graph-isolated/source
bash -lc 'source build/envsetup.sh && lunch aosp_cf_x86_64_pc-cp2a-userdebug && ALLOW_MISSING_DEPENDENCIES=true TARGET_ARCH_VARIANT=jaguar m nothing'
ninja -f /tmp/BOOT28-minigbm-target.ninja -j8 libminigbm_gralloc
ninja -f /tmp/BOOT28-minigbm-target.ninja -j8 mapper.minigbm android.hardware.graphics.allocator-service.minigbm
```

The wrapper contains `dist = nodist` followed by
`subninja out/soong/build.aosp_cf_x86_64_pc.ninja`.
