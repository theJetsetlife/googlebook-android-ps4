# BOOT28: physical PS4 ART / Jaguar UFFD crash investigation

2026-12-08 — diagnostic candidate; physical hardware A/B pending. Not a validated fix.

## Evidence

Physical Baikal PS4, Android 17 Ruby build 16452207, kernel 6.18.21-ps4-boot-test+. Desktop reaches userspace but recurrent native system_server failures restart the framework. This evidence does not validate the newly ported 7.3.0 kernel or generalize QEMU results to hardware.

| Local time (PST) | Process | Signal | Fault address |
| --- | --- | --- | --- |
| 04:48:10 | system_server / binder:31541_8 | SIGSEGV / SEGV_MAPERR (read) | 0x02601ff8 |
| 05:21:44 | system_server / binder:1349_1A | SIGSEGV / SEGV_MAPERR | 0x029f7ff8 |
| 15:40:34 | system_server / binder:1333_1B | SIGSEGV / SEGV_MAPERR | 0x02d39000 |

Only the first row has instruction-level evidence here; the other rows are logcat observations. See [tombstone 31 evidence excerpt](reports/2026-12-08-tombstone-31-excerpt.txt). A framework crash followed by Zygote termination and ADB disconnect does not establish a kernel reboot or poweroff.

Tombstone 31 identifies libart.so build ID 4dd1ae6197dfd9d28cea09ca6a6f417a, offset 0x85a597, art::JNI<false>::GetStringRegion, in a PackageManager Binder response. RIP bytes c4 82 7d 30 4c 11 e0 decode as:

    vpmovzxbw ymm1, XMMWORD PTR [r9+r10*1-0x20]

r9=0x02602018, r10=0. A 16-byte read spans 0x02601ff8–0x02602007, eight bytes on each side of a 4 KiB boundary. The address lies in a writable dalvik-main space mapping. Both sides were readable when the tombstone captured memory; this does not establish residency at the time of fault. HeapTaskDaemon is concurrently in MarkCompact::CopyIoctl, MapUpdatedLinearAllocPages and RunPhases; a userfaultfd descriptor is present. Correlation is not causation.

Native CPU flags include AVX, XSAVE, F16C, BMI1, AES, PCLMULQDQ, SSE4.1/4.2 and POPCNT; AVX2, BMI2 and FMA are absent. Do not globally enable product-specific features based on one console. Live ART initially reported pantherlake/default despite the existing [Soong Jaguar patch](../../patches/aosp17/0002-x86_64-jaguar-variant.patch) targeting btver2 and [device.mk](../../device/sony/ps4/device.mk) setting generic. Exact property provenance remains unresolved. Root ADB accepted silvermont and ssse3,sse4.1,sse4.2,avx,-avx2,popcnt, but this proves only property mutability, not effective JIT/AOT configuration or compatibility with existing native binaries.

The global emulator counter reached 636,485,632 at uptime 676.999 s. It rose from 606,076,928 at 467.170 s to 634,388,480 at 522.989 s (~507k/s during that interval). Samples do not establish per-process totals or CPU time. Invalid present fences, service retry loops and batteryless shutdown reporting are separate workstreams, not established causes of this fault.

## Leading hypothesis

The [Jaguar v2 recipe](../../googlebook/kernel-boot24/recipes/jaguar-isa-v2/README.md) documents approximate SIGSEGV/MAPERR semantics; the [BOOT24 emulation header](../../googlebook/kernel-boot24/recipes/gb01-boot24/jaguar_boot23.h) contains memory forms that synthesize SIGSEGV/SEGV_MAPERR at the operand start on copy_from_user failure. Audit the exact deployed kernel and handler before attributing the crash to that implementation. Checked-in historical recipes alone do not establish deployed build provenance.

ART CMC manages pages using userfaultfd. Under UFFD_USER_MODE_ONLY, kernel-originated faults do not have the same semantics as native userspace accesses (see https://man7.org/linux/man-pages/man2/userfaultfd.2.html). A kernel #UD emulator's copy_from_user may fail on a managed page and report a synthetic MAPERR even inside a valid VMA. Verify the actual registration mode, copy failure, page state and fault metadata. Alternative explanations include invalid pointers, decoder/effective-address errors, stale XSAVE state, register corruption, or an independent ART defect.

## Reversible hardware A/B

Use the intended authorized development device; select a serial if needed. Keep the current boot bundle and partitions as rollback. Do not automatically reboot, delete caches, disable thermal protection, remount partitions, alter AVB, change SELinux, spoof CPUID or weaken ADB authentication.

Record baseline:

```sh
adb shell id
adb shell 'cat /proc/sys/kernel/random/boot_id; cat /proc/uptime; pidof system_server surfaceflinger; getprop sys.boot_completed'
adb shell 'grep -m1 "^flags" /proc/cpuinfo'
adb shell 'getprop | grep -E "dalvik.vm.isa.x86_64|uffd_gc|ro.build.type|ro.debuggable"'
adb shell 'strings /apex/com.android.art/lib64/libart.so | grep -E "force_disable_uffd_gc|enable_uffd_gc"'
adb shell 'dmesg | grep jaguar_isa | tail -30'
adb logcat -b crash -d
```

Live Ruby has ro.dalvik.vm.enable_uffd_gc=true, and libart contains persist.device_config.runtime_native_boot.force_disable_uffd_gc. DeviceConfig put was denied by the flag allowlist. After adbd restarted as root, the following succeeded (readback true):

```sh
adb root
adb wait-for-device
adb shell id
adb shell setprop persist.device_config.runtime_native_boot.force_disable_uffd_gc true
adb shell getprop persist.device_config.runtime_native_boot.force_disable_uffd_gc
```

This is an opt-in diagnostic setting, not a change to system security policy. Do not bypass an unauthorized device's access controls. Record previous value (false on this device). Reboot via the normal PS4 procedure when ready. A mere property readback does not prove active collector selection, nor does a Zygote restart necessarily refresh boot-time ART configuration. DeviceConfig may overwrite the property.

Keep CPU profile and all other variables identical in A and B; verify actual settings after each boot. If temporary CPU overrides were made, restore baseline pantherlake/default for the isolated GC comparison; do not assume a full reboot preserves non-persistent properties.

```sh
adb shell getprop persist.device_config.runtime_native_boot.force_disable_uffd_gc
adb shell 'getprop | grep -E "dalvik.vm.isa.x86_64|uffd_gc"'
adb shell 'cat /proc/sys/kernel/random/boot_id; cat /proc/uptime; pidof system_server surfaceflinger; getprop sys.boot_completed'
adb logcat -b all -d | grep -Ei 'CollectorType|concurrent copying|mark compact|odrefresh|odsign|userfaultfd'
adb logcat -b crash -d
```

Confirm actual CC (or other non-UFFD collector) vs CMC from runtime diagnostics; if logs are inconclusive, label collector unverified and obtain ART-specific evidence. Record artifact hashes, boot image refresh status and build IDs. Record identical Settings launch, package queries, desktop idle and sustained interaction tests for both configurations; target at least 30 minutes per trial, three boots per arm when practical. Stop on repeated crashes or thermal/power issues. Save host logcat continuously; collect only the relevant new tombstones. Compare crash counts, framework restarts, uptime, emulation counter deltas over matching workload intervals, GC pause/memory behavior and frame timing. A different collector may change memory pressure and performance. No stability claim until verified.

Rollback to the observed original value:

```sh
adb shell setprop persist.device_config.runtime_native_boot.force_disable_uffd_gc false
adb shell getprop persist.device_config.runtime_native_boot.force_disable_uffd_gc
```

Then boot normally and verify the original collector. For other devices restore their recorded original configuration instead.

## Follow-up implementation gates

1. Trace the final property merge, init actions and installed ART APEX/boot image provenance. Add a tested Jaguar-compatible ART variant and validate feature parser, JIT, dex2oat and odrefresh; rebuild matched artifacts where available. Do not assume a runtime property eliminates AVX2 in precompiled libart or proprietary libraries.
2. Audit exact 6.18 and 7.3 emulator implementations independently. Build differential tests for VPMOVZXBW register and memory forms, 4 KiB cross-page boundaries, ordinary missing/protected pages, UFFD managed pages, partial-copy failure, XSAVE integrity and signal address/code semantics. Compare hardware AVX2 native reference vs emulated Jaguar; verify real PS4 behavior separately. Do not commit destination register or advance RIP for failed non-partially-completing instructions. Do not blindly retry in #UD or hold FPU locks across blocking user access.
3. If A/B confirms a collector dependency, consider an explicitly gated development workaround in the early assembly path, with manifest and rollback. Treat a correct emulation implementation and reduced native ISA dependency as the long-term goals.
4. Preserve genuine userdebug assembly, authenticated ADB, legacy KMS/HWC3 and batteryless health handling. Do not conflate these with the collector experiment.

Current status: property readback true before reboot. Post-boot collector, crash-free duration and performance impact are unverified. No kernel/ART changes are made by this PR.
