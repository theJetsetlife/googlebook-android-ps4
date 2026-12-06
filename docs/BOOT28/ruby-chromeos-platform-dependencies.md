# Ruby's ChromeOS platform dependencies

Updated 2026-12-06.

## Why these exist

Googlebook Ruby is an Android 17 desktop built for ChromeOS-class hardware. Its
proprietary `GBVENDOR` and `vendor_a` partitions therefore assume a ChromeOS
platform: a Google Binary Block in SPI firmware, a ChromeOS Embedded Controller,
and ChromeOS userspace tooling such as `futility` and `cros_gralloc`.

None of this is BOOT28 code, and none of it comes from the separate, deprecated
ChromeOS-on-PS4 effort. It is part of the shipped Ruby userspace that the mission
requires us to preserve, so each dependency has to be adapted rather than
deleted. Removing Ruby's desktop services to make boot progress is explicitly out
of scope.

PlayStation 4 provides equivalent functions through a different design: the
Aeolia, Belize or Baikal southbridge and its ICC controller handle power, thermal
and fan management, and there is no GBB and no ChromeOS EC.

## Inventory

Evidence: Candidate 022 runs `strict-jaguar-tcg-001` (no GPU) and
`gpu-adb-002` (virtio-gpu), and Candidate 023 run `gpu-adb-001`, all strict
Jaguar QEMU TCG.

| Ruby component | ChromeOS dependency | Observed behaviour | PS4 status |
| --- | --- | --- | --- |
| `/vendor/bin/init.adbd-killer.sh` | Reads the GBB ADB guard with `futility gbb --get --flash --flags`, bit 31 | Script exits 0 but never sets `ro.vendor.adbd.unsafe`, so `service.adb.listen_addrs` stays `tcp:localhost:5555` and adbd binds to guest loopback only; no external ADB transport | Replaced by `device/sony/ps4/vendor/init.adbd-killer.sh`, which keeps the vendor's property contract and replaces only the firmware read. Candidate 023 showed that `ro.build.type` is unusable as a gate (Ruby's user `/product/build.prop` overrides it to `user`), so the script now gates on `ro.debuggable`. Runtime authorization not yet observed |
| `vendor.google.desktop.ec-executor` | ChromeOS EC transports `CROS_EC`, `CROS_ISH`, `CROS_FP`; fan and temperature limits | Registers its AIDL interface; EC-backed queries unverified | Open. PS4 equivalent is southbridge ICC, not an EC |
| `vendor.ec-battery-limits-setprop` | EC battery charge limits | Exits 1 | Open. PS4 is mains-powered; likely not applicable |
| `timberslide` | ChromeOS EC console log drain | Exits 1 and restarts (51 times observed) | Open. No PS4 EC console |
| `misctrl` | ChromeOS platform miscellaneous control | Exits 1 | Open; function not yet identified |
| `bert_collector` | ACPI BERT firmware error record | Exits 1 | Open. PS4 firmware exposes no BERT |
| `suspend_notification_service` | ChromeOS suspend/resume notification | Exits 1 | Open. PS4 suspend path is unvalidated |
| `libcros_ml_core_internal.so` (OpenCV 4.13.0) | Compiled CPU baseline requires AVX2 and FMA3 | `cv::HWFeatures::initialize()` fails the baseline, calls `cv::error(-215)`, which null-writes; both camera providers SIGSEGV in a restart loop | Auto-start disabled for both providers in GBVENDOR; they stay declared and can be started by name. Candidate 023: 0 starts, 0 SIGSEGV. Camera support remains blocked until a Jaguar-compatible build exists |
| `cros_gralloc` / `libminigbm_gralloc.so` | Probes `/dev/dri/renderD128..190` then `/dev/dri/card0..62`, calling `drv_create` on each | With no DRM device the constructor stores a null driver and `vendor.graphics.allocator` exits 1, restarting SurfaceFlinger; with virtio-gpu present it initializes and serves `IAllocator/default` | Compiled backends include `amdgpu`, so the PS4 path is plausible but needs Liverpool/Gladius firmware and a real DRM node |

## CPU-baseline dependencies in Ruby's system image

These are not ChromeOS firmware dependencies but the same class of problem: Ruby
binaries compiled for newer x86 CPUs than Jaguar.

| Ruby component | Assumption | Observed behaviour | PS4 status |
| --- | --- | --- | --- |
| `/system/lib64/libcrypto.so` (BoringSSL FIPS build) | Calls the SHA-NI SHA-256 routine with no CPUID test | The FIPS integrity HMAC at every library load traps about a million SHA-NI instructions into the kernel emulator; Candidate 023 starved until `servicemanager` died at 581 s | Candidate 024 replaces `libcrypto.so` and `libssl.so` with the project's btver2 BoringSSL build, which tests CPUID before using SHA-NI. All system consumers' imports resolve |
| `/system/lib64/libz.so` (Chromium zlib) | Adler-32 is written with SSSE3 intrinsics behind an SSSE3 CPUID test, but Ruby's compiler turned them into AVX-VNNI `vpdpwssd` (248 non-Jaguar instructions in the library) | Every PNG decode traps into the kernel emulator. Decoding the default wallpaper held `WallpaperManagerService`'s lock for minutes (182 s of kernel time in one binder thread), so the `system_server` watchdog fired after boot even with `ro.hw_timeout_multiplier=4` (QEMU, candidate024q-virgl-003) | `scripts/build-jaguar-libz.py` builds AOSP `external/zlib` with `-march=btver2` (0 non-Jaguar instructions, same SONAME, needs and exports); used from candidate024q-virgl-004 on. Runtime effect not yet verified |
| BoringSSL in seven Google APEXes (`adbd`, `bt`, `configinfrastructure`, `conscrypt`, `ondevicepersonalization`, `tethering`, `wifi`): libcrypto `dc4f7362…`, libssl `1c5acc83…` | Same v3 baseline as the system copy; `scripts/boot28-isa-guard-scan.py` reports 98 baseline exported functions in libcrypto and 11 in libssl | Same SHA-NI and AVX2/BMI2 traps in every process that loads an APEX copy (conscrypt in `system_server` and apps, adbd) | Candidate 025 repacks the seven APEXes with the btver2 build (`scripts/build-boot28-apex-candidate.py`) and re-signs them with development keys. Four symbols the btver2 build lacks (`RAND_maybe_reseed`, `SSL_set_enforce_rsa_key_usage`, `SSL_was_key_usage_invalid`, one internal C++ symbol) are imported by nothing in the APEX payloads |
| Other libraries in those APEXes (`libbase`, `libcutils`, `libutils`, `libprocessgroup`, `libbpf`, `libnl`, `libnetd_resolv`, `libbluetooth_jni`, keymint NDK stubs, `wpa_supplicant_mainline`, `ot-daemon`, ...) | Compiler-generated AVX2/BMI2 in exported functions (1 to 108 per library) | Runs only through the kernel Jaguar ISA emulator; not a hot path in observed boots | Open. The same holds for most of Ruby's system image. Removing the emulator dependency needs these components rebuilt for btver2 |

`traced` (Perfetto) also restarts repeatedly. It is an AOSP component, not a
ChromeOS dependency, and is tracked separately.

## Rules for adapting them

1. Keep Ruby's own interface and property contracts. Replace only the
   hardware-specific detection that cannot execute on PS4.
2. Never fabricate firmware values, EC responses or CPU features to make a
   service succeed.
3. Do not disable Ruby desktop services to advance boot. A service that is
   genuinely inapplicable to PS4 hardware must be recorded as such with evidence,
   not silently removed.
4. Record every deviation from the shipped vendor behaviour, with its security
   scope, in `HANDOFF.md`.
