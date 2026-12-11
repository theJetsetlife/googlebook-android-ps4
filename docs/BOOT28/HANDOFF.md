# BOOT28 project handoff

Updated 2026-12-05. This is the current engineering handoff for Android 17 and the Googlebook Ruby desktop on PlayStation 4. It supersedes older status notes where they conflict.

## Current plan

Start from [PLAN.md](PLAN.md): one page with the operating principle (native first, static rewrite second, runtime
emulation last), every gate re-evaluated against the current pipeline, the critical path and the open work. New
since the sections below: the static recompiler as a build stage, the whole-image link gate, the GBLOG check, and
[incremental Ruby releases](INCREMENTAL-RELEASES.md) through a content-addressed store.

## December 7 — PS4 legacy present-fence capability installed

Source commit `96709eb35f812810bf8084f53ef52f0ac17d9de1` sets
`ro.vendor.hwc.drm.present_fence_not_reliable=true` in the PS4 product.
The legacy KMS sink completes presents synchronously and returns no present
fence. The saved hardware log contains repeated `Invalid present fence`
messages and its property dump lacks the capability flag. This change lets
the existing HWC3 service advertise that limitation. It does not establish a
fix for the separate ART `GetStringRegion` SIGSEGV in `system_server`.

Reproduce from the workspace root using the preserved display-fix input:

```bash
mkdir -p outputs/ps4-stability-fix
python3 - <<'PY'
from pathlib import Path
source = Path('outputs/boot28-display-fix/gbvendor/tree/build.prop')
key = 'ro.vendor.hwc.drm.present_fence_not_reliable'
lines = [s for s in source.read_text().splitlines() if not s.startswith(key + '=')]
Path('outputs/ps4-stability-fix/staged-build.prop').write_text(
    '\n'.join(lines + [key + '=true']) + '\n')
PY
fakeroot -- python3 work/googlebook-android-ps4/scripts/build-ruby-vendor-candidate.py \
  --source-gbvendor-image outputs/boot28-display-fix/gbvendor/GBVENDOR.img \
  --replacement build.prop=outputs/ps4-stability-fix/staged-build.prop \
  --avbtool /usr/bin/avbtool --fsck-erofs /usr/bin/fsck.erofs \
  --mkfs-erofs /usr/bin/mkfs.erofs \
  --output outputs/ps4-stability-fix/gbvendor --allow-fakeroot
cp outputs/ps4-stability-fix/gbvendor/vendor.erofs outputs/ps4-stability-fix/GBVENDOR.img
truncate -s 380633088 outputs/ps4-stability-fix/GBVENDOR.img
```

The source partition SHA-256 is
`bca0b29c53f38104c91798af96c072cbb046c1e7ef5138a6d2f2519fa4a98985`.
The rebuilt EROFS passed filesystem and metadata roundtrip checks. Its padded
GBVENDOR payload SHA-256 is
`095739cd2de26bde0ffcd2d3e8678a32721ced6b6631b6d2ede6265b014cb476`.
The authorized Toshiba HDD's GBVENDOR partition was backed up, written, and
read back with that same hash. The previous partition hash is
`48e11c09703238a6624f421167d3d0f39dd2bb980a1a0055cef92f9e7a6031b0`.
The receipt and backup remain local under `outputs/ps4-stability-fix/`.
GBVENDOR is raw EROFS without an AVB footer, so this change requires no AVB
metadata update. Activation and stability after this update await physical
PS4 boot testing. Generated images, backups, and user data remain outside Git.

## December 7 — no picture: screen-on waits on the wallpaper decode in AVX2-baseline libhwui

In `candidate024q-virgl-004` the display stays off. SurfaceFlinger has the virtio display (`QEMU Monitor`, 1280x800) with `powerMode=Off`; `card0-Virtual-1` is connected but disabled. Power manager is awake with policy `BRIGHT`, no lid, and a wake key changes nothing, but `mDisplayReadyLocked=false` and `mScreenOnEarly=false`. `debuggerd -j` on `system_server` shows the `PowerManagerService` thread in `PhoneWindowManager.screenTurningOn`, waiting for `WallpaperManagerService`'s lock. The lock holder is a binder thread decoding the default wallpaper (`WallpaperCropper.generateDefaultWallpaperCrop`), now in `libhwui.so` Skia `avx2::lowp::seed_shader` with 186 s of kernel time. The libz part is gone; the remainder is Skia.

Ruby's `libhwui.so` contains only the `avx2::` and `ml4::` raster-pipeline variants (from its `.gnu_debugdata` symbols). Skia was built with AVX2 as the baseline, so there is no SSE path to dispatch to on Jaguar, and every software-rendered pixel is emulated. This affects the PS4 too. The pinned AOSP tree has a `gb01_ps4` product with the `jaguar` arch variant (`-march=btver2 -mno-avx2 -mno-bmi2 -mno-fma`), whose Soong out directory now lives on the build drive; its ninja files still name the old out path, which a symlink at that path satisfies. `libhwui` for `android_x86_64_jaguar_shared` is being built from it. Its exports and JNI registrations must be compared with Ruby's before it can replace Ruby's copy, because Ruby's framework is not AOSP's.

## December 7 — interactive session networking and local storage

Interactive desktop sessions of `candidate024q-virgl-010` now run entirely from the host's internal NVMe. The base disk image (a sparse copy, `1ad6bbe5…`), the session overlay, the kernel (`1dc851f5…`), the initramfs and the QEMU firmware directory are copied there. The session command uses `-netdev user,restrict=off`, so the guest reaches the internet over virtio-net. Android reports the Ethernet network as `VALIDATED`, and an ICMP check to a public resolver succeeds. Android has no Wi-Fi in this session: the QEMU kernel has cfg80211/mac80211 but neither `virt_wifi` nor `mac80211_hwsim`, and QEMU has no Wi-Fi device. The recipe, its probe settings (`restrict=on`) and all images are unchanged, and probe evidence still runs offline.

## December 7 — QEMU absolute pointer for interactive sessions

Android's EventHub ignores the position from QEMU's USB tablet. It classes a device as a mouse only when it reports `BTN_MOUSE` with `REL_X`/`REL_Y`, and as a touchscreen only when it reports `BTN_TOUCH`; the tablet reports neither. With a relative PS/2 mouse instead, the Android cursor drifts away from the host pointer. `device/sony/ps4/qemu/abs-pointer-bridge.c` grabs the tablet and replays it through a uinput relative mouse. It pins the cursor at the origin, then emits the deltas that reach the tablet's absolute position. This uses Android's flat gain with `mouse_pointer_acceleration_enabled=0`: `calculateBaseGain(0) * 160 / 320 = 1.125` px per count at 1920x1080 and density 160. To verify, absolute events sent through QMP to (960,540), (100,900), (1800,60) and (1919,1079) were dispatched by Android at (959.6,540.0), (100.1,900.0), (1800.0,59.6) and (1919.0,1078.9). The bridge runs from `/data/local/tmp` as the shell user and changes no image; it is a QEMU session aid, not PS4 input support. `mouse_pointer_acceleration_enabled` is a per-user setting, so it must be cleared for every user, including users added later; with acceleration left on for user 11 the cursor drifted by several hundred pixels. The bridge also pins the cursor again after every 0.5 s pause, because Android can move the cursor on its own (for example on a user switch).

## December 7 — candidate024q-virgl-010: working, interactive desktop in QEMU (level 7, QEMU only)

`candidate024q-virgl-010` reaches a fully working Googlebook desktop under QEMU. The images are unchanged: system `a6153d99…`, gbvendor `8bed03f4…`, vbmeta `d183e985…`, disk `1ad6bbe5…`. It runs with kernel `boot28-qemu-android-base-rust-20261206-005` (bzImage `1dc851f5…`, `.config` `10cd4940…`), VirGL through `virtio-gpu-gl-pci`, and KVM with the strict profile's Jaguar CPUID.

After the setup wizard (check-in needs network; the test provisioned the device over ADB, see above), the desktop login screen showed the wallpaper and the "User", "Use as guest" and "Add user" options. Logging in as User loaded NexusLauncher. The desktop then showed the "Up next" widget, desktop folders (Productivity, Media, Messaging, Tips, Settings), the status bar and the taskbar (Google, Gemini, Chrome, Gmail, Calendar, Messages, YouTube, Photos, Files, Play). A tap on Files in the taskbar opened it within 9 s in a freeform window with minimize, maximize and close controls.

The viewing session used the distribution's QEMU 11.1.4, because the pinned 11.1.3 build has no GTK display (`-display gtk,gl=on`, VNC removed because GTK GL cannot share its context with it). Its USB tablet was removed, so the pointer drives the PS/2 mouse, which EventHub classes as `CURSOR`. On the build drive, the exact candidate, kernel and `.config`, initramfs, QEMU command lines, recipe, logs and screenshots are kept together in `preserved/desktop-working-candidate024q-virgl-010-2026-12-07/`.

Limits: this is QEMU with VirGL on the host GPU, not Liverpool, and KVM does not enforce the Jaguar ISA. Strict TCG (009) rendered the same UI but hit ANR deadlines. Nothing here is PS4 hardware evidence.

## December 7 — candidate024q-virgl-010 (jaguar-cpuid-kvm): the setup wizard is interactive

The rebuilt `candidate024q-virgl-010` reproduced all four of 008's image hashes. Under `jaguar-cpuid-kvm` it reached boot completion in about 23 minutes. The guest disk sits on the USB build drive with `cache=none`, so the cold boot was I/O-bound. PackageManager spent 324 s scanning 317 system packages with no package cache. The system_server watchdog killed the first system_server at about 900 s, and the restarted one completed boot. Early in system_server, a WTF raised before `dropbox` was published re-entered itself about 295,000 times within a minute.

Over VNC, the setup wizard rendered and answered `input tap` within 5–15 s. Tapping next showed the wizard's "Low battery" dialog: QEMU has no battery, so it reports level 0. With `dumpsys battery set` overrides, the wizard went through the language picker (English), the region picker (United States) and the "Set up using another device" page (skipped). It then stopped on "Getting your device ready", which needs Google check-in, and the probe network is isolated. The evidence frames are in the candidate's `evidence/` directory on the build drive. To reach the launcher, the test session set `device_provisioned` and user 10's `user_setup_complete` over ADB. This is a runtime setting for offline testing, not an image change.

## December 7 — candidate024q-virgl-009 frames; a full build drive corrupts an input silently

Over VNC, `candidate024q-virgl-009` (strict Jaguar TCG) showed the Ruby setup wizard's welcome page fully rendered, then SystemUI's status bar (clock, date, notification, network and battery icons). An `input tap` on the next button reached the wizard (`input_interaction`), which advanced the greeting after 52.9 s. That delay exceeded the input-dispatch deadline, and system_server ANR dialogs followed. EventHub classes QEMU's USB tablet only as a rotary encoder (ABS_X/Y and BTN_MOUSE, no BTN_TOUCH, no REL_X/Y), so VNC pointer clicks never reach apps; the probe's `--pointer ps2-mouse` routes them to a relative mouse instead.

The first `candidate024q-virgl-010` build ran with about 2.7 GB free on the build drive. Its system tree held a truncated `system/apex/com.google.android.tethering.apex` (18,201,367 of 18,223,104 bytes, unreadable as a zip), and the extraction step still reported success. The recipe's expected system hash caught the divergence. `build-boot28-candidate.py` now refuses to start a step without its free-space allowance (`STEP_FREE_GIB`) on the work filesystem.

## December 7 — candidate024q-virgl-008/009: wake lock holds; reading the real scanout

`candidate024q-virgl-008` held its wake lock and stayed up past boot completion (about 17 minutes). The setup wizard rendered 2,563 frames through Skia on OpenGL, every one of them janky under TCG. SystemUI's KeyguardService took 212 s to bind, which produced an ANR dialog. Two capture paths gave no image of the display. First, `screencap` returned a single flat colour: white with the display on, black after the display turned off and back on. Second, QMP `screendump` reports "no surface" while the guest scans out a VirGL texture under egl-headless. `candidate024q-virgl-009` builds byte-identical images and adds `--vnc-socket` to the probe. egl-headless copies each flushed scanout into the surface it serves over VNC, and `scripts/capture-boot28-vnc.py` saves that as PNG; it can also send pointer clicks.

## December 7 — candidate024q-virgl-007: no app aborts; the session dies in idle suspend

With the frame-info fix, `candidate024q-virgl-007` reached boot completion with no `libhwui` aborts. The only tombstones were the Bluetooth stack failing to find HCI hardware. The windows (setup wizard, status bar, an ANR dialog for SystemUI) reached `HAS_DRAWN`, and SurfaceFlinger composited them. At 1,401 s the desktop's idle policy suspended the guest to RAM (`PM: suspend entry (deep)`). After resume, SurfaceFlinger's RenderEngine, the gralloc allocator's binder thread and the ext4 journal thread were blocked in D state on the virtio-gpu control queue and the virtio block queue, and the xHCI controller reported a resume error. QEMU then showed no active scanout and `screencap` hung. `candidate024q-virgl-008` installs `device/sony/ps4/qemu/init.boot28-qemu-awake.rc` (QEMU only) in place of the earlier QEMU rc; it adds a kernel wake lock for the session. Suspend and resume on the PS4 remain to be validated separately.

## December 7 — candidate024q-virgl-006: display on; apps abort on first draw (frame-info size)

With the Ruby-contract Jaguar `libhwui`, `candidate024q-virgl-006` brought up zygote and `system_server` with no JNI aborts, reached `sys.boot_completed=1` about 15 minutes after start (strict Jaguar TCG, `ro.hw_timeout_multiplier=4`), and focused the desktop setup wizard. The screen-on path is no longer blocked: `mScreenState=ON`, `mDisplayReadyLocked=true`, and `screencap` returns a 1280x800 frame. Before, it failed with "Display output is not active". The frame is plain white because SystemUI and the setup wizard abort on their first draw in `ThreadedRenderer_syncAndDrawFrame` with "Mismatched size expectations, given 15 expected 14". Ruby's `android.graphics.FrameInfo` has an `ANIMATION_COUNTER` slot at index 14 (15 UI-thread entries), and `FrameMetrics.Index` shifts by one to `FRAME_STATS_COUNT=26`. Patch 0017 adds `FrameInfoIndex::AnimationCounter` to match. The 50 `libhwui` objects that include `FrameInfo.h` were recompiled from the ninja graph's own commands and relinked; that library is `candidate024q-virgl-007`'s.

## December 7 — Jaguar libhwui and Ruby's JNI contract (candidate024q-virgl-005)

A Jaguar `libhwui.so` built from the pinned tree (`gb01_ps4`, `jaguar` variant) has an AVX1 Skia baseline (`avx::`) with the AVX2 and AVX-512 variants reached only through CPUID dispatch. After patch 0017's first three changes, its SONAME, DT_NEEDED and 168 exported symbols match Ruby's copy. Every C++ import resolves in Ruby's libraries. In `candidate024q-virgl-005` (004 plus this library), zygote then aborted in `register_android_graphics_Bitmap`: Ruby's `framework.jar` has no `Bitmap.nativeCopyAshmemConfig`. Ruby's framework is built from newer, non-public source, and public AOSP `main` still has the old declarations. Comparing the native declarations in Ruby's `framework.jar` with this library's registration tables, and Ruby's bytecode for the callers, found differences in five classes:
- the `Bitmap` constructor and parcel natives;
- the `ImageDecoder` constructor and `nDecodeBitmap`, which now takes packed option flags;
- the rotation flag in `RenderNode.PositionUpdateListener.callPositionChanged2`;
- the `HardwareRenderer` OOPR natives;
- one `Paint` overload.

Patch 0017 now implements Ruby's contract for all of them. With the patched source, all 968 registered natives and all 122 Java field and method lookups exist with the same signatures in Ruby's `framework.jar`, and every Ruby native in those classes is registered. This is a static check; the next candidate boots the rebuilt library.

## December 7 — candidate024q-virgl-004: stable boot completion, Ruby setup wizard focused

With the Jaguar `libz.so` (verified in the guest by hash `35ca4721…`), `candidate024q-virgl-004` reached `sys.boot_completed=1` with `system_server` on a single pid (1500) throughout: no watchdog kill for the first time. `dumpsys window` reports `mCurrentFocus` and `topResumedActivity` as `com.google.android.desktop.setupwizard/.user.DesktopWelcomeActivity`, Ruby's own first-run screen, on user 10. Evidence level: QEMU (strict Jaguar TCG, virgl host GPU), not hardware. Display content is not yet verified: `screencap` returns a blank white image and QMP `screendump` reports that the display output is not active, so acceptance level 7 (Ruby interactive) remains open.

The emulator's sample log (`jaguar_isa: total=… kind=… comm=…`, one line per 2^20 emulated instructions) ranks the remaining offenders in run 003: `kind=5` (AVX-VNNI `vpdpwssd`, libz) in `TextureLoadThread` and `dex2oat64` led; `kind=18/19` (ADCX/ADOX) in `system_server` and `kind=14-16` (SHA) in GMS and NetworkWatchlist match Ruby's BoringSSL inside the APEXes, which Candidate 025 replaces; `kind=100/101` (BMI2, AVX2) remain spread across processes.

## December 7 — the post-boot watchdog is Ruby's AVX-VNNI zlib

`candidate024q-virgl-003` applied `ro.hw_timeout_multiplier=4` (verified with `getprop`), so the watchdog timeout became 240 s. `system_server` still died: the display thread waited more than 240 s in `WallpaperManagerService.notifyScreenTurningOn`. The ANR dump in `/data/anr` (read over root ADB) shows the lock held by a binder thread in `WallpaperCropper.generateDefaultWallpaperCrop`, decoding the default wallpaper PNG, with its top frame in `libz.so` `adler32_simd_`. That thread had used 182 s of kernel time against 10 s in user mode, the signature of instructions trapping into the kernel's Jaguar emulator.

Ruby's `libz.so` contains 248 instructions Jaguar lacks. The Adler-32 loop uses `{vex} vpdpwssd` (AVX-VNNI): zlib's source has SSSE3 intrinsics behind an SSSE3 CPUID check, which Jaguar passes, but Ruby's compiler fused them into AVX-VNNI. This affects the PS4 as well as QEMU. `scripts/build-jaguar-libz.py` builds AOSP `external/zlib` (revision `8731e676`) with NDK r30, API 37, `-march=btver2` and the `Android.bp` definitions. The result has 0 non-Jaguar instructions, the same SONAME, `DT_NEEDED` and exported symbols (Ruby's extra `__llvm_fs_discriminator__` is a compiler marker), and rebuilds byte for byte (`35ca4721…`). `candidate024q-virgl-004` installs it.

## December 7 — authenticated root ADB over vsock; timeout scaling via init_rc

After the host rebooted into a kernel whose `vhost_vsock` module is installed, `candidate024q-virgl-002` booted with `--adb-vsock-cid 3`. `adb connect vsock:3:5555` gave an authorized device (`product:ruby model:Lenovo_Googlebook_15`) and `adb shell id` returned `uid=0(root) ... context=u:r:su:s0` using the probe's public key. That is acceptance level 5 (authenticated ADB and runtime diagnostics) under strict Jaguar QEMU TCG. Kernel 005 has `CONFIG_VIRTIO_VSOCKETS=y`; Ruby's `vmw_vsock_virtio_transport.ko` from `system_dlkm` is rejected by this kernel as expected.

The same run reached `sys.boot_completed=1` only after three `system_server` watchdog kills (main thread twice, `android.io` once) and no other fatal exception. The file added to GBVENDOR was never read: Ruby boots with `androidboot.init_rc=/oem/init.gbrunch.rc`, and that upstream gbrunch file imports a fixed list of 50 of the 71 rc files in `/vendor/etc/init`. So `ro.hw_timeout_multiplier` stayed unset.

`candidate024q-virgl-003` (disk `1f9b6855…`) replaces 002. Its `init.boot28-qemu.rc` imports `/oem/init.gbrunch.rc` unchanged and adds the `ro.hw_timeout_multiplier` action. The probe boots it with `--init-rc /vendor/etc/init/init.boot28-qemu.rc`. No PS4 file changes.

## December 6 late night — ashmem in QEMU; watchdog timeouts under TCG

With kernel 005 (`1dc851f5…`), `candidate024q-virgl` reached `sys.boot_completed=1` again, `/dev/ashmem` exists and the `ashmem_create_region failed` errors are gone (probe r6). `system_server` was still killed twice by its 60 s watchdog after boot: once with the main thread waiting for the package manager lock, once with the display thread waiting for the `WallpaperManagerService` lock. These are lock waits made long by TCG emulation, not crashes.

AOSP scales the watchdog and other hardware timeouts by `ro.hw_timeout_multiplier` for slow virtual platforms; Cuttlefish sets it from `androidboot.hw_timeout_multiplier` in vendor init. `candidate024q-virgl-002` (recipe `docs/BOOT28/recipes/candidate024q-virgl-002.json`, disk `9f773d14…`) adds the QEMU-only vendor init file `device/sony/ps4/qemu/init.boot28-qemu.rc` to do the same (the vendor tool gained `--addition`, which gives a new file its parent directory's SELinux label), and the probe gained `--hw-timeout-multiplier`. The system and vbmeta images reproduce Candidate 024q's exactly. Not yet booted.

Next actions:

1. (Done 7 December, see above: 002 booted, the multiplier was not applied; 003 replaces it.)
2. (Done 7 December: authenticated root ADB over vsock.)
3. Look for the Ruby desktop (level 7): focused window, `screencap`.
4. Boot Candidate 025 (re-signed APEXes) the same way.
5. Apply `googlebook/kernel-config/android-base-fix.config` and the Rust/ashmem settings to the PS4 kernel as a new config file; build with the clang 21 toolchain in `googlebook/kernel-config/README.md`.

## December 6 night — first Android boot completion (QEMU, strict Jaguar profile)

`candidate024q-virgl` with QEMU kernel `boot28-qemu-android-base-20261206-004` (`65db469b…`, Android base config fragment applied), `--virtio-gpu-gl --grow-userdata-gib 16 --uart-logcat` reached `sys.boot_completed=1` at 1004.5 s kernel time under the strict family-22 Jaguar TCG profile: init processed the `sys.boot_completed=1` actions, SurfaceFlinger logged `Boot is finished (899903 ms)` and `boot_progress_enable_screen` fired, with `system_server` on a single pid throughout. Evidence level: QEMU only, with a QEMU-only graphics stack (virgl on the host GPU). Not PS4 hardware evidence.

After boot completion `system_server` was killed once by its watchdog: `Blocked in handler on display thread (android.display) ... ActivityManager`, with ActivityManager waiting for a lock in `WallpaperManagerService.dispatchKeyguardCommand`. In the same period apps that fall back to ashmem fail (`ashmem_create_region failed for bitmap`, SetupWizard `Failed to create shared Bitmap`): libcutils uses memfd only for apps whose target SDK meets its minimum, and `/dev/ashmem` does not exist because ACK 6.18's ashmem is written in Rust. QEMU kernel `boot28-qemu-android-base-rust-20261206-005` (bzImage `1dc851f5…`) enables `CONFIG_RUST` and `CONFIG_ASHMEM` (`ashmem_rust: Using Rust implementation` at boot). It is built entirely with AOSP prebuilts: clang 21 (`clang-r563880c`), rustc 1.93.1 and bindgen 0.72.0 with libclang from the same clang 21. Rust needs `GENDWARFKSYMS` because `MODVERSIONS` is set, and gendwarfksyms needs LTO off. Bindgen 0.72.0 with libclang 22 or newer emits empty structs for types mentioned before their definition, so newer clangs cannot be used; details are in `googlebook/kernel-config/README.md`. With this kernel every applicable option of android-base.config is set. Bluetooth crash-loops because QEMU has no Bluetooth HAL hardware.

## December 6 evening — virgl clears the watchdog; /data size and CONFIG_NET_KEY were next

QEMU-only variant `candidate024q-virgl` (recipe `docs/BOOT28/recipes/candidate024q-virgl.json`) replaces the GBVENDOR Mesa with a build that adds the Gallium `virgl` driver. With `--virtio-gpu-gl` (QEMU `egl-headless`), SurfaceFlinger reports `renderer: virgl (AMD Radeon Graphics (radeonsi ...))` and `OpenGL ES 3.2 Mesa 26.3.1`; the softpipe-driven `system_server` watchdog loop is gone and `system_server` reaches `startOtherServices`.

Two further blockers, both found through the UART shell and logcat written to `/data/local/tmp` (probe `--uart-logcat`, collected from the overlay after the run):

- **`/data` full on first boot.** `preloads_copy.sh` (cppreopts) copies 3.7 GB of AICore model files into `/data/preloads/aicore`; the release image's blank `userdata` is 4 GiB and is formatted at that size. SettingsProvider then cannot create its database and `system_server` dies. A Googlebook install grows userdata to the disk; the probe's `--grow-userdata-gib` does that in the run's overlay. A PS4 installer must size userdata to the drive.
- **`CONFIG_NET_KEY` missing.** `NetworkStatsService` calls `synchronizeKernelRCU`, which opens an `AF_KEY` socket; with `NET_KEY` off it fails with `-97` and `system_server` crashes (`FATAL EXCEPTION IN SYSTEM PROCESS: MobileDataStatsHandler`). It was the only fatal exception in a 26 MB logcat. `scripts/check-android-kernel-config.py` compares a config with Android's `android-base.config`: `googlebook/ack-build28.config` (the PS4 kernel) and the QEMU kernels miss 64 applicable options. `googlebook/kernel-config/android-base-fix.config` is the merge fragment; QEMU kernel `boot28-qemu-android-base-20261206-004` (bzImage `65db469b…`) applies it on top of the vsock kernel. `ASHMEM` stays off because ACK 6.18's ashmem needs `CONFIG_RUST` and no kernel Rust toolchain is installed. The PS4 kernel needs the same fragment.

Candidate 025 (`docs/BOOT28/recipes/candidate025.json`) repacks the seven BoringSSL-carrying APEXes with the btver2 build and development keys; it builds reproducibly (disk `3d44126a…`) and is not yet booted.

ADB over QEMU user networking still does not connect: the probe now configures `eth0` through the kernel `ip=` argument, but Android's policy routing has no rule for an interface netd does not manage, so replies never leave the guest. vsock needs the host to reboot into its installed kernel.

## December 6 later — Candidate 024: SHA-NI load gone; softpipe composition and unconfigured eth0 block QEMU boot

Candidate 024 (system BoringSSL replaced by the btver2 build) cut emulated instructions about sevenfold and reaches `system_server`; it is rebuilt byte for byte by `scripts/build-boot28-candidate.py` from `docs/BOOT28/recipes/candidate024.json`. Diagnosed through Ruby's `apgetty` shell on the UART (`--serial-input-fifo`):

- **Watchdog cause is software composition, not crypto.** SurfaceFlinger reports `renderer: softpipe` (Mesa 26.3.1). The QEMU diagnostic GPU is `virtio-gpu-pci` without VirGL and the project Mesa build contains only `radeonsi,softpipe`, so composition runs on Mesa's reference rasterizer. `RenderEngine` stays runnable (about 145 s CPU by 200 s), HWC3 `onVsync` one-way callbacks back up until SurfaceFlinger's binder buffer is full, and the `system_server` watchdog kills it every ~155 s. On PS4, `radeonsi` is the intended driver; this is a QEMU-environment limit. Next: a QEMU-only Mesa variant with `virgl` and a `--virtio-gpu-gl` run.
- **ADB `offline` is unconfigured networking.** `adbd` listens on `tcp:5555` and `vsock:5555`, but `eth0` stays DOWN without an address, so QEMU user-network forwarding has no guest endpoint. Next: a `vhost-vsock-pci` device and `adb connect vsock:<cid>:5555` (probe `--adb-vsock-cid`). The QEMU diagnostic kernel had `CONFIG_VSOCKETS` off; `boot28-qemu-virtio-gpu-rng-vsock-20261206-003` (bzImage `ec0355a2…`, .config `801c6cc2…`) is the same tree with only the vsock options enabled. Its first run stopped at QEMU start: the host's running kernel has no loadable `vhost_vsock` module (its module tree was replaced by a kernel package update), so the host needs a reboot into the installed kernel.
- **Seven APEXes carry Ruby's baseline BoringSSL** (`adbd`, `bt`, `configinfrastructure`, `conscrypt`, `ondevicepersonalization`, `tethering`, `wifi`; libcrypto `dc4f7362…`). The guard scan reports 98 baseline exported functions in it. Not yet shown to execute in this boot; it remains a Jaguar compatibility defect to fix.

## December 6 — Candidate 023: camera loop cleared; Ruby libcrypto's SHA-NI baseline starves the boot

Report: [`candidate023-ps4-platform-overlay-2026-12-06.json`](reports/candidate023-ps4-platform-overlay-2026-12-06.json).

- **Camera fix confirmed under QEMU.** Neither camera provider starts and there
  are no SIGSEGVs.
- **New blocker: SHA-NI emulation cost.** Ruby's `libcrypto.so` calls its SHA-NI
  SHA-256 routine with no CPUID test, and the BoringSSL FIPS integrity HMAC runs
  at every library load. 56 of 57 trapped instruction offsets match that library.
  First-boot `cppreopts.sh` spawns `cp`, `mv`, `fsync` and `log` once per file, so
  the guest was starved: Binder calls took 16 to 24 s, `servicemanager` died of
  SIGPIPE at 581 s, and its `onrestart` chain tore the framework down. The
  project's btver2 BoringSSL build tests CPUID first, and all system consumers'
  imports resolve against it, so Candidate 024 restores it.
- **ADB gate corrected.** Ruby's user `/product/build.prop` overrides
  `ro.build.type` to `user` after the userdebug system sets it, so the PS4 ADB
  script now gates on `ro.debuggable` only. Authentication is unchanged.

## December 5 late — Candidate 022 reaches System Server; camera crash loop is the next blocker

Candidate 022 with a DRM device attached reaches acceptance gate 6 under strict
Jaguar QEMU TCG: ART, Zygote and `system_server` all initialize. Candidate 023 is
assembling to clear the next blocker. Reports:
[`candidate022-ruby-rust-restore-2026-12-05.json`](reports/candidate022-ruby-rust-restore-2026-12-05.json),
[`ruby-chromeos-platform-dependencies.md`](ruby-chromeos-platform-dependencies.md).

- **The graphics allocator failure was absent hardware, not a defect.** With
  `virtio-gpu-pci` attached, `vendor.graphics.allocator` exits 1 zero times
  (42 times without it) and serves `IAllocator/default`. SurfaceFlinger then
  starts, selects a 60 Hz mode and sets power mode 2, and Zygote starts once and
  is never killed. Ruby's `libminigbm_gralloc.so` probes `/dev/dri/renderD128+`
  then `/dev/dri/card0+` and stores a null driver when every `drv_create` fails;
  its `onrestart restart surfaceflinger` is what produced the earlier cycling.
  This is virtio graphics and says nothing about Liverpool or Gladius.
- **`system_server` runs** and resolves memtrack, power, light and system-suspend
  HALs. QEMU-tested only.
- **Boot completion is blocked by Ruby's camera providers.** Both crash in
  `cv::HWFeatures::initialize()` inside GBVENDOR `libcros_ml_core_internal.so`
  (OpenCV 4.13.0), which calls `cv::error(-215)` and then writes through a null
  pointer. The compiled baseline requires AVX2 and FMA3; Jaguar has neither. The
  tombstone backtrace places the failure in `linker64 call_constructors` during
  dynamic linking, so the library loads at process startup and camera presence is
  irrelevant. At 753 s init reported the provider "exited 4 times before boot
  completed" and began tearing the boot down, so this crash loop is a
  boot-completion blocker. This corrects the Candidate 011 "AVX baseline" note.
  `OPENCV_SKIP_CPU_BASELINE_CHECK` is deliberately not used: the kernel ISA
  emulator covers only `VPERMPS` and the `VBROADCASTSS/SD/F128` lane moves, not
  the AVX2 integer instructions this library uses, so suppressing the check would
  convert a clean error into SIGILL. Candidate 023 marks both providers
  `disabled` while leaving them declared and startable by name; camera support is
  externally blocked pending a Jaguar-compatible build of a proprietary library.
- **Authenticated ADB was blocked by a ChromeOS firmware dependency.** Ruby's
  `/vendor/bin/init.adbd-killer.sh` reads the GBB ADB guard with
  `futility gbb --get --flash --flags`. PS4 has no ChromeOS firmware, so
  `ro.vendor.adbd.unsafe` is never set, `service.adb.listen_addrs` stays
  `tcp:localhost:5555`, and adbd binds only to the guest loopback where QEMU host
  forwarding cannot reach it (`authorized=false`, 0 observations).
  `device/sony/ps4/vendor/init.adbd-killer.sh` keeps the vendor's property
  contract and replaces only the firmware read; `ro.adb.secure=1` and the staged
  `/product` `adb_keys` still gate access. Regression test:
  `tests/test_ps4_adbd_killer.py`.
- **Open: heavy SHA-NI emulation.** The kernel Jaguar emulator counted over 159
  million emulated instructions by 515 s, dominated by `SHA256RNDS2`,
  `SHA256MSG1` and `SHA256MSG2` in ordinary processes (`cp`, `log`, `init`,
  `netd`), plus AVX-VNNI in a texture thread. Ruby's restored `libcrypto.so`
  contains 56 SHA-NI instructions in the BoringSSL FIPS module region, but the
  faulting instruction pointers are not yet attributed to a mapping; that needs
  `/proc/<pid>/maps` over ADB. AVX2 in the same library is not emulated, so AVX2
  dispatch appears correct while the SHA-NI path is reached. Performance cost on
  physical Jaguar is unmeasured.
- **Open: `/vendor` is mounted directly on `GBVENDOR` with no dm-verity**, and
  vbmeta carries no GBVENDOR descriptor (53 retained descriptors cover boot,
  init_boot, product, pvmfw, system, system_dlkm, system_ext, vendor,
  vendor_boot, vendor_dlkm). That is why the Candidate 023 vendor overlay needs
  no re-signing, and it is a development-configuration gap to close before any
  production claim.
- **Tooling:** `scripts/build-ruby-vendor-candidate.py` now accepts
  `--allow-fakeroot`, matching `build-runtime-system-candidate.py`, so an
  unprivileged cleanroom host can repack the vendor EROFS; the metadata
  round-trip passed and SELinux labels, modes and ownership were preserved.
  `scripts/run-boot28-qemu-probe.py` now rejects an output path too long for a
  108-byte UNIX socket before creating anything, which silently aborted one run.

## December 5 late — Candidate 022 clears the casefolding blocker

Current candidate: Candidate 022 (`candidate022-ruby-rust-restore`, SHA-256 `f2781645e893ce14c6c46198ccc56dfa608de93e9990ae0ee252b3e4034ab5eb`). Report: [`reports/candidate022-ruby-rust-restore-2026-12-05.json`](reports/candidate022-ruby-rust-restore-2026-12-05.json).

- Cause of the Candidate 020 hang: `casefolding_remover` failed dynamic linking (exit 1), so `ro.casefolding.adjusted` was never set and init's untimed `wait_for_prop` blocked post-fs-data. Ruby's Rust objects and the pinned AOSP rebuilds (rustc 1.93.1) disagree on v0 crate disambiguators. The pinned tree cannot rebuild Ruby's prebuilt Rust consumers, so Candidate 022 restores Ruby's own coherent set: 60 files (55 Rust dylibs, `aconfigd-system`, `prng_seeder`, `keystore2`, `libcrypto.so`, `libssl.so`) byte-identical from the locked Ruby system partition.
- QEMU-tested, strict Jaguar TCG, no GPU device (600 s): `casefolding_remover` exits 0, post-fs-data completes, and keystore2, apgetty, Zygote, SurfaceFlinger and adbd start. No SIGILL, unhandled Jaguar instruction or panic.
- Earliest remaining failure: Ruby's minigbm `vendor.graphics.allocator` exits 1 with no `/dev/dri` node; its `onrestart` cycles SurfaceFlinger and Zygote (42 cycles), and `system_server` is not reached. Ruby's minigbm includes `amdgpu` and `virtio_gpu` backends, so the next diagnostic run attaches virtio-gpu (userspace diagnostic only, not Liverpool validation).
- Camera providers (`camera-provider-2-7-legacy-wrapper`, `camera.provider-usb`) SIGSEGV repeatedly. Statically, the OpenCV 4.13.0 baseline compiled into GBVENDOR `libcros_ml_core_internal.so` requires AVX2 and FMA3, which Jaguar lacks. That corrects the Candidate 011 "AVX baseline" note. The runtime banner still needs logcat.
- Candidate 021 (`candidate021-casefold-diagnostic`) is incomplete (assembly interrupted, no `candidate.json`) and was never booted; it is preserved, not superseded by inference.
- Reproducibility gap (open): the audited PS4 kernel config sets `CONFIG_EXTRA_FIRMWARE` (Liverpool/Gladius amdgpu, MT7668 and Marvell Wi-Fi, regulatory.db) with `CONFIG_EXTRA_FIRMWARE_DIR` pointing at a workstation directory that no longer exists. The firmware is proprietary and must not enter Git; it needs to become a documented, checksum-locked external input with a portable directory variable. The QEMU-only diagnostic kernel `boot28-qemu-virtio-gpu-rng-20261205-002` clears `CONFIG_EXTRA_FIRMWARE` (QEMU emulates none of that hardware) and adds `CONFIG_DRM_VIRTIO_GPU=y` and `CONFIG_HW_RANDOM_VIRTIO=y`; it is never a PS4 deployment kernel.
- Candidate 022 already carries the ADB-staged product image (`candidate012-product-004`), so authenticated ADB over the loopback-forwarded port is the next diagnostic step.

## December 5 continuation — corrected Jaguar CPU profile and Candidate 017 blocker

The strict QEMU CPU profile now uses the Aeolia evidence sample's AMD Family 22, Model 17, Stepping 3 identity and enables AES-NI/PCLMULQDQ. The local `Console Hacking 2015: Penguins on Aeolia` dump reports AES, PCLMULQDQ, AVX, F16C, BMI1 and XSAVEOPT, while AMD's GDC 2024 Jaguar matrix and LLVM's `btver2` table corroborate the Jaguar feature baseline. InstLatx64 independently lists Sony PS4 Jaguar as `00710FXX`, without a linked detailed dump. This remains one console sample, not an all-SKU guarantee. QEMU TCG cannot expose `fxsr-opt`, `osvw`, `topoext`, or `misalignsse`; these are reported as unmodeled.

Candidate 016's corrected-profile run (`candidate016-corrected-cpuid-tcg-002`) completed `apexd-bootstrap` only because QEMU 11.1.3 TCG incorrectly accepted VEX.128 VAES with CPUID.VAES clear. The decoder's shared AES gate also handles legacy AES, so an initial patch attempt that changed the opcode table to `cpuid(VAES)` incorrectly faulted legacy AES. The final patch preserves CPUID.AES for legacy instructions and requires CPUID.VAES for every VEX AES form, independent of VEX.L. A reproducible guest regression passes legacy AESENCLAST and confirms both VEX.128 and VEX.256 VAESDEC raise #UD (`BAUUP`, exit 33); the separate OSXSAVE regression remains green (`BP`, exit 33). Details are in [`qemu-11.1.3-vaes-cpuid.json`](qemu/qemu-11.1.3-vaes-cpuid.json).

The target Jaguar does not advertise VAES. The stale Android Abseil hash function has a compile-time AES path and no VAES runtime check, but Android LLVM emitted `VAESDEC xmm` from its AES intrinsic; that artifact would fault on the physical CPU. Patch 0015 enables Jaguar AES-NI with explicit legacy AESENC/AESDEC assembly in the central Abseil copy, and patch 0016 applies the encoding fix to ANGLE's separate copy. The five ELFs containing the same Abseil hash body are `libprotobuf-cpp-full`, `libprotobuf-cpp-lite`, `pbtombstone`, `service.incremental`, and `libGLESv2_angle`; rebuild them as one dependency group.

The opt-in kernel ISA emulator had a separate coverage gap. Its VAES classifier required VEX.L=1, although `emu_vaes()` already computes 16-byte lanes. The source patch now accepts VEX.L=0 and compiled successfully in the guarded ACK build (kernel SHA-256 `c7a6daa5de9337ff6772724b8b83e3c04743494873eda9b23110a452b2fbd4f5`). Under corrected QEMU, Candidate 016 completed `apexd-bootstrap` and activated 46 APEX packages; the prior unhandled VAES/SIGILL/panic markers are absent. The bounded run timed out later because `/system/bin/prng_seeder` cannot resolve a Rust `clap_builder`/`core::fmt::Debug::fmt` symbol; `boot_completed`, ADB authorization, and Ruby remain unverified. See [Candidate 016 VAES kernel validation](reports/candidate016-vaes128-kernel-validation-2026-12-05.json). The configured reboot in the earlier run was a consequence of the APEX bootstrap failure, not a separate root cause.

The coordinated Jaguar consumer rebuild is complete for the affected dependency group: central Abseil/protobuf consumers (`libprotobuf-cpp-full`, `libprotobuf-cpp-lite`, `pbtombstone`, and `service.incremental`) plus ANGLE's independent vendored Abseil consumer (`libGLESv2_angle`). The full build completed 4,828 Ninja actions with exit status 0; a follow-up grouped invocation succeeded with zero additional actions. The source parity check matched all 1,087 pinned projects and verified all 14 core patches in stack order. Capstone scanned all five resulting ELF files with zero unsupported, unverified, undecoded, or issue findings. Hashes, Build IDs, commands, and limits are recorded in [the consumer build report](reports/ps4-jaguar-isa-consumer-build-2026-12-05.json). Candidate 017 was assembled from the restored, hash-verified Candidate 016 Ruby inputs; Candidate 015/016 remain preserved. The corrected probe profile is in `scripts/run-boot28-qemu-probe.py`.

## Candidate 017 runtime — December 5

Candidate 017 has SHA-256 `3101ae150bda2d0865ce3cd4cc209fdf337cf26d27d5070b9b5c9ec83f3255d2`. AVB descriptors and signature, logical partition readback, GBVENDOR EROFS readback, preserved LP metadata, and unchanged raw ranges passed. Its backing image was opened read-only under disposable QCOW2 overlays.

Two strict Jaguar TCG runs and one separate fast-KVM diagnostic used the same Candidate 017 image, rebuilt VAES-capable kernel (`c7a6daa5de9337ff6772724b8b83e3c04743494873eda9b23110a452b2fbd4f5`), QEMU 11.1.3 binary, and generated bootargs. All three reached Android first-stage init, mounted system/vendor/product, and scanned 46 preinstalled APEXes. All three then observed `apexd-bootstrap` exit with SIGSEGV, followed by init's configured `bootstrap-apexd-failed` reboot. That reboot is a consequence of the bootstrap failure, not a separate root cause. Run 001 also recorded an ext4 workqueue rescuer creation error (`-EINTR`) and loop38 mount failure; neither the other TCG run nor the KVM run reproduced those messages, while the APEX bootstrap SIGSEGV recurred.

None of the three runs logged an unhandled Jaguar instruction, init SIGILL, or kernel panic. None reached `sys.boot_completed=1`, authenticated ADB, or Ruby startup. The KVM reproduction weakens a TCG-only CPU-model explanation, but does not establish the failing code path or rule out a shared runtime-dispatch defect. The ext4 workqueue error is intermittent and not established as the SIGSEGV cause. No process backtrace was captured, so the direct cause remains unresolved. The run IDs, hashes, exact classifications, and excluded bad-input attempt are recorded in [the Candidate 017 runtime report](reports/candidate017-jaguar-runtime-2026-12-05.json). Candidate 016's earlier Rust `prng_seeder` symbol failure remains a later, separate blocker.

## Candidate 018 runtime — December 5

Candidate 018 (`d6b73170…f919bfe`) was run under the pinned strict-Jaguar TCG profile using the rebuilt VAES-capable kernel and the verified development-signed image. The raw candidate was the read-only QCOW2 backing file; all guest writes went to a disposable overlay on the external BOOT28 build drive. Android first-stage init mounted system/vendor/product, scanned all 46 preinstalled APEXes, activated all 46, and `apexd-bootstrap` exited successfully. No unhandled Jaguar instruction, init SIGILL, or kernel panic was recorded. This resolves the previously repeatable Candidate 017 APEX bootstrap failure for this Candidate 018 run.

The run was stopped after roughly 200 guest seconds because the Rust `prng_seeder` service repeatedly failed dynamic linking: `/system/bin/prng_seeder` requires `_RNvXs_NtNtCs3muCc2pKEYq_12clap_builder4util9any_valueNtB4_8AnyValueNtNtCsg19FCrmXdWJ_4core3fmt5Debug3fmt`, which `/system/lib64/libclap_builder.dylib.so` does not provide. `apgetty` also exited with status 1; its cause was not diagnosed in this run. The vendor `i2c_smbus`, `joydev`, and additional modules reported a `.gnu.linkonce.this_module` size mismatch against the tested kernel and failed insertion. Android boot completion, ADB authorization, SurfaceFlinger, Ruby, and hardware acceleration remain unverified. Full run evidence and hashes are in [the Candidate 018 runtime report](reports/candidate018-jaguar-runtime-2026-12-05.json); serial and QEMU artifacts remain under `$BOOT28_BUILD_ROOT/reports/candidate018-apex-bootstrap/strict-jaguar-tcg-20261205/`.

## Latest runtime evidence — December 4 evening

Candidate 012 is assembled on the active HDD at `$BOOT28_BUILD_ROOT/candidates/candidate012/BOOT28-development.raw`. Its assembly records report AVB verification and partition readbacks passing. Earlier statements below that no new raw candidate exists are superseded by this entry. Android boot completion, authenticated root ADB and Ruby startup remain unverified.

Both system and vendor BoringSSL pairs match Candidate 011 byte-for-byte. Candidate 011 already passed the vendor self-test. Historical runs changed CPU profile, kernel and initramfs together, so their different boot progression cannot establish an image-only regression. See [crypto parity evidence](reports/candidate012-crypto-parity-2026-12-04.json).

Candidate 012's first QEMU bundle selected the older BOOT27 kernel with Virtio GPU disabled. The replacement `candidate012-qemu-boot-002` uses the checksum-verified Candidate 011 QEMU kernel and compiled PS4 debug init, retaining the authorized permissive boot argument. Its seven checksum entries pass. The original Candidate 011 initramfs was under `/tmp` and is absent; this replacement is not an exact replay. The bounded `candidate012-fast-kvm-003` run completed: Android first-stage and partition mounts succeeded, but the vendor BoringSSL self-test again received SIGILL and requested a reboot. Root ADB and boot completion were not reached. Restoring the later kernel did not resolve this KVM failure. KVM uses host Renoir features; it is not Jaguar or Liverpool validation.

The strict Jaguar profile now uses the Aeolia sample's family/model/stepping and AES/PCLMUL flags; the earlier run with a synthetic CPU profile is superseded and should not be used to infer physical Jaguar AES support. Candidates 016 and 017 remain diagnostic, and no Android boot acceptance is established. See [QEMU audit](reports/qemu-environment-audit-2026-12-04.json) and the [Candidate 017 runtime report](reports/candidate017-jaguar-runtime-2026-12-05.json). Preserve candidate backing images and use disposable QCOW2 overlays.

## Partition mapping correction — December 4

Candidate 013's KVM probe (`candidate013-fast-kvm-001`, image SHA-256 `c7afeb48f02ee23e169e7b9e34b056963e02985e786d2d9c78c01096bb1534b7`) confirmed that Android mounts the physical `GBVENDOR` GPT partition at `/vendor`. The serial log records `source=/dev/block/by-name/GBVENDOR,target=/vendor`. Candidate 013 had replaced the separate logical `vendor_a` library; its `/vendor/lib64/libcrypto.so` therefore retained the original Build ID `22766d58e8e84766e354380dfd455560`, and the BoringSSL self-test still SIGILLed at `gcm_init_vpclmulqdq_avx2+98`. The earlier `vendor_a` parity entries describe a different partition and do not identify the library loaded by this service. The corrected partition mapping and hashes are in [crypto parity evidence](reports/candidate012-crypto-parity-2026-12-04.json).

The same Candidate 013 run also recorded SIGILL in `aconfigd-system`. Candidate 014 applies the BoringSSL pair to the actual GBVENDOR EROFS image and passes offline AVB and partition readback checks. Its bounded KVM run reached Android first-stage, mounted system/vendor/product, and both BoringSSL self-test services exited successfully. It timed out without boot completion; `aconfigd-system` still SIGILLs and `keystore2` also restarts after SIGILL. Extracting `libstd.dylib.so` from Candidate014 and disassembling the tombstone PC proved the instruction is `vgf2p8affineqb` (GFNI) at `alloc::fmt::format::format_inner+177`, object offset `0x58671`, build ID `d1beecdbb00e1a534a15f4495a971eeb`. The generic Android 35 `libstd` from the pinned Rust 1.93.1 toolchain is GFNI-free but was rejected as a replacement because its SONAME and Rust symbols do not match the candidate's dependency ABI. The matching Rust source/toolchain and a coordinated `btver2` rebuild of the Rust shared libraries are required. ADB authorization and Ruby startup were not reached. See the [partition candidate pipeline](validation/partition-candidate-pipeline.md) and [Candidate 014 assembly/runtime report](reports/candidate014-gbvendor-assembly-2026-12-04.json).

The GBVENDOR snapshot contains a second `libstd.dylib.so`, but it has the same `vgf2p8affineqb` instruction at the same function offset and resolves the same 77 of 99 sampled `clap_builder` Rust symbols; it is not a fix. The complete Android 17 source is available on the mounted BOOT28 HDD at `$BOOT28_BUILD_ROOT/aosp-source/android17-full`; the earlier partial `$GB01_ROOT/aosp17-clean` build failure was from a separate incomplete checkout. A canonical `gb01_ps4-cp2a-userdebug` build completed `aconfigd-system` and `keystore2` successfully with the Jaguar product variant. The rebuilt `aconfigd-system` and `libstd.dylib.so` contain no GFNI, resolving the specific static ISA finding behind the earlier aconfigd SIGILL. Source and symbol review maps all 571 AVX2 sites in `keystore2`, `libaho_corasick`, `libmemchr`, and `libregex_automata` to runtime-dispatched implementations; the Soong Jaguar Rust flags also explicitly disable AVX2 as a baseline. A new Candidate 015 replaces both executables and the 50 Rust shared libraries as one ABI set; its EROFS metadata round trip, development AVB verification, logical partition readback, and unchanged-range checks passed. Candidate 014 remains unchanged. Three earlier strict Jaguar TCG probes ended before Android init, so they do not validate the rebuilt Rust consumers; the completed Candidate 016 runs are now the current ISA and bootstrap evidence. Details and hashes are in the [Rust Jaguar remediation build report](reports/candidate014-rust-jaguar-rebuild-attempt-2026-12-04.json); the full symbolized ISA scan and source classifications remain on the HDD under `$BOOT28_BUILD_ROOT/reports/`.

## Product and acceptance target

Preserve the original Googlebook Ruby desktop and existing PS4 stack: ACK 6.18.21 kernel, Jaguar x86_64 CPU and ISA emulator, Liverpool/Gladius AMDGPU, Mesa RadeonSI/RADV, Minigbm, AIDL HWC3 V5, and the PS4 legacy KMS display path. The target is a bootable, interactive Android 17/API 37 `userdebug` system with permissive SELinux during development, authenticated root ADB, stable Android services, physical keyboard/mouse input, and eventually hardware-accelerated 1920x1080 at 60 Hz. Do not present QEMU/Virtio success as PS4 hardware validation.

## GitHub repository

- Canonical repository: <https://github.com/theJetsetlife/googlebook-android-ps4>
- Keep intermediate work local and push directly to `cleanroom` at verified major milestones. It is the sole GitHub branch.
- The consolidation commit preserves the prior remote branch heads in its ancestry while keeping the clean-room source tree. The GitHub repository description identifies the project as Android 17 Googlebook/Ruby development for PS4.
- The GitHub repository is private. Proprietary Googlebook/Ruby base images are required and included as versioned private release assets, with their file/chunk hashes locked in `docs/BOOT28/ruby-image-bundle-candidate016-2026-12-05.json`. Keep image blobs out of ordinary Git commits. AVB/ADB private keys and PS4 firmware remain excluded; see `CLEANROOM-BUILD.md` for restore steps.

## Current source and build workspace

- Full Android source checkout: `$BOOT28_BUILD_ROOT/aosp-source/android17-full` on the project 1 TB ext4 HDD. On this host, `BOOT28_BUILD_ROOT=$BOOT28_BUILD_ROOT` (`/dev/sdc1`, ext4); set the variable again if the drive mounts elsewhere.
- Repo enumerated 1,087 projects in that checkout. The checked-in full manifest is `docs/BOOT28/aosp/manifests/android17-full-pinned.xml` (1,087 pinned projects; SHA-256 `9c198bb3d1f42bad6ec813cd5660c75eafcfcbf6a4255fafceedfdd7d0afbadb`).
- Revision-by-revision source parity is now verified: the active `repo manifest -r` export and the checked-in lock each contain 1,087 projects, with all paths, names, normalized repository URLs and resolved commits matching. Active export SHA-256: `940514d566538f0e3f491b7bf5999e9b85e286dbd2e2bd060d674025c01f7f62`. The older `.repo/manifests/default.xml` hash `a556d5b3ffd194ce9f9d2d1c17bf57ef6232d9f3bc34a84b61d4bdad8f1f6c28` identifies the manifest source file, not the expanded resolved project set. The export uses relative remote metadata (`fetch=".."`) while the pinned lock stores the equivalent absolute URL; this is a formatting/metadata difference, not a source revision mismatch.
- All fourteen core patches pass the stack-aware reverse-apply check, including the external-output fixes in patches 0012 and 0013 and the overlapping Jaguar refinements 0014–0016. The 5 December reproducibility run matched all 1,087 pinned projects and verified all fourteen patches with no unexplained differences. The earlier Repo status capture lists 33 local entries across eight projects: 30 tracked modifications and 3 untracked files. The two HWC3 untracked sources are included by patch 0001. The remaining untracked file, `external/protobuf/Android.bp.orig`, was byte-verified as the intermediate state produced by patch 0004 against the pinned protobuf file; it is not used by the build.
- A second Android tree and Candidate 011/QEMU artifacts are on the mounted 640 GB Toshiba volume at `$BOOT28_ARCHIVE_ROOT`. Its `default.xml` lists 1,087 projects, but the saved `sync.log` reports `Cannot checkout platform/development`. Repo also failed to write its trace file there with `Read-only file system`. Treat the source checkout as a read-only historical archive, not the verified active checkout; no repair or source writes were made there. Candidate 011's raw image is present at `BOOT28-assembled-candidate-011/BOOT28-development.raw`, hash `0d8bfafc9b29f48f0b8f14161c611834b82d9c2b0c5fa94476abedb8a1805ed9`; its existing QEMU runs remain historical baseline evidence.
- Active build output: `$HOME/GB01/aosp-out` on NVMe, linked into the source checkout as `out`. Do not remove or move it before artifact review.
- Dedicated product: `gb01_ps4-cp2a-userdebug`, Android 17/API 37. `TARGET_ARCH=x86_64`, `TARGET_ARCH_VARIANT=jaguar`, and `TARGET_CPU_VARIANT=generic`; target code uses Jaguar `btver2` while runtime dispatch remains generic. The Cuttlefish product remains an independent compile/virtualization reference.
- Authenticated ADB key staging is wired through AOSP's `PRODUCT_ADB_KEYS`: the cleanroom staging tool requires a local Android-format RSA-2048 `adbkey.pub` and stages only the public key into the active AOSP product tree. The `adb_keys` module compiled successfully with exit status 0; its 727-byte output under `system/product/etc/security/adb_keys` matches the staged source. The private key stays on the host and neither key is committed. The regenerated PS4 graph now includes `persist.adb.tcp.port=5555` in `PRODUCT_PRODUCT_PROPERTIES`; the product build.prop and guest authentication have not been built or tested.
- Product staging preserves earlier trees under `.boot28-local-backups/` at the AOSP root, outside `device/` product discovery. A first narrow build exposed a duplicate `gb01_ps4` from the old sibling backup; the staging tool now relocates that exact known backup and the active tree has a single registered PS4 product. The retry selected the correct PS4 product, generated Soong variables with `AdbKeys` pointing to `device/sony/ps4/adb_keys`, and built the module target.
- Dedicated PS4 product graph validation completed successfully on 4 December. The initial `m -j6 nothing` pass took 21:10; after adding authenticated ADB TCP, the graph regenerated with `m -j2 nothing`, exit status 0 in 27:07. Soong generated `soong/build.gb01_ps4.ninja` (341,682,091 bytes); Kati generated `build-gb01_ps4.ninja` (1,084,694,056 bytes); Siso completed the final `nothing` target. The generated metadata reports `AdbKeys=device/sony/ps4/adb_keys` and includes `persist.adb.tcp.port=5555`. This validates product registration and graph generation only; no target Android modules were compiled by this command. The graph report is [`reports/product-graph-2026-12-04.json`](reports/product-graph-2026-12-04.json).

### Dedicated PS4 product component build

The later targeted `gb01_ps4-cp2a-userdebug` build completed on 4 December with six jobs, 20,435 Ninja steps, 1:30:26 elapsed, and exit status 0. It compiled first- and second-stage init, `apexd`, the runtime and ADB APEX packages, device `adbd`, HWC3 DRM, the Minigbm AIDL allocator/stable-C mapper, and `logpersist.start`. Exact command and output hashes are in [`build-reports/ps4-targeted-components-2026-12-04.json`](build-reports/ps4-targeted-components-2026-12-04.json).

This is component compilation evidence only. It did not assemble an image, activate the APEXes, validate Ruby ABI compatibility, or establish ADB, SELinux, Android boot completion, desktop startup, or PS4 hardware behavior. KeyMint, Gatekeeper, SharedSecret, SecureClock, and Weaver were not included in this PS4 batch. The OTA VINTF warning for the externally supplied kernel remains unresolved before packaging.

### Preserved Cuttlefish-context component build

The completed command was equivalent to:

```fish
set -gx BOOT28_BUILD_ROOT $BOOT28_BUILD_ROOT
cd "$BOOT28_BUILD_ROOT/aosp-source/android17-full"
set -gx OUT_DIR "$HOME/GB01/aosp-out"
bash -c 'source build/envsetup.sh && lunch aosp_cf_x86_64_pc-cp2a-userdebug && m -j4 android.hardware.composer.hwc3-service.drm gralloc.minigbm libgbm com.android.runtime init adbd apexd android.hardware.security.keymint-service.nonsecure'
```

Equivalent Bash commands:

```bash
export BOOT28_BUILD_ROOT=$BOOT28_BUILD_ROOT
cd "$BOOT28_BUILD_ROOT/aosp-source/android17-full"
export OUT_DIR="$HOME/GB01/aosp-out"
bash -c 'source build/envsetup.sh && lunch aosp_cf_x86_64_pc-cp2a-userdebug && m -j4 android.hardware.composer.hwc3-service.drm gralloc.minigbm libgbm com.android.runtime init adbd apexd android.hardware.security.keymint-service.nonsecure'
```

The Cuttlefish-reference build completed successfully on 2026-12-04. Soong/Ninja reported 8,384 completed actions and 54:01 elapsed. Its target list used the generic names `init` and `adbd`; the checked module inventory resolves those to a FAKE package and a host executable, respectively. Do not count those targets as device init or device ADB binaries. This build did not create or boot a PS4 image. Its outputs remain separate from the dedicated PS4 product output directory.

The Cuttlefish build's artifact hashes are in [`build-reports/targeted-components-2026-12-04.json`](build-reports/targeted-components-2026-12-04.json). The module inventory clarifies that `init` was a FAKE package and `adbd` was a host executable. Do not treat either as a device binary. The output is under `$HOME/GB01/aosp-out`; the NVMe had about 33 GiB free immediately after that build. Keep these outputs until artifact review and the next build dependency decision are complete.

## Reproducible inputs and known limits

- The clean-room bootstrap script, pinned full AOSP manifest, Jaguar/Android patches, PS4 ACK 6.18.21 source patch, and portable kernel config are tracked in this branch. Follow [`CLEANROOM-BUILD.md`](CLEANROOM-BUILD.md) for Fish or Bash on native Linux, Debian, Arch/CachyOS, or Debian under WSL2.
- An untracked `scripts/boot28-build-deps.py` exists in an older experimental worktree; it is not part of the cleanroom branch and its analysis output has not been validated against the active build graph.
- Selected PS4 product components have been compiled as recorded above. The dedicated product still lacks a complete assembled image, first-stage storage integration, validated Ruby runtime inputs, and runtime-tested service configuration. Kati warned that OTA VINTF kernel requirements are enabled while the kernel is provided externally; resolve the prebuilt-kernel metadata or OTA requirement before package/image assembly.
- Full image reproduction uses the private, hash-locked Ruby image bundle and still requires validated PS4 partition integration. Mesa 26.3.1 provenance and the API 37 build are recorded in [`MESA-PROVENANCE.md`](MESA-PROVENANCE.md); its HDD paths now use `BOOT28_BUILD_ROOT`. Private signing identities remain local-only.
- The active 1 TB HDD has no newly assembled `BOOT28-development.raw` candidate. Candidate 011 is available on the mounted 640 GB archive and remains the immutable runtime baseline. Read-only inspection found `ro.build.type=user`, `ro.debuggable=0`, SELinux enforcing, and no `/etc/security/adb_keys` in its product partition. The existing full-image assembler can update system, vendor, GBVENDOR, init_boot, and vbmeta while preserving unrelated raw ranges and LP metadata; it needs an optional product-partition update path plus a regenerated product AVB hashtree descriptor before this candidate can carry the staged ADB key and port property.
- `product-build.prop` is present in the validated PS4 build graph but not yet compiled. A targeted `m -j2 product-build.prop` invocation was interrupted after 19:43 because `OUT_DIR`/`BUILD_DATETIME_FILE` changed from the graph's relative `out/` path to the absolute NVMe path and forced another Soong bootstrap/graph generation. The already generated product graphs remain in `aosp-out`; use their canonical environment when resuming the module build.
- A separate earlier raw HWC3 candidate passed host preflight. It predates the 4 December component build and does not contain the artifacts recorded in its build report.
- The successful targeted build has not established a complete Android image, successful boot, permissive SELinux, root ADB, Ruby desktop startup, or hardware acceleration.

## Existing evidence and unresolved failures

- Host HWC3 legacy-KMS regression coverage passed for mode setting, acquire fences, page flips, error recovery, framebuffer lifetime, timeout quarantine and CRTC disable. This is host-side regression evidence, not PS4 display evidence.
- Earlier QEMU runs reached Android first-stage init and later started HWC3/SurfaceFlinger/Zygote/SystemServer in a bounded Virtio probe, but did not reach `sys.boot_completed=1`; camera crashes and other service failures remained. Virtio is not Liverpool validation.
- Candidate 011 camera-provider crashes narrowed to OpenCV's AVX baseline rejection, followed by a null-write failure path. The exact rejected feature and CPUID/XCR0 evidence remain unresolved. See `validation/candidate011-opencv-and-debug-logging.md`.
- A Ruby bootstrap `linker64` GFNI instruction caused SIGILL in earlier strict Jaguar QEMU evidence. A Jaguar-compatible replacement passed a scoped host `--list` comparison; that did not boot Android or validate PS4 hardware. Preserve the distinction in `validation` notes and local comparison reports.
- Previous HWC3, kernel, VINTF, SELinux, image and QEMU results are recorded in `docs/BOOT28-TASK-LEDGER.md` and `docs/BOOT28/validation/`. Verify artifacts before reuse; do not infer that historical candidates are the active build output.
- No physical PS4 Android boot, HDMI scanout, RadeonSI acceleration, Ruby desktop interaction, audio, or 60 FPS result is confirmed.

## Next actions

1. Capture a process-level backtrace or tombstone for Candidate 017's repeatable `apexd-bootstrap` SIGSEGV and trace the APEX mount path; keep the one-off ext4 workqueue failure separate unless it reproduces.
2. Compare Candidate 017 with Candidate 016 at the exact libraries and APEX operations immediately before the crash. Do not attribute the SIGSEGV to ISA or dispatch until runtime evidence identifies the faulting instruction and loaded object.
3. Repeat the host-KVM comparison only if a source or image change is made; its current result is a host-CPU diagnostic, not Jaguar evidence.
4. After resolving the bootstrap failure, validate userdebug ADB authorization, Android boot completion, and Ruby desktop startup in that order.
5. Keep QEMU and static ISA results separate from PS4 hardware acceptance. Physical PS4 boot, display, GPU acceleration, input, networking, and audio remain unverified; continue cleanroom reproduction from the private image release and committed input hashes.
Keep the original Ruby image, known-good BOOT26/BOOT27 recovery bundles, and development signing material intact. Never write the physical PS4 disk without explicit operator authorization.

## December 7 — candidate024q-virgl-010: three cold boots (level 8 evidence, QEMU only)

The unchanged 010 disk (`1ad6bbe5…`) was cold-booted three times. Each boot used its own fresh qcow2 overlay on the USB build drive, the `jaguar-cpuid-kvm` probe profile and the pinned QEMU 11.1.3. All three reached `sys.boot_completed`, after 362 s, 1044 s and 2373 s from QEMU start, and the VNC scanout showed the setup wizard's welcome page with the status bar. Boot 1 had no system_server restart; its only tombstones came from the Bluetooth stack, for which there is no hardware. Boots 2 and 3 were slowed by system_server watchdog kills, each after the main thread had been blocked for about 244 s in `fsync`. Boot 3 had a second restart at an uptime of 2387 s whose cause the log stream did not capture. The overlay and the multi-gigabyte logcat stream share the USB hard disk, so the boot is I/O-bound there. The other session's NVMe-backed boots of the same disk reached boot completion in 20–50 s, which is consistent with storage being the cause, not the candidate. So the count passes (3/3), but boot time on USB-HDD-backed overlays is not robust. Nothing here is PS4 hardware evidence.
