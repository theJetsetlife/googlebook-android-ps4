# BOOT28 consolidated plan: platform stability

> The working plan and the re-evaluated gates are on one page: [PLAN.md](PLAN.md). This document is the detail
> and the history behind it. Its section 7 gate sequence and the 7c register are superseded by PLAN.md.

This plan replaces the scattered per-session task lists. It keeps the
MASTER-HANDOFF gate order (R01, P04, R02C, R03, R04, R05, G02, G03, G04, G05) and puts the
platform-stability work (embedded-controller services and camera hotplug) where it belongs in
that order. Nothing here relaxes a gate: ENG variant only, no property or CPU spoofing, no QEMU or
Cuttlefish acceptance, the physical PS4 is the only runtime acceptance environment, historical
evidence is never deleted.

"Stable" means, for acceptance purposes: no service in a restart loop, no `reboot_on_failure`
service tripping, no tombstone from a platform service during a one-hour idle plus workload run,
and every non-applicable ChromeOS-platform dependency either given a PS4 backend or recorded as
inapplicable with evidence (never silently removed, never answered with invented values).

## 0. Sequencing directive

Gate runs and image rebuilds are on hold until full service integration is done: every Ruby
platform service has a PS4-native backend, or is recorded as inapplicable with evidence, in
`SERVICE-INTEGRATION.md`. The integration work reshapes R03, R04, R05 and G02, so after it lands
the gate list in section 7 is re-aligned before anything is run (section 7a). Earlier gate results
are not deleted, they are marked superseded with the reason.

## 0a. Trajectory: Ruby stays; native code is built for Jaguar wherever source exists

Direction: the unsupported-instruction load sits mostly in prebuilt donor code. The audit shows where:
about 1.29M instructions in `product` (73 files), about 981K in Google/GMS APEX files, about 721K in
`vendor` (483 files) and about 400K in `system` (673 files). The image is still Ruby-based, but the share
of native code built for Jaguar grows, and the rest is accepted on evidence instead of assumed.

1. **Ruby stays.** It is the compatibility input that supplies the Googlebook desktop functionality (the
   Java framework, desktop services and desktop shell), GMS, Chrome, and the closed vendor HALs. The
   project rule is unchanged: Ruby's desktop services are adapted, never removed to make a boot pass.
   Ruby is not the platform author: the PS4 ENG identity, properties, fingerprint and build provenance
   are native and nothing is inherited from Ruby (`HARDWARE-COMPAT-POLICY.md`).
2. **GMS and Chrome are mandatory gate requirements.** They have no source, so they are the principal
   prebuilt exception. They map to acceptance steps 14 (responsive desktop) and 15 (application
   launching). Nothing is dropped to reduce the instruction count, and no attestation or identity is
   falsified to make them run.
3. **Build for Jaguar every native component that has source in the tree**, extending the existing
   selective native compilation (runtime, zlib, HWUI/Skia, Mesa, AOSP HALs, `vold`, the camera provider,
   Berberis, the native EC service and `crossystem` stand-in). The order of work comes from the audit:
   unsupported instructions per file, for files that have a source module. The tree's `gb01_ps4` product
   already inherits `generic_system` and `aosp_product`, and the component policy replaces donor files with
   built ones.
4. **Prebuilt closed code is an exception list.** Each entry names the component, why no source build
   exists, what hardware it touches, and its audit result. It starts with GMS, Chrome and its
   WebView/Cronet libraries, and the closed Ruby vendor and desktop libraries, and grows only on evidence.
5. **ChromeOS hardware dependencies are adapted** (the existing rule, the order in the compatibility
   policy): native EC service, `crossystem` stand-in and the other adapters stay on the critical path.
6. **ARM64 translation is built from source.** Berberis is built for Jaguar from
   `frameworks/libs/binary_translation`; the binary rewrite of the donor `libndk_translation.so` is the
   fallback if the source build proves infeasible.
7. **Acceptance for the instruction set (R04):** a file that has a source module passes with no
   unsupported instruction (a hit is a build-configuration defect fixed in the build). The exception list
   passes on three grounds: runtime dispatch gating, emulator validation, and measured hit counters and
   speed on the PS4.
8. **Hit counters decide, not the static count.** The audit counts instructions present in files, not
   executed instructions. Properly dispatched libraries choose a Jaguar-capable path because the CPU
   reports no AVX2, BMI2 or AVX-512 (the compatibility policy forbids reporting otherwise). The first
   boot's `jaguar_isa:` counters rank what actually runs.

Open facts and risks, stated plainly:
- Java and Kotlin code in Ruby (the framework, desktop services, GMS and Chrome Java parts) is not
  instruction-set dependent, so it costs nothing here. Ahead-of-time compiled code is: the precompiled
  `oat`/`odex` files must target a Jaguar-capable instruction-set variant. Whether they do is not yet
  checked (N8).
- GMS and Chrome ship as signed APKs and APEX payloads. Rewriting native libraries inside them probably
  breaks the signature checks (to be confirmed), so emulation is their primary route and static rewriting
  applies only to files outside signed containers.
- How many of the has-source offenders the tree can rebuild beyond what is already rebuilt is unknown
  until the coverage map (N1) is made.
- The donor vendor pieces the PS4 needs (Wi-Fi, Bluetooth, audio firmware) are derived from boot logs,
  not guessed.

### Operating principle: runtime emulation is a diagnostic, not a dependency

The goal is a native, Jaguar-optimized platform that keeps Ruby's upstream compatibility, with CPU and GPU time
left for applications and games. That sets an order of preference for every piece of x86 code in the image:

1. Source exists: compile it for Jaguar.
2. Only a binary exists: rewrite the unsupported instruction sites statically (section 7-N9).
3. The kernel instruction emulator (`jaguar_isa=1`) is a last-resort fallback and a diagnostic. Every
   `jaguar_isa: unhandled` or emulated hit on a normal boot is a defect to remove, not a cost to accept.
4. ARM Android applications are the only workload that routinely goes through binary translation.

ART, its JIT and `libndk_translation` must generate Jaguar-compatible code. The ahead-of-time compiler is
covered by patch 0022 (board feature list); the JIT and the translator need a check on hardware that the code
they emit stays inside the Jaguar feature set.

## 0b. Source reconstruction of Ruby's closed native code (REA)

Operator direction: reconstruct source with REA for Ruby's closed native code, so it can be rebuilt for Jaguar
instead of emulated.

**Coverage map** (`scripts/boot28-source-coverage.py`, the complete audit matched against the build's
installed-files list). Instructions the Jaguar CPU cannot run, by whether the tree has source:

| Class | Files | Instructions | Meaning |
| --- | --- | --- | --- |
| source-exact / source-apex / source-by-name | 895 | about 0.67M | The tree builds the same file. Rebuilding for Jaguar fixes it (N3). No reconstruction. |
| source-apex-name | 339 | about 1.06M | A source-built file of the same name exists inside a Google APEX variant. Rebuild for Jaguar (N3), confirm per file. |
| no-source | 293 | about 1.84M | No source in the tree. This is the reconstruction pool. |
| unmapped | 112 | about 0.09M | Ramdisk contents; the same files are built from source for the boot image. |

The no-source pool is mostly Google's closed application libraries (Chrome and WebView
`libwebviewchromium`/`libmonochrome_64` about 344K, ML and vision libraries, Photos, Messages, Lens) and Ruby's
own native libraries (`libcros_ml_core_internal` 143K, `libcamera_internal` 35K,
`libdesktop_audio_effects_internal` 42K, the OpenVINO CPU plugin 59K).

**Scope and method.** The reconstruction effort goes to Ruby-owned native code first (the desktop and
vendor libraries), then to whatever Google application code the first boot's counters show is hot. Where the
code is a build of an open-source project (Chromium, TensorFlow Lite, MediaPipe, OpenCV, OpenVINO), the
better route is to rebuild upstream source for Jaguar and reconstruct only the closed glue around it; REA
identifies which parts are which.

**What "bit-exact" can mean.** REA verifies declared structural and behavioral claims; a pass is not global
source equivalence, so REA alone cannot certify identical bytes. The levels used here:

| Level | Meaning | How it is shown |
| --- | --- | --- |
| L0 | Rebuilt with the original toolchain and flags, the output is byte-identical | Hash comparison of the rebuilt file |
| L1 | Per-function identical machine code after relocation | Function-level comparison with the reference binary |
| L2 | Behavior-equivalent on declared claims | REA verification with an evidence bundle |

L0 is the target. Large, heavily optimized or link-time-optimized C++ (Chrome, TFLite) will rarely reach it;
each unit records the level actually reached and the remaining unknowns, and a unit below L1 is not
used to replace the original.

**Repository rule.** Reconstructed source derives from closed binaries. It stays in the git-ignored `work/`
tree with the images and firmware; the repository carries the ledgers (hashes, per-function status,
coverage numbers) and the scripts only. This follows the existing rule that no images or firmware are
published.

Pilot candidate: `libcros_ml_core_internal.so` (the donor camera providers are disabled because its OpenCV
code needs AVX2 and FMA3, so reconstructing or rebuilding it is what returns Ruby's camera provider).

**Pilot result: `libcros_ml_core_internal.so` (sha256 a400cbaa…9871).** REA imported and analyzed it
(81,982 procedures, 49,010 strings; import needs the Ghidra startup deadline raised well above the default).

| Fact | Value |
| --- | --- |
| Exported API | 9 functions, all `cros_ml_effects_*` (create/delete pipeline, set effect, process frame, observers, wait) |
| Build | Google Blaze build with the internal LLVM; `google_malloc`, `protodesc_cold`, `filewrapper_toc` sections; statically linked and link-time optimized |
| Open-source parts embedded | TensorFlow/TFLite (280 source paths), MediaPipe (212), Tink (106), BoringSSL (49), OpenCV (37), abseil (26), protobuf (25), perfetto (25), ruy (3) |
| Google-internal parts embedded | `research/xeno` (87), `research/drishti` (75), `third_party/ml_drift` (72), `third_party/odml` (48), `research/aimatter`, `chromeos/ml` |
| Unsupported instructions | AVX2 103,735; AVX-512 29,190; BMI2 7,455; AVX-VNNI 811; GFNI 581; ADX 358; VAES 264; VPCLMULQDQ 224; SHA-NI 128 |

Findings that change the method:

1. **L0 (byte-identical rebuild) is not reachable for this library.** The original toolchain, flags, linker
   scripts and the internal sources (`xeno`, `drishti`, `ml_drift`, `aimatter`) are not available, and a
   link-time-optimized monolith cannot be matched by a different compiler. The same holds for any library
   built by Google's internal build. Do not claim L0 for these.
2. **The open-source majority is rebuildable from upstream.** TensorFlow Lite, MediaPipe, OpenCV, ruy,
   BoringSSL, abseil and protobuf are public, and the AVX2/AVX-512/BMI2 volume is characteristic of their
   multiversioned kernels. Rebuilding the pieces from source for the Jaguar baseline removes the
   unsupported instructions without needing the closed code.
3. **The closed glue (effects pipeline plus the internal model code) is reconstructed to L2** (behavior
   equivalent, REA-verified) with the 9-function API as the contract. The model weights ship separately;
   whether the pipeline can run without the internal `xeno`/`drishti` code is the open question for R1.
4. **Cheaper fallback with the same ISA outcome:** statically rewrite the BMI2 and AVX2 sites in place (as
   done for `libndk_translation.so`) and let the kernel emulator cover the rest; AVX-512 paths stay
   dispatch-gated and are confirmed by the first-boot counters.

**Static rewrite status for the pilot.**

- **BMI2: done.** All 7,457 sites (shlx, shrx, sarx, rorx, bzhi, mulx) are rewritten to legacy-instruction
  stubs; 0 BMI2 instructions remain. The stub generator now also accepts memory operands whose base or index
  is a register the stub spills (the register is still intact when the stub loads). The differential
  self-test covers 57,825 configurations and 693,900 random vectors against the host's real BMI2 with 0
  mismatches, and the structural verifier confirms every site, target, padding and return.
- **AVX2: sizing.** 68,520 of 103,735 sites (66%) are five bytes or longer and can take a `jmp rel32`. The other
  35,215 are four-byte VEX encodings (mostly `vpmuludq`, `vpaddq`, `vpaddd`, `vpand`, `vpxor`, `vpsubd`,
  `vpcmpeqd`): overwriting one means relocating the next instruction into the stub, which is safe only when
  nothing jumps into the middle. The rewriter does that only after a control-flow proof; otherwise those
  sites stay with the kernel emulator. Each 256-bit operation becomes two 128-bit operations, which Jaguar
  executes natively as two halves anyway.
- **Not rewritten statically:** AVX-512 (29,190), VNNI, GFNI, ADX, VAES, VPCLMULQDQ and SHA-NI. These stay
  dispatch-gated; the first-boot `jaguar_isa: unhandled` log and the hit counters confirm none executes.

The record per unit keeps the level reached: this pilot is L2 at best for the glue and "upstream rebuild"
for the open-source majority, never L0.

## 1. Where things stand

| Area | State | Evidence |
| --- | --- | --- |
| R01 native Jaguar libcrypto, libssl, libz, libhwui | Built and byte-checked against the product tree (libhwui differs only in its build id) | R01 record, P04 summary |
| P04 provenance | 116 baseline entries: 108 unchanged, 8 changed, all 8 explained | P04 summary |
| First physical boot (G02 kernel) | Kernel booted; `bpfloader` aborted twice and init rebooted (`reboot,bpfloader-failed`) | boot-log diagnosis |
| ENG BPF fix | `bpfRingbufProg.bpf` and `memevents/bpfMemEventsTest.bpf` built from AOSP, added to the component policy, candidate recipe and build script | G03 BPF record |
| Candidate with BPF fix | G01 runner relaunched sealed; native compile in progress | runner log |
| ARM64 bridge CPU baseline | 2,267 BMI2 sites in `libndk_translation.so` rewritten to legacy stubs; 43,875-config differential test with 0 mismatches; wired into the system builder | `scripts/boot28_ndk_bmi2_*`, `tests/test_ndk_bmi2_rewrite.py` |
| Kernel K01 (secondary root-hub PM) | In the shipped G02 kernel | source diff |
| Kernel K02 (AC mains plus 100% battery supplies) | **In the shipped kernel**: `ps4-ac`, `ps4-battery`, `ps4_desktop_power` present in the decompressed image. An earlier note that K02 was missing was wrong. | kernel image check |
| Kernel K03 (overcurrent diagnostics and idle-port filter) | In the shipped kernel (`BOOT28-OC` logging, `filtering idle PORT_OC`) | kernel image check |
| Kernel media/UVC | **Absent**: `# CONFIG_MEDIA_SUPPORT is not set`; no `uvcvideo`, no V4L2 in the image | kernel config |
| Rust binder | Both kernels build on ACK 6.18.21 from the same pinned config plus `camera-uvc.fragment.config`: a C-binder kernel and a Rust-binder kernel (`rust-binder.fragment.config`: `RUST=y`, `ANDROID_BINDER_IPC=n`, `ANDROID_BINDERFS=n`, `ANDROID_BINDER_IPC_RUST=y`). Both contain the emulator patches, UVC, netconsole and SKY2. Neither has booted on the PS4; the first image uses the Rust binder, and the C-binder kernel is the fallback if it fails. | kernel build logs |
| Logging | GBLOG partition is never mounted by the native init, so a failed boot leaves almost no log | boot-log diagnosis |

## 2. Workstream A: get a boot that survives (blocks everything)

1. Finish the sealed G01 candidate (system, product, vendor, gbvendor, system_ext, vbmeta, assemble, EFI).
   Exit: runner reports every stage PASS and the lock verifies unchanged.
2. Recompute `androidboot.vbmeta.digest` and size in `bootargs.txt` from the new vbmeta.
3. Flash `super` and `vbmeta_a` to the Crucial SSD with the serial-checked, read-back-verified script,
   then update the four EFI root files. Never touch the build HDD. Keep udisks2 masked.
4. Operator boots the PS4. The first evidence pass reads the SSD directly (tombstones, boot reason,
   persisted logcat) and checks for any further ENG-only gap in `apexd`, `vold`, `netd1shot` and the
   BoringSSL self-test services, which are `reboot_on_failure`.
5. R03 logging gap: use netconsole (`NETCONSOLE.md`) so the next failed boot is diagnosable. It needs no
   kernel change; the argument goes into `bootargs.txt` and the listener runs on the build machine.

### 2a. First-boot findings (live logcat over netconsole and the on-device log partition)

The first boot that reached Android userspace showed the kernel, the Rust binder, verified boot, `init`,
`ueventd`, `apexd`, `vold`, `servicemanager`, keystore and the composer and allocator HALs all working.
The display stack then restarted in a loop: SurfaceFlinger exited with status 1 about 40 ms after each
start, `init` killed zygote with it, and `cameraserver`, `audioserver` and `netd` failed the same way.

**Root cause: source-level skew between the pinned AOSP tree and the donor image.** The donor `libgui`
carries `Surface::SurfaceConfig` and lacks `GraphicBuffersUnregisterInfo`; the pinned AOSP `libgui` is the
other way round. The natively built `surfaceflinger`, `cameraserver` and `audioserver` were linked against
the AOSP library surface, so the dynamic linker rejected them (`cannot locate symbol`) before any of their
code ran. They also speak binder protocols to the donor framework, so a mixed set would not have been
wire-compatible even if it had linked. These three binaries stay donor, and the donor libraries around
them stay donor.

Rule that follows for the native-overlay policy: a native replacement is acceptable only for a leaf library
whose consumers resolve against it, or with a drop-in patch that restores the donor ABI (as patch 0017 does
for `libhwui`). Binder-facing services stay donor until their whole client and server set is built from one
source level.

`libcrypto` is the second case: the donor Rust OpenSSL bindings import `OPENSSL_sk_sort_and_dedup`, which
the pinned BoringSSL does not define, so `aconfigd-system`, `gscutil`, `omapi` and `pinweaver_storaged` failed
to link. Patch 0023 adds the function with the behaviour recovered from the donor `libcrypto`.

**Gate:** `scripts/boot28_image_link_check.py` walks the dependency closure of every executable and
library in the assembled partitions, with the APEX payload libraries as the last search tier, and fails on
any undefined strong symbol that nothing in the closure defines. The G01 runner runs it after the assembly
stages. Findings that exist unchanged in the donor image are recorded with a reason in
`image-link-baseline.json`; anything else fails the run.

Other defects the same boot showed, with the workstream that owns each:

| Symptom in the log | Cause | Owner |
| --- | --- | --- |
| `netd` exits 1; `iptables-restore` rejects `--or-mark`, `--ctmask`, CONNMARK | `CONFIG_NETFILTER_ADVANCED` is off, which hides the whole advanced netfilter set | K6 |
| `/sys/power/wake_lock` absent; suspend service errors | `CONFIG_PM_WAKELOCKS` is off | K6 |
| `DesktopChargeControlHal` crash loop, `Failed to initialize EC device: /dev/cros_ec` | the PS4 has no ChromeOS EC | B |
| health HAL: `Failed to read smart battery info from ec-executor: BAD_TYPE` | `IEcExecutor` answers with a layout the client rejects | B |
| `rfkill`, `ptp`, `pps_core`, `snd_hda_core` fail `insmod`, "struct module size" | donor modules built for another kernel | A |
| BPF loader errors for several programs (`No such process`) | kernel BPF features the programs need | K6 |
| `dras` / `sound_card_init`: SKU identity missing | audio configuration keys off a ChromeOS SKU property | A |
| keymint: `failed to match patchlevel regex` | patch-level property format | A |
| `usb_hal_desktop`: TypeC class sysfs absent | no Type-C ports on the PS4 | B |
| `storage_metrics_service`: `/dev/block/mapper/userdata` absent | userdata is a plain partition | A |
| `amdgpu` VM faults from the SAM block | GPU firmware or driver interaction | D |

## 3. Workstream B: embedded-controller (ChromeOS EC) service stability

The PS4 has no ChromeOS EC. Power, thermal and fan are handled by the southbridge ICC controller, and
the K02 supplies already give userspace a mains-powered "battery 100%, AC online" view. Ruby's EC-facing
services therefore need explicit handling. Rules from `ruby-chromeos-platform-dependencies.md` apply:
keep Ruby's interface and property contracts, never invent EC responses, record every deviation.

| Service | Class and behaviour | Stability risk | Planned handling |
| --- | --- | --- | --- |
| `timberslide` (EC console log drain) | `class core`, not oneshot; exits 1 and restarts (51 restarts seen) | **High**: permanent restart loop on a core service, log spam, CPU wakeups | PS4 override of its init declaration: keep the declaration and interface, add `disabled` (start-by-name), record "no EC console on PS4" with the restart-count evidence |
| `misctrl` | `class core`, oneshot, exits 1, `user root` for the misc partition | Medium: exits once; need to know what it does with the misc partition | Identify function first (read the binary with the reverse-engineering tools); then either a PS4-valid path or a recorded no-op |
| `bert_collector` | `class late_start`, oneshot, exits 1 | Low | PS4 firmware exposes no BERT: record as inapplicable |
| `vendor.ec-battery-limits-setprop` | oneshot, exits 1, group `cros_ec` | Low | Mains-powered: record as inapplicable; confirm nothing waits on its properties |
| `vendor.google.desktop.ec-executor` | `class hal`, registers `IEcExecutor/default`; EC-backed queries unverified | Unknown: callers may block or fail when the EC backend is absent | Dump what the AIDL surface reports on the PS4 (fan, temperature limits); if callers need data, implement a PS4 backend over the existing `ps4-fan`/ICC sysfs. No fabricated values |
| `suspend_notification_service` | `class hal`, oneshot, exits 1 | Medium: PS4 suspend path is unvalidated | Decide with workstream D (suspend/resume); until then record state |
| Health HAL (`vendor.health-default`, `vendor.charger`) | Reads power-supply sysfs | Medium: depends on K02 | Verify on the PS4 that it reports mains, 100%, full, and that charger mode does not shut down |
| `traced` (Perfetto) | Restarts repeatedly; AOSP, not ChromeOS | Medium | Diagnose separately from the first physical log |

Kernel side of the same stability goal (all in the shipped kernel, to be confirmed physically): K02 supplies,
EMC timer timeout, ICC i2c error check. Do not weaken thermal or fan protection to quiet a log.

Exit criteria: after one-hour idle on the PS4, `dumpsys`/init state shows zero restarts for every row above
and each row has either a working backend or a dated "inapplicable" record in `HANDOFF.md`.

## 4. Workstream C: camera hotplug

Two independent blockers.

**C1. Kernel has no camera stack (new finding).** `MEDIA_SUPPORT` is off, so no `/dev/video*` can exist.
Patch: enable `MEDIA_SUPPORT`, `MEDIA_CAMERA_SUPPORT`, `MEDIA_USB_SUPPORT`, `VIDEO_DEV`, `USB_VIDEO_CLASS`
(built in, to avoid a module ABI and dlkm dependency), and keep USB audio. Rebuild the kernel once, together with
any other pending kernel change (Rust binder decision, log/pstore options). Rebuild, re-sign and re-verify the
kernel-dependent stages afterwards; flash only the matching set.
Hotplug validation on hardware, per physical USB port and per controller (primary and the Baikal secondary):
plug, unplug, replug ten times; `dmesg` must show clean enumerate and disconnect with no `PORT_OC` storm and
no hub autosuspend hang. That is the check that the K01 and K03 patches do what they claim.

**C2. Userspace provider cannot run.** Ruby's two camera providers load `libcros_ml_core_internal.so`
(OpenCV 4.13, AVX2 and FMA3 baseline) and crash at startup, so both are `disabled`. Options, in order:
1. **Preferred, native-first:** build AOSP's external camera provider
   (`hardware/interfaces/camera/provider/default`, `ExternalCameraProvider`, which watches `/dev` with inotify
   for UVC nodes and handles hotplug itself) for Jaguar, add its init declaration and VINTF/sepolicy entries,
   and leave Ruby's proprietary providers declared but disabled. No proprietary ML library involved.
2. Keep Ruby's providers and patch the baseline check in the ML core library. This changes a validation in a
   proprietary binary and then relies on the kernel emulator for every AVX2/FMA instruction on a camera path,
   so it needs an explicit operator decision before any work. It is not planned.

Open hardware question: the official PS4 Camera is not a plain UVC device until its firmware is uploaded.
Whether it is in scope or a generic UVC webcam is the target must be decided before C2 acceptance. A generic UVC
webcam is the planned acceptance device.

Exit criteria: webcam plugged in after boot appears in the camera service without a reboot; unplug and replug
repeats ten times; no provider tombstone; `uvcvideo` timestamp writes in the init `on boot` block succeed.

## 5. Workstream D: kernel (G02) in one rebuild

Single combined kernel change set, built once:
- C1 media/UVC options.
- Rust binder: built as a separate kernel (`googlebook/kernel-boot24/rust-binder.fragment.config`). It needs the glibc Android `rustc` (`prebuilts/rust-toolchain/linux-x86`), `LIBCLANG_PATH` pointing at the libclang that matches the kernel clang (a newer libclang makes bindgen emit opaque structs), and the C binder and C binderfs disabled, because both binders define the same `binder_*` symbols.
- Early logging: netconsole, which needs no kernel change (`NETCONSOLE.md`).
- Suspend/resume: leave off the acceptance path until the first physical run shows what breaks; record the result.
- Binder, userfaultfd, exFAT, EROFS and USB storage options already verified in the shipped config.

## 6. Workstream E: CPU baseline (R04)

- `libndk_translation.so`: BMI2 done. About 3,000 AVX2/FMA instructions remain in 131 functions; they run through
  the kernel emulator. Rewrite further only the sites the physical boot shows as hot or unhandled.
- AVX-512 (EVEX) is rejected outright by the kernel emulator. The audit counts about 122,000 such sites, almost
  all behind CPUID dispatch. Decide from evidence, not from the static count.
- The kernel logs `jaguar_isa: unhandled ... bytes=...` for every instruction it declines and keeps hit counters.
  The first physical boot's persisted log is the authoritative list of real gaps; patch only those.
- The existing ISA audit report has `emulator_status = not_listed` for every site because no emulator inventory
  was supplied. Generate the inventory from the unhandled log and rerun the audit scoped to the final image.
- Known unguarded hot spots to check first: `libaudioutils` (`accumulate_p24`), `libndk_translation`
  (`RestoreRegsFromJumpBuf`), the Ruby APEX copies of BoringSSL.

## 7. Remaining gate sequence

Re-aligned to the trajectory in section 0a; record in 7b and 7d. Nothing here has run yet. The
SSD flash is last.

| Order | Gate | Work | Needs |
| --- | --- | --- | --- |
| 1 | N1 | Source-coverage map: which audited files have a source module in the tree, ranked by instruction count. | none |
| 2 | N3, R04 | Build the highest-count has-source files for Jaguar through the component policy; re-audit; zero unsupported in files that have source. | N1 |
| 3 | G02 | Combined kernel rebuild (UVC options, the two emulator patches). Built twice (C binder, Rust binder). | PS4 boot |
| 4 | R03 | Service inventory on the assembled image; every service has a recorded decision. | N3 |
| 5 | R02C | Native ODM and property authority; ARM64 properties and the readiness checker. | N3 |
| 6 | R05 | Signed ENG image with the new kernel and a new vbmeta digest. | G02, N3 |
| 7 | G01 | Sealed candidate run. | Lock resealed, CI replay clean |
| 8 | G03 pass 1 | First physical boot over netconsole; counters, service state, GMS and Chrome launch. | Operator boots the PS4 |
| 9 | camera | UVC webcam, ten plug/unplug cycles per USB controller. | G03 pass 1, webcam |
| 10 | G03 pass 2+ | Full 25-step acceptance per southbridge variant owned. | Physical runs |
| 11 | G04 | Speed measurements, including Chrome page load and Play services idle under emulation. | G03 stable |
| 12 | G05 | Independent reproducibility from a clean checkout. | Everything above |
| last | flash | SSD flash and read-back per the autonomy rules, no backups. | All of the above |

Any input change invalidates the earlier gate result for the affected stages.

### 7-N. Source coverage and Jaguar rebuilds (N1, N3)

N1 ranked the 1,639 audited files that carry unsupported instructions (3.66 M sites in the complete audit)
by whether the tree can build them:

| Class | Files | Unsupported sites |
| --- | --- | --- |
| no source in the tree (GMS, Chrome, closed Ruby and ML libraries) | 293 | 1,839,959 (50.3%) |
| source module in an APEX, matched by name | 339 | 1,063,924 (29.1%) |
| source module installs the same path | 854 | 596,643 (16.3%) |
| unmapped (vendor ramdisk copies) | 112 | 85,824 (2.3%) |
| source module in an APEX | 40 | 74,100 (2.0%) |
| same file name elsewhere | 1 | 630 |

N3 trial: the twenty largest same-path modules were built with `TARGET_ARCH_VARIANT := jaguar` and audited.

| Result | Modules (donor sites -> source-built sites) |
| --- | --- |
| clean (0) | `surfaceflinger` (14,365), `cameraserver` (8,399), `audioserver` (6,989), `libaudioprocessing` (20,805), `libaudioutils` (7,185), `libblas` (5,558), `libFFTEm` (7,972) |
| smaller, CPUID-dispatched variants remain | `libjxl` 37,921 -> 19,387, `libjpeg` 7,447 -> 3,162, `libyuv` 13,158 -> 1,679, `libstagefright` 10,730 -> 1,459, `libcrypto` 28,181 -> 5,577 (already a replaced component), `libinput` 6,551 -> 471, and a 634-site BMI2 group shared by `libsnapshot`, `libbpf`, `update_engine` and `simpleperf` |

The seven clean modules are now replacement components (policy, candidate script, bundle contract, assembly
inputs, consumer build list, tests). Their whole dependency closure also builds from source, so the pipeline's
ELF closure check decides at the sealed run whether mixing them with the remaining donor libraries resolves.
The vendor copies of `libaudioutils`, `libyuv`, `libjpeg` and the CPUID-dispatched group are not replaced yet;
they need the dispatch-gating evidence from the first-boot counters.

### 7-N8. Precompiled `oat`/`odex` files

All 83 audited `oat`/`odex` files (framework boot images, `desktop-services`, apps) carry the feature bitmap
`0x3f` (SSSE3, SSE4.1, SSE4.2, AVX, AVX2, POPCNT), because the donor product pinned an AVX2 CPU variant. The
decoded code contains 265 AVX2 sites in 8 of them (boot image `boot.oat` 44, `boot-framework.oat` 36,
`boot-core-icu4j.oat` 48, `desktop-services.odex` 42, `KeyChain.odex` 80). The runtime does not reject an
`oat` file for a feature mismatch, so they load, and those sites are handled by the kernel emulator.

Every dexopt the device runs itself reads `dalvik.vm.isa.x86_64.features` through `artd`. The variant
`generic` is not a known ART x86 variant (no AVX at all, plus a warning per run), so the product now pins the
Jaguar feature set explicitly: `ssse3,sse4.1,sse4.2,avx,popcnt`, with no AVX2. The property is declared in
`device.mk` and in the native property authority, which replaces any donor value.

### 7-N7. Berberis from source

The tree's `frameworks/libs/binary_translation` has guest state and proxy-library definitions for arm64, but
its interpreter and lite translator exist only for riscv64 (`cpu_emulation/interpreter/riscv64`,
`cpu_emulation/lite_translator/riscv64_to_x86_64`), and `runtime/arm64_to_x86_64` holds a single test file.
The ARM64 guest frontend is therefore not available as source, and the translator for this product remains the
prebuilt `libndk_translation.so` (BMI2 sites rewritten, AVX2 sites handled by the kernel emulator). The
`riscv64_to_x86_64` Berberis modules are out of scope. N7 is closed as blocked by missing source, with this
evidence.

### 7-N9. Static AVX2 rewrite of closed libraries

Closed libraries cannot be rebuilt for Jaguar, and every AVX2 instruction in them costs a kernel emulator
trap. `scripts/boot28_ndk_isa_rewrite.py` rewrites BMI2 and AVX2 sites ahead of time, in one pass, with
three outcomes per site:

| Outcome | Condition | Mechanism |
| --- | --- | --- |
| in place | the instruction has a bit-identical AVX encoding: `vextracti128`, `vinserti128`, `vperm2i128`, `vbroadcasti128`, `vpbroadcastd/q` loads, `vpblendd`, `vpand/vpandn/vpor/vpxor` (as `vandps...`), `vpunpck{l,h}{dq,qdq}` (as `vunpck{l,h}{ps,pd}`) | opcode byte and pp bits patched where the instruction sits, any length |
| stub | at least five bytes: lane-wise integer ops, widening moves, broadcasts, `vpermq/vpermpd`, `vpblendvb`, `vpmovmskb`; and, as scalar loops over a spilled stack copy with flags and scratch registers saved, `vpermd/vpermps`, the variable shifts `vpsllv/vpsrlv/vpsrav` and `vpmaskmovd/q` | `jmp rel32` to a stub in a new `PT_LOAD` (reusing `PT_NOTE`) that splits the operation into two 128-bit halves and jumps back |
| left | four-byte two-byte-VEX encodings, EVEX (AVX-512), gathers, 128-bit variable shifts and masked moves | unchanged; the kernel emulator handles them |

Stubs skip the red zone, spill only the temporary vector registers they need, never call out and leave flags
and general registers untouched (`vpmovmskb` saves and restores both). `boot28_ndk_avx2_selftest.py` runs every
stub next to the real instruction on the host's AVX2 unit with random register, memory, flag and red-zone
state (12,015 forms, 95,992 vectors, 0 mismatches, including rip-relative sources, `rsp`-based sources and
aliasing register choices). `boot28_ndk_isa_verify.py` re-checks a rewritten file site by site: patch bytes, jump
targets, padding, return addresses, rip-relative resolution, and that nothing else changed.

Pilot, `libcros_ml_core_internal.so` (113,431 BMI2/AVX2 sites): 20,186 in place, 60,688 stub, 32,557 left
(mostly four-byte encodings and EVEX); the independent ISA audit counts 142,746 unsupported sites before and
66,012 after, the remainder being AVX-512 paths that are dispatch-gated plus the left sites. Relocating the next
instruction to cover the four-byte sites needs a control-flow proof and waits for first-boot hit counters.

**Permanent pipeline stage (static recompiler).** The rewriter is no longer driven by a hand-picked file list.
`scripts/boot28_static_recompile.py` scans every regular x86-64 ELF in a partition tree (parallel, cached by file
hash and tool hash, a failed scan is an error and never a clean file), the system and vendor builders rewrite
every file that holds sites (`--jaguar-isa-rewrite-all`, passed by `build-boot28-eng-candidate.py` for `system`,
`vendor` and `GBVENDOR`), and each partition writes `jaguar-isa/static-recompile-ledger.json`. The G01 runner merges
the three ledgers into `static-recompile-ledger.json` in the run record and gates on it: no BMI2 instruction may
be left (every BMI2 form has a stub), and with `docs/BOOT28/static-recompile-baseline.json` present no file may
leave more sites for the emulator than the reviewed baseline allows. The baseline is written once from a reviewed
ledger (`boot28_static_recompile.py check LEDGER --write-baseline FILE`), so a new Ruby release that adds
emulator work shows up as a baseline diff in review instead of a silent runtime cost. A release needs no new
patches: the scan finds its files.

Not covered yet (open, N9): binaries inside nested containers (APEX payloads, APK `lib/` entries; most of the
GMS and Chrome code) need an unpack, rewrite, repack and re-sign step; the `product` and `system_ext` builders
have no rewrite hook yet; four-byte encodings and EVEX stay with the emulator until the next-instruction
relocation has a control-flow proof.

Pipeline wiring: `build-runtime-system-candidate.py --jaguar-isa-rewrite` (system partition, now covering
`libndk_translation.so`: 5,180 BMI2/AVX2 sites, 4,768 rewritten, 412 left) and
`build-ruby-vendor-candidate.py --jaguar-isa-rewrite` (both vendor partitions, `libcros_ml_core_internal.so`
and `libcamera_internal.so`: 11,137 sites, 6,637 rewritten). The rewritten file keeps the donor's owner, mode,
timestamps and SELinux label, and each candidate report lists input and output hashes and site counts.

### 7a. Gate re-alignment after service integration

Done once, after the last integration change and before the first gate run:

1. Re-derive each gate's inputs from the tree (device policy, service overrides, native services,
   kernel config) and compare with the inputs recorded for its earlier result.
2. Mark every earlier result whose inputs changed as superseded, keeping the old record and
   naming the change that superseded it. Results whose inputs did not change stay valid.
3. Rewrite the table in section 7: new native services add build and VINTF checks to R03; the
   changed service set changes the R04 audit scope (native services are Jaguar-built, so they
   leave the audit); the combined kernel changes G02 and everything signed after it (R05).
4. Re-seal the source lock, replay the CI steps locally, and only then relaunch the runner.

### 7b. Re-alignment record

Earlier results are kept; each is marked superseded with its reason.

| Earlier result | Status | Reason |
| --- | --- | --- |
| Earlier sealed G01 candidate | Superseded | Device policy, `device.mk`, vendor inputs, component policy and `init.boot28-ps4.rc` changed (native EC service, `crossystem` stand-in, camera package, status light). |
| Earlier ISA audit (first run) | Superseded | The decoder left about 755 MB of code undecoded. The complete re-audit replaces it; the original files are untouched. |
| Image audited for ARM64 | Superseded | Its system `build.prop` has `ro.dalvik.vm.native.bridge=0`, so the checker reports it not ready; the next candidate must pass the gate. |
| Kernel inputs (G02) | Changing | Two emulator patches and the camera fragment are not in any built kernel. |
| R05 signing | Pending | Depends on the rebuilt kernel. |
| Results whose inputs did not change | Stay valid | Source-parity and recipe checks pass locally. |

### 7c. Open work register

The single list of what is still open. Section 7d lists the items the trajectory change folds or adds (N1 to N8). Detail lives in the document named in the last column;
this table is what gets updated when an item closes. Nothing below has run on a PS4 unless it says so.

| ID | Item | Gate | Blocked by | Detail |
| --- | --- | --- | --- | --- |
| K1 | Apply `camera-uvc.fragment.config` in the combined kernel rebuild and confirm every option survives `olddefconfig` (the kernel build script refuses a config that changes mid-build, so merge in a separate step) | G02 | Rust binder decision (section 8) | `SERVICE-INTEGRATION.md` section 3 |
| K6 | Android userspace kernel options: `CONFIG_NETFILTER_ADVANCED` and the netfilter set `netd` programs (CONNMARK, MARK, TPROXY, QUOTA, OWNER, BPF matches), `CONFIG_PM_WAKELOCKS`; confirm each survives `olddefconfig` | G02 | K1 | section 2a |
| K2 | Build the kernel with the two emulator patches (`g02-isa-emu-addr-prefix.patch`, `g02-isa-emu-segprefix-vmovntdqa.patch`); both exist in the source tree only | G02 | K1 | `CPU-BASELINE.md` |
| K3 | Early logging: netconsole (decided). No kernel change: `NETCONSOLE`, `NETPOLL` and `SKY2` are already built in. Drivers read from source: `sky2` (Aeolia, Belize) and `mts` (Baikal), both built in. Remaining: add the printed `netconsole=` argument to `bootargs.txt` at bundle assembly, run the listener, keep the cable connected at power-on; confirm the interface name and that it stays up on the first boot | G03 | Bundle assembly (G1) | `NETCONSOLE.md` |
| K5 | Add `logging.fragment.config` (hung-task, soft-lockup, workqueue watchdog, pstore back ends) to the combined kernel rebuild and confirm every option survives `olddefconfig`. A pstore RAM region needs a memory map measured on the console before it can be named on the command line | G02 | K1 | `NETCONSOLE.md` (logging layers) |
| K4 | Re-sign and re-verify kernel-dependent stages with a new vbmeta digest | R05 | K1, K2 | section 7 |
| C1 | Camera hotplug test: ten plug/unplug cycles per USB controller with no provider restart. Not run; needs K1 built and booted | camera | K1, a UVC webcam | `SERVICE-INTEGRATION.md` section 3 |
| C2 | Add the external camera provider's vendor libraries to the pipeline artifact lists, from the first build's installed-files list, then rebuild once | G01 follow-up | First G01 build output | `SERVICE-INTEGRATION.md` section 3 |
| C3 | Camera acceptance device: the operator owns a generic USB (UVC) webcam; that is the device. The official PS4 Camera stays out of scope (needs a firmware-upload design). Closed | camera | none | section 8 |
| E1 | EC service: build it in Soong and run it; confirm `dumpsys`/binder calls for `getThermalInfos` and `setLedColor` on hardware | G03 | G01 build, PS4 boot | `SERVICE-INTEGRATION.md` section 2 |
| E2 | `crossystem` stand-in: confirm from the boot log that the boot HAL, oemlock and the rollforward rc line succeed; extend the key table only for a caller shown to need a key; confirm the meaning of the `oem_lock` value | G03 | PS4 boot | `SERVICE-INTEGRATION.md` section 2 |
| E3 | SELinux for the EC service and `crossystem`: add allow rules only from AVC records of a PS4 boot | G03 | PS4 boot | `sepolicy/vendor/README.md` |
| E4 | Status light: replace the orange stand-in with a red pattern measured on the PS4 (or a `ps4-led` change in the kernel rebuild); the driver defines no red | G03 | Hardware measurement | `SERVICE-INTEGRATION.md` section 2 |
| S1 | `storage_metrics_service` (restart-looped on the earlier boot): read the cause from the first boot log, then decide | R03 | PS4 boot | `SERVICE-INTEGRATION.md` section 2 |
| S2 | `misctrl` and `bert_collector`: owners located (system partition). `misctrl` has its 4 MB `misc` partition on the PS4 layout; `bert_collector` finds no ACPI BERT table and exits. Both recorded; first-boot log confirms exit status | R03 | PS4 boot (confirmation only) | `SERVICE-INTEGRATION.md` section 2 |
| S3 | First-boot confirmation for `touchpad-inhibitor`, `suspend_notification_service` (a ChromeOS `/dev/suspend_notifier`), `vendor.ec-battery-limits-setprop`, oemlock: each stays up or exits cleanly without restarting | G03 | PS4 boot | `SERVICE-INTEGRATION.md` section 2 |
| S4 | Java serviceability and desktop-services clients: read their error paths for the unsupported EC calls | R03 | none | `SERVICE-INTEGRATION.md` section 2 |
| S5 | Health HAL: confirm it reads `ps4-ac`/`ps4-battery` and that the vendor power-supply BPF program is built for the image | R03 | Assembled image | section 3 |
| P1 | CPU: AVX-512 dispatch gating for the 29 files inside APEX payloads (not read so far) and for `libtags_extractor_jni.so` (one instruction in what looks like embedded data) | R04 | Extraction of APEX payloads | `CPU-BASELINE.md` |
| P2 | CPU: validate the displacement-only gathers (harness change); check FMA handling of NaN, infinity and denormals | R04 | none | `CPU-BASELINE.md` |
| P3 | CPU: re-run the audit on the final image with the emulator inventory; no unexplained decline | R04 | Assembled image | `CPU-BASELINE.md` |
| P4 | CPU: choose static rewrites for hot sites from first-boot hit counters only | G04 | PS4 boot | `CPU-BASELINE.md` |
| A1 | ARM64: the next candidate passes `scripts/boot28-arm64-readiness.py` (the audited image does not) | R02C | Assembled image | `ARM64-READINESS.md` |
| A2 | ARM64: build a small test app from source with the NDK as a fixture script (not in the image); on the PS4, check the abilist, install it, run it, and confirm no `jaguar_isa: unhandled` line and no bridge tombstone | G03 | PS4 boot | `ARM64-READINESS.md` |
| G1 | Run the sealed G01 once (log under the G01 work directory), compute the new vbmeta digest, update `bootargs.txt`, flash the serial-verified SSD per the autonomy rules (no backups), operator boots, logs read from the SSD | G01, G03 | K4, operator | section 7. The SSD was wiped on operator instruction (signatures and both GPT areas zeroed, read back clean; data areas past the GPT were not overwritten). The flash writes the complete raw image, whose GPT comes from the cloned source image, then reads it back; confirm the secondary GPT header is moved to the end of the larger disk as in the earlier flash |
| G2 | Update `ruby-chromeos-platform-dependencies.md` and `HANDOFF.md` for the integrated state | docs | none | section 7 |
| G3 | Commit and open a draft PR (never push to main) after the full local CI replay passes; the lock must cover the new files | publish | Operator go-ahead | `docs/BOOT28/source-inputs.sha256` |

Ordering rule: the SSD flash (G1) is the very last step, after every other item here is done and the local CI replay is clean.

Operator decisions that block items above: whether to boot
the current flash first (section 8). The camera device is decided (C3).

### 7d. Trajectory changes

| Earlier item | Status | Reason |
| --- | --- | --- |
| Audit of the donor image as the only acceptance scope | Split | Files with a source module must pass with zero unsupported instructions; the exception list is accepted on dispatch gating, emulator validation and counters (section 0a, item 7). |
| P1 (AVX-512 gating of APEX files) | Folded | Becomes the GMS/Chrome exception audit (N6). |
| A1 (readiness gate) | Re-scoped | Berberis built from source (N7) is checked by the readiness script. |
| BMI2 binary rewrite of `libndk_translation.so` | Fallback | Used only if N7 fails. |
| EC, `crossystem` and the service triage (E1 to E4, S1 to S5) | Unchanged | Ruby's services are adapted, not removed; these stay on the critical path. |

New register items, in order of work:

| ID | Item | Blocked by |
| --- | --- | --- |
| N1 | Source-coverage map: match every audited file with unsupported instructions to a source module in the tree (installed-files list), ranked by instruction count | none |
| N2 | Exception list: GMS, Chrome and the closed Ruby libraries, with where each lives, signing, hardware needs | N1 |
| N3 | Build the top has-source files for Jaguar and feed them through the component policy (the existing replace mechanism, with its lock, tests and provenance rules) | N1 |
| N4 | R04 re-audit; every hit in a has-source file fixed in the build configuration | N3 |
| N5 | Vendor needs for the PS4 (Wi-Fi, Bluetooth, audio firmware), derived from the first boot log | PS4 boot |
| N6 | GMS and Chrome: dispatch-gating audit of their native libraries, signature check, first-boot counters, speed (page load, Play services idle) | N2, PS4 boot |
| N7 | Berberis from source for Jaguar; readiness checker on the result | none |
| N8 | Check that precompiled `oat`/`odex`/`vdex` files target a Jaguar-capable instruction-set variant; recompile them if not | none |
| N9 | Static rewrite of the donor binaries that the emulator still serves on a normal boot (SurfaceFlinger, `cameraserver`, `audioserver`, then the next ones by hit count); first-boot emulator counters set the order; goal is zero routine emulator hits | none | N5 |
| N10 | ART and JIT Jaguar check on hardware: the JIT's instruction-set features, `dex2oat` output and `libndk_translation` generated code contain no instruction outside the Jaguar set | none | N8 |
| R1 | Ruby-owned native library pilot with REA: `libcros_ml_core_internal.so` (identify the OpenCV/upstream parts versus closed glue; reconstruct the glue; reach L0 or record the level) | none |
| R2 | Reconstruction ledger per unit (REA obligation ledger and coverage) kept in the repo; sources kept in `work/` | R1 |
| R3 | Next units from the no-source pool in order of hit counters, starting with the other Ruby-owned libraries (`libcamera_internal`, `libdesktop_audio_effects_internal`) | R1, first-boot counters |

## 8. Decisions needed from the operator

1. Kernel line: ACK 6.18.21 is the line that booted and stays the target; the Android common mainline 7.3.0 port is not adopted.
2. Camera acceptance device: decided. A generic UVC webcam the operator owns; the official PS4 Camera is out of scope.
3. Whether the PS4 should be booted after the BPF candidate flash before the combined kernel rebuild (recommended: yes, the first logs shape workstreams B and E).
4. Netconsole: decided as the early log path (`NETCONSOLE.md`); the build machine accepts the inbound UDP.
