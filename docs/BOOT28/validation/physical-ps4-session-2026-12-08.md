# BOOT28 physical PS4 diagnostics handoff — 2026-12-08

## Scope and evidence

End-of-session record for the physical PS4 Ruby Android 17 desktop, not QEMU. The captured system_server fingerprint is `Lenovo/ruby/ruby:17/CL3B.260622.271.R1/16452207:user/release-keys`, x86_64. Desktop user 10, root ADB. Earlier operator notes identify Baikal and kernel 6.18.21-ps4-boot-test+; confirm kernel command line and exact deployed image hashes at next boot. This document does not assert that the separately staged 7.3 kernel has booted.

Evidence classes: **observed** = captured output or direct operator command; **reported** = earlier session observation not independently revalidated here; **hypothesis** = needs a discriminating test; **proposed** = not implemented. No code, firmware, images, settings, or device state changed by this PR. Raw device logs, APKs, account data and proprietary binaries are not committed. Log names and line ranges below identify the local captures, not repository files. Keep those captures with the authorized development evidence.

## P0 — APK install stalls in Conscrypt SHA-256

Observed both GUI installation and direct `pm install --user 10 -r /data/local/tmp/minecraft.apk` stalled. Local APK staged from a manually mounted thumb drive; internal copy exists (472 MiB as displayed by ls). Available /data space 873 GiB as displayed by df. Package dump twice expired after 10 s. installd waiting on Binder, no dex2oat in the filtered process list; top snapshot: system_server 117%, logd 100%, I/O wait 0%. These snapshots do not exclude all storage problems. Six vmdl temporary directories were present, not proven to all belong to Minecraft.

### Direct causal attribution

`minecraft-framework-stall.log`, lines 122–169: system_server PID 1835, PackageInstaller TID 2384, Runnable; accumulated CPU time 2059.3 s (~34.3 min, since thread creation, not install duration). Stack:

    PackageInstallerSession.validateApkInstallLocked
    ApkLiteParseUtils.parseApkLite
    ApkSignatureSchemeV3Verifier.verify
    ApkSigningBlockUtils.verifyIntegrity
    computeContentDigestsPer1MbChunk
    MemoryMappedFileDataSource.feedIntoDataDigester
    NativeCrypto.EVP_DigestUpdateDirect

The ADB shell command waits in LocalIntentReceiver.getResult / doCommitSession (lines 419–447). A Binder thread waits for a ReentrantLock in generateInfoInternal/getMySessions (4775–4793), explaining session-query contention; exact lock ownership/deadlock cycle is not established.

Kernel log (6763–6841) repeatedly samples kinds 14/15/16, respectively SHA256RNDS2/SHA256MSG1/SHA256MSG2 per Candidate 022 report, for the same TID 2384/TGID 1835. Global counter 9,439,281,152 at uptime 9522.946252 to 9,448,718,336 at 9538.329207, delta 9,437,184 in 15.383 s (~613k/s system-wide). Samples include other processes: do not treat this as a per-installer counter.

Operator's /proc/1835/maps capture shows Conscrypt libcrypto executable mapping 0x7289a2287000–0x7289a23e5000, file offset 0x80000. Correlation (file offset = IP - mapping start + mapping file offset):

| Sample IP | File offset |
| --- | --- |
| `0x7289a233ca42` | `0x135a42` |
| `0x7289a233c8a0` | `0x1358a0` |
| `0x7289a233c95b` | `0x13595b` |
| `0x7289a233c90b` | `0x13590b` |

All sampled SHA IPs above fall in `/apex/com.android.conscrypt/lib64/libcrypto.so`. This confirms the executing object and the SHA-NI emulation hot path during APK v3 content integrity verification. It does not by itself establish whether the digest algorithm is making forward progress, or whether all installs are affected. No Minecraft native execution or compatibility has been established.

Other mapped objects: /apex/com.android.adbd/lib64/libcrypto.so and libcrypto_utils.so; /apex/com.android.tethering/lib64/libcrypto_httpengine.so; /system/lib64/libcrypto.so; Conscrypt libjavacrypto.so, libssl.so, libc++.so and conscrypt.jar. A system libcrypto replacement alone cannot be assumed to fix the APEX-local path. Earlier documented Candidate 023 SHA issue in system BoringSSL is related, but the runtime object here is different. See [Candidate 022](../reports/candidate022-ruby-rust-restore-2026-12-05.json), [Candidate 023](../reports/candidate023-ps4-platform-overlay-2026-12-06.json), and [handoff](../HANDOFF.md).

### Next engineering work (not implemented)

1. Inventory the active APEX versions, ELF Build IDs, SHA-256, DT_NEEDED, exported symbols, linker namespaces, JNI registrations and matched libcrypto/libssl/libjavacrypto set. Pull exact objects from authorized device for offline comparison; disassemble around the file offsets above (ELF file offsets need conversion via PT_LOAD before using virtual-address disassembly).
2. Audit SHA dispatch and CPU baseline in every loaded crypto consumer. Compare against pinned btver2 build; check SHA-NI CPUID guard and fallback, not just instruction presence. Rebuild matched Conscrypt/BoringSSL for Jaguar, retaining compatible JNI, exports, behavior and TLS. Preserve signature verification, FIPS integrity requirements where applicable, and APEX/AVB signing/rollback requirements. Do not blindly copy system libraries over an active APEX, disable verification, or bypass integrity checks.
3. Stage a new independently identified candidate with rollback, run known-answer SHA-256 tests and valid/invalid signed APK verification tests; verify TLS/ADB and system boot. Compare small and large signed APK installation, including internal staging and native library handling, with measured wall time, package thread CPU time and per-kind/per-process emulation rates. Strict TCG before physical PS4 validation; KVM alone cannot prove Jaguar ISA compliance.
4. Confirm session queries respond during and after installation; inspect native bridge ABI only after install succeeds. Use a legitimately acquired APK; no APK committed. Check session IDs through PackageManager before abandoning specific stale sessions; never delete /data/app staging directories by hand.

## P1 — USB mass storage enumerates but Android does not register it

Observed `ps4-usb-storage-stall.log` lines 145–225 and `ps4-vold-deep.log` lines 1–69: thumb drive sdc (major 8 minor 32; removable, whole disk; no sdc1), under PCI 0000:00:14.7/usb1/1-1. Boot disk sdb under same controller on usb2/2-2. vold running, /dev/block/vold empty, no public volume, only private and emulated users 0/10. Active /vendor/etc/fstab.android-desktop contains no voldmanaged external-disk entry. Operator reports Files stalls with thumb drive present and opens immediately after removal. Missing registration is established; its causal link to Files UI stall remains unproven.

Operator confirmed blkid TYPE=vfat on whole /dev/block/sdc; manual mount /mnt/usb succeeded rw with nosuid,nodev,noexec,uid=2000,gid=2000,fmask=0022,dmask=0022. A second direct mount to /data/media/10/Download/USB returned EBUSY while existing mount was active. Bind mount then returned no mount error but ls /storage/emulated/10/Download/USB returned Permission denied even with root adbd. Subsequent install diagnostic shows an sdc mount at /mnt/pass_through/0/emulated/10/Download/USB; this does not prove DocumentsUI access. Native sidebar integration not demonstrated.

Proposed: audit Android 17 vold/fs_mgr disk-source matching and whole-disk FAT handling, partition policy, public volume SELinux labels, user-10 mount namespace and SAF exposure. Use a narrow verified removable-port source, explicitly excluding the boot disk by stable topology/device identity rather than relying on sdb/sdc names or USB bus numbers. Account for USB2/USB3 companion ports and different PS4 southbridges; validate before adding a voldmanaged rule. Do not treat manual bind mounts as native storage integration or recursively chmod media directories. Use read-only media for first tests. Acceptance: insert, list disk/public volume, browse/copy a test file as user 10, safely eject, reinsert and confirm boot/data disk remains untouched. Never restart vold or unbind/reset shared controller while /data or system partitions depend on it.

## P1 — USB root-hub overcurrent/softirq storm (separate issue)

Observed `ps4-usb-deep.log` around lines 2000–2100: USB bus 3 root hub port 1 repeated GET_STATUS response 08000000 (little-endian wPortStatus overcurrent bit), SET_FEATURE PORT_POWER, interrupt URB cancellation/resubmission. Earlier session reported ~43k TASKLET/s, ~14k HI/s, low hardware IRQ rate; softirq worker nearly saturated one core; disabling the two empty companion ports migrated load rather than curing it. Those rates and experiment outcomes are reported, not independently recomputed here. The later install snapshot shows 39 min cumulative ksoftirqd/4 CPU and 11% aggregate softirq at that instant, so this issue can vary over time.

Distinguish genuine overcurrent/electrical fault from Baikal xHCI/port mapping or status reporting defect. Inspect topology, port status transitions, IRQ and softirq deltas and controlled traces; compare known-good hardware. Do not mask overcurrent, force port power, reset/unbind the controller, disconnect the live boot drive, or invoke action-triggering GPU debugfs nodes. Acceptance: quiet idle root hub, valid safety behavior, stable USB hotplug, no regression to SATA/boot storage.

## P1/P2 — other runtime issues carried forward

These earlier session findings are recorded for continuity; raw logs for every claim have not been independently revalidated in this PR. Avoid conflating separate failures.

- ART: existing [PR #11](https://github.com/theJetsetlife/googlebook-android-ps4/pull/11) tracks cross-page AVX2 faults and UFFD GC. Runtime force_disable_uffd_gc property and reboot reportedly improved stability; DocumentsUI CC GC alone does not prove every process uses it. Reproduce faults with controlled UFFD and ISA tests; do not duplicate implementation in this PR.
- Graphics: desktop and real AMDGPU/RadeonSI reported working; video lag, gfx soft-recovered timeouts and invalid present fences observed previously. Existing handoff records legacy present-fence capability change. Measure actual frame pacing, GPU fence progress and codec path separately; overlay refresh rate is not measured FPS. No proven causal link to installation.
- Hybrid build: original fingerprint still user/release-keys, root adbd works but adb remount reports missing remount; vendor/product EROFS read-only in prior capture. Reconcile product build.prop, runtime/APEX debug properties, correct userdebug product and authorized development AVB artifacts; root adbd alone does not convert build variant. Do not change verified live partitions in place.
- Battery: framework resets reportedly show low-battery shutdown prompt; current kernel log at uptime 9530.628485 reports healthd battery none chg=. Runtime dumpsys battery overrides are temporary diagnostic aids. Implement and validate batteryless AC-powered health reporting without falsely advertising a physical battery.
- Missing desktop GSC: repeated lazy AIDL requests from udsattestation for android.system.desktop.security.gsc.IGsc/default with no service found (framework log 6763–6841); SELinux permissive audit loss/rate limiting also observed. Record as separate logging/service integration workload; do not disable core security services as a substitute for implementation. Quantify logd and scheduler impact; restore only explicitly changed package/component states from baseline before comparing.
- Legacy ChromeOS uninstall instructions recovered from [archived documentation](https://github.com/theJetsetlife/googlebook-android-ps4/blob/12631011c6d91606ef23c325eebc294db895d63b/docs/LEGACY-PS4-CHROMEOS.md#uninstall). Historical only; not Ruby uninstall instructions. Do not delete shared boot directory or current Android artifacts.

## Resume order and acceptance gates

- [ ] Scan local working tree and deployed artifacts before changing anything; preserve logs, candidate hashes, configuration, backups, and exact device identity.
- [ ] Resolve Conscrypt SHA path; keep integrity checks; reproduce large valid APK installs and reject deliberately corrupted test APKs.
- [ ] Validate native removable FAT volume on user 10, boot-media exclusion and safe eject.
- [ ] Isolate root-hub overcurrent and idle softirq load without overriding protection.
- [ ] Reconcile userdebug build and batteryless health HAL; verify reboot and framework restart.
- [ ] Continue ART/graphics work in existing tracks; measure real hardware performance and stability.
- [ ] Run strict Jaguar QEMU and physical PS4 acceptance separately. Validate other southbridges independently.

## Capture commands for next session

Run read-only diagnostics from an authorized root ADB connection. Keep output local and redact user/account/device identifiers before sharing. Do not start additional install sessions while one is stuck.

```sh
adb shell 'uname -a; cat /proc/cmdline; getprop ro.build.type; getprop ro.debuggable'
adb shell 'p=$(pidof system_server); grep -E "conscrypt|libcrypto|libssl" /proc/$p/maps'
adb shell 'sha256sum /apex/com.android.conscrypt/lib64/libcrypto.so /apex/com.android.conscrypt/lib64/libssl.so /apex/com.android.conscrypt/lib64/libjavacrypto.so'
adb shell 'timeout 15 dumpsys package installs'
adb shell 'sm list-disks; sm list-volumes all; cat /proc/mounts'
adb shell 'cat /proc/softirqs; cat /proc/interrupts; dmesg | tail -200'
```

Evidence inputs: minecraft-install-stall.log (2959 lines), minecraft-framework-stall.log (6841 lines), operator live memory map, ps4-usb-storage-stall.log, ps4-vold-deep.log, ps4-usb-deep.log, and prior session observations marked above. The APK hash, loaded crypto Build IDs, exact candidate image hashes, actual install completion and final post-session state are still unknown. No functional fix or hardware acceptance is claimed.
