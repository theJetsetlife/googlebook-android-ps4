# BOOT28 Project Handoff

Updated 2026-12-02. This handoff is for a new engineering account with no conversation context. Use this document together with the project sources and validation evidence linked below. The operator resumed the BOOT28 engineering goal.

## Project objective

Finish BOOT28, an existing Android 17 / Ruby Googlebook port for PlayStation 4. The target is the Ruby desktop environment booting on PS4 hardware with the existing ACK 6.18.21 kernel, AMD Jaguar x86_64 CPU, PS4 Liverpool/Gladius GPU, PS4 AMDGPU/DCE8 HDMI path, Mesa RadeonSI and RADV, Minigbm, and the Android HWC3 V5 service integrated with legacy KMS. The longer-term acceptance target includes Android games and a hardware-accelerated 1920x1080, 60 Hz desktop with measured frame pacing.

This is a PS4/Googlebook project. The historical GitHub repository slug contains “chromeos” but is unrelated to the product identity. ChromeOS-specific active code was removed from the current experimental branch. Do not turn BOOT28 into a generic ChromeOS/OpenFyde port, Android TV product, phone UI, Linux desktop, or UEFI PC port. Preserve the Ruby desktop.

Gaming compatibility is part of scope. The candidate should target native x86_64 and ARM64 Android games through the Ruby image's included translation stack. The current image has no 32-bit Android app ABI, so 32-bit-only games are currently unsupported. RadeonSI/OpenGL should be prioritized for desktop use. Keep RADV/Vulkan available for validation.

## Storage and safety context

The original development drive was erased, and a Toshiba source volume had failed. The user explicitly said to stop recovering, mounting, repairing, copying, inspecting, or using those sources. That old drive/workspace is not a dependency. Do not reopen a disk recovery loop.

Current known healthy source and output paths are:

- Android source checkout: `/home/majorxghost/GB01/aosp17-clean`
- Android build output: `/home/majorxghost/GB01/aosp17-clean-out`, referenced from the checkout by `out` symlink
- Main project workspace and reports: `/home/majorxghost/BOOT28-work`
- Git project checkout: `/home/majorxghost/BOOT28-experimental-publish`
- Current candidate images: `/home/majorxghost/BOOT28-work/BOOT28/images`
- Preserved USB kernel probe: `/run/media/majorxghost/781E-BE0E/BOOT28-kernel-probe/`

The healthy internal NVMe was last observed with 89 GiB free. No physical PS4 disk should be formatted, partitioned, or written without explicit authorization. The candidate raw image is an offline artifact, not a flashed image. The failing Toshiba and erased development disk are not recoverable inputs. Never expose or reuse credentials from earlier chat history.

Operator-facing terminal instructions must be Fish-compatible. Android build scripts internally need Bash and can be run from Fish using `bash -c '...'`.

## GitHub and project branches

Primary repository: `https://github.com/theJetsetlife/chromeos-ps4`

- Recovery baseline BOOT27 main: `5a7bd5954c752b43887e5ada49cc008574b7c6c7`
- Preserved ACK kernel and Jaguar ISA: `de1c6303ae4b4e8de6d487bbe969b9bc84a28928`
- BOOT25 graphics and offline image prep: `535d18221eb21f797c5b7d21ee2475b5a8ce3084`
- Android 17 legacy display patches: `e872a22cc82e4bb3af9f1ed6fc4a85ec726c874c`
- KMS diagnostics: `c571c9cd5222899a77246572d03ed5ab7d02be78`

The local publication worktree is on `experimental-publish`. Last verified local HEAD was `b92eb94` (`BOOT28: verify Android 17 SELinux policy`). At that point `origin/experimental` resolved to `b92eb94f3724485879f4cd9f36e505d968ac1541`. The project worktree also had an untracked, experimental `scripts/boot28-build-deps.py` created while exploring a static dependency scan. It was not validated and should be reviewed before use or commit.

The clean Android source was synced from `android17-release` with partial/blobless Repo sync and targeted project retrievals. A pinned partial manifest is in `docs/BOOT28/aosp/manifests/clean-android17-release.xml`. This manifest has roughly 20 KiB and records only the local synchronized source subset, not a complete Android source checkout. Never imply a full AOSP tree was downloaded or fully synchronized.

## Current engineering state

### 2026-12-03 continuation: crypto runtime and Candidate 011

The Jaguar BoringSSL `libcrypto.so`/`libssl.so` pair is integrated into a new
system partition. EROFS integrity, both copied-file hashes and SELinux labels,
the signed vbmeta descriptor set, LP metadata, and assembled-image readbacks
passed. Candidate 011 is `/run/media/majorxghost/276eaec5-e001-40ca-a909-7eab06b48e7b1/BOOT28-assembled-candidate-011/BOOT28-development.raw`.
Its full-image SHA-256 is
`0d8bfafc9b29f48f0b8f14161c611834b82d9c2b0c5fa94476abedb8a1805ed9`.

The bounded 240-second QEMU Virtio DRM probe no longer reports the
`OPENSSL_sk_sort_and_dedup` failure. The early-system, system-platform and
mainline aconfigd init services each exited successfully. The allocator,
HWC3 composer and SurfaceFlinger started; Zygote and a SystemServer process
were observed without exit during the probe. The run timed out without
`sys.boot_completed`. Camera providers continued crashing, other desktop
services failed, and enforcing SELinux denied BootAnimation `execmem`. These
are VM results only; no physical PS4 output or acceleration is established.
See [Candidate 011 crypto and boot evidence](validation/crypto-runtime-candidate-011.md).

The image assembler now allows `cp --reflink=auto` to fall back to a sparse
copy when output is on a different filesystem. This was exercised while the
NVMe had only 14 GiB free and the SATA filesystem had 233 GiB free. Candidate
010 and the original source remained unchanged.

### Earlier 2026-12-03 continuation: initial Virtio DRM and crypto pair

At that earlier stage, the new crypto pair had only passed a scoped Ruby
import/version comparison. Candidate 010's Virtio probe still emitted the
aconfigd symbol failure. The subsequent build and boot evidence is recorded in
[Candidate 011 crypto and boot evidence](validation/crypto-runtime-candidate-011.md)
and the [initial probe report](validation/virtio-and-crypto-continuation.md).

### Latest continuation: init stages and verified vendor probe

The current publication worktree is `/home/majorxghost/BOOT28-work/boot28-publish-current`.
Its local branch is `minigbm-host-validation`; verified commits are pushed to
`origin/experimental`. Later sections retain historical paths and build states.

The Jaguar second-stage init compiled, but it cannot serve as ramdisk root
init because it has dynamic dependencies. The init_boot candidates through
005 and full development image 005 contain that wrong-stage replacement and
must not be deployed. A static `init_first_stage` build is currently running
in the isolated source checkout. See [init-stage evidence](validation/init-stage-selection.md).
Build log: `android17-generated/init-first-stage-build.log` under BOOT28-work.
Candidate 006 packaging is queued behind that process and requires a newly
produced binary; existence of a queued task is not packaging success.

The old QEMU probe bypassed vendor AVB. A separate probe now restores logical
vendor mounts with `avb=vbmeta` in both concatenated fstab copies. Its source is
`android17-generated/probe-logical-vendor-avb-001.cpio.gz`. Use it for the next
static-init probe. Actual vendor AVB boot verification remains outstanding.

The healthy NVMe approached capacity. Verified identical-image reflinks are
reclaiming space while preserving candidates. The assembler also now reflinks
the super range where supported; full-image checksum and fallback checks
passed. See [storage evidence](validation/image-storage-reflinks.md). Do not
use the failing or erased drives as spill storage.

### Confirmed completed work

- Active project docs and initramfs comments identify the Android/PS4 target; legacy ChromeOS/OpenFyde materials were moved under archive docs.
- HWC3 V5 legacy-KMS patch was recovered and integrated into the clean Android 17 tree. Existing host regression coverage passed for modesetting failures, acquire fences, page-flip errors, event handling, framebuffer lifetime, timeout quarantine/recovery, and CRTC disable. This is mocked host-side coverage, not PS4 DRM hardware validation.
- Android Soong x86_64 `jaguar` target variant uses LLVM `-march=btver2` and Rust target CPU `btver2`. Current product configuration is `aosp_cf_x86_64_pc`, userdebug, Android 17/API 37, `TARGET_ARCH_VARIANT=jaguar`, while the runtime CPU variant remains generic.
- `android.hardware.composer.hwc3-service.drm` compiled successfully. Service SHA-256 `fc7d59376880350c6a67e464d83b5e81d316ce85fc8cede76ab813c2dad23b5e`. Paired reporter SHA-256 `1844c4f2c2974cabeb489e4defefb411174981d01d8c15945868ab3cb1253d9a`.
- ACK 6.18.21 BOOT28 kernel iteration 28 compiled. `bzImage` SHA-256 `ef6b74b24cd516eaaa04b80f08f1fe1c99d8ff1fbda67ba9a6e853d2282c07eb`.
- The original kernel-only diagnostic probe on USB remains checksum-verified and untouched. A host QEMU smoke boot reached Android first-stage init and stopped because the VM did not expose the configured boot-partition UUID. That is not a PS4 boot result.
- A full offline Ruby raw candidate exists at `/home/majorxghost/BOOT28-work/BOOT28/images/GB01-android-BOOT28-HWC3-GBVENDOR.raw` (19 GiB). The earlier `GB01-android-BOOT28-HWC3.raw` and `GB01-android-BOOT28.raw` are separate earlier candidates. Know which candidate a report refers to before changing or testing anything.
- A separate assembled development-signed image now exists at `/home/majorxghost/BOOT28-work/android17-generated/boot28-development-image-candidate-001/BOOT28-development.raw`, SHA-256 `49791106f6ac4ae09cdf045515c1379d1ffb812b168e3cfa08af0d4089235e16`. Its offline AVB and partition checks passed; it has not been booted or accepted by the PS4 trust chain. See [candidate evidence](validation/development-image-candidate.md).
- The vendor EROFS candidate fits its partition, keeps the original vendor filesystem UUID, and passed extraction/content checks. GPT, LP metadata, and bytes outside vendor A matched the source image in the reported comparison. The candidate was never written to a physical device.
- `checkvintf --check-compat` exited 0 and reported compatible for extracted system/vendor/product/system_ext, 47 installed APEX packages and 8 APEX VINTF fragments against the ACK 6.18.21 kernel configuration.
- Extracted platform, system_ext, product, vendor and ODM SELinux policy compiled with host `secilc`. The resulting policy SHA-256 is `cb2e54827f1af5e630dbc1fc2bd789023f1e11d24c3835912ef195bc68c13242`. Relevant precompiled policy hashes match; HWC3 service labels resolve. Hardware service registration is untested.
- Runtime/security HAL source targets have been identified. Some security HAL and Minigbm outputs exist as custom Jaguar-built candidates in `/home/majorxghost/BOOT28-work/android17-generated/`; audit their provenance and linkage before staging. Ruby Mesa binaries are being reused for the initial image.

### Important runtime linker finding

A prior QEMU run failed with SIGILL in Ruby's `/system/bin/bootstrap/linker64`, before runtime APEX activation. Disassembly located GFNI instruction `vgf2p8affineqb` at ELF offset `0x9939f` in the Ruby bootstrap linker. Ruby `init` declares `/system/bin/bootstrap/linker64` as its ELF interpreter.

A Jaguar-compatible bootstrap linker was built and installed in the AOSP product output at:

`/home/majorxghost/GB01/aosp17-clean-out/target/product/vsoc_x86_64_only/system/bin/bootstrap/linker64`

Its SHA-256 is `42e9edd6abce49c84e2dcd61f34c8ec15992b33f86822ed083293b8780a0d92f`. It has no GFNI instruction in disassembly, retains the Ruby bootstrap linker's `ld-android.so` SONAME, and its 31 named dynamic symbols match the original bootstrap linker. A bubblewrap-isolated host test used the same read-only Ruby system tree and `init`: the original linker exited 132/SIGILL while the candidate linker exited 0 and listed 32 mappings. The probe ran only linker `--list`; it did not enter `init`, run constructors, boot Android, or test the PS4 CPU. Evidence and reproducer are `/home/majorxghost/BOOT28-work/BOOT28/reports/bootstrap-linker-comparison.json` and `check-bootstrap-linker.py`.

The AOSP runtime APEX linker is a different binary at a different boot phase. Replacing only the APEX linker would not fix this observed bootstrap failure. The bootstrap replacement belongs at `/system/bin/bootstrap/linker64` in the system image or a boot path that presents that same path.

### AVB and signing status

An offline full-image development candidate now replaces system A, vendor A and vbmeta A, preserves the other image bytes and LP metadata, and passes offline AVB descriptor verification. The candidate digest, verification scope, development-key caveat and remaining runtime gates are documented in [Offline development image candidate](validation/development-image-candidate.md). This does not establish that the PS4 boot chain trusts the project-local key, nor does it demonstrate a boot. Keep the release image and prior candidates unchanged.

## Dependency scan status and build tool defect

A partial `com.android.runtime` build reached about three quarters of its 4,405 actions, then was interrupted at the user's request to avoid spending compute rediscovering dependency failures. It reported missing providers `jni_headers`, `libcap`, `libvixld`, and `liblz4`. The relevant AOSP source repositories have since been synced into the clean source tree. This does not prove that every dependency in the runtime tree or BOOT28 target set is present.

A proposed `m json-module-graph` scan failed before scanning modules. The build UI in `build/soong/ui/build/soong.go` invokes `soong_build` with `--module_graph_file` and `--module_actions_file`; the actual `build/soong/cmd/soong_build/main.go` and generated binary do not register these flags. The captured error is in `/home/majorxghost/GB01/aosp17-clean-out/error.log`. This is a source/build-tool feature mismatch in the checkout, not an AOSP repository or disk recovery issue.

The generated `out/soong/build.aosp_cf_x86_64_pc.*.ninja` files do contain `g.android.Error` rules with module names and missing dependency descriptions. Ninja's `-t commands` and `-t inputs` tools can inspect target DAGs without executing compilation. A graph-wide inventory may also be produced by parsing those generated rules, but prove the parser covers wrapped entries, all generated Ninja shards, and target-relevant roots. Keep the scan static and bounded. Do not launch another multi-thousand-action build merely to find the same missing dependencies. Distinguish missing providers in the actual selected target closure from unrelated generic Cuttlefish product modules.

The last `m nothing` was initiated to regenerate configuration and identify the graph issue. It was interrupted and exited 1. At last inspection, no Soong/Ninja build process remained. Retained generated Ninja files and build outputs remain in the NVMe build output.

After resumption, an isolated copy-on-write source/output workspace was created at `/home/majorxghost/BOOT28-work/aosp-graph-isolated/`. Its Soong UI could not start a Unix path-log socket under the current sandbox, so the existing `soong_build` binary was invoked directly with the recorded generated build arguments. It completed and regenerated the current Ninja graph without compiling targets. The target-scoped static inventory is in `BOOT28/reports/target-dependency-inventory.json` in the local workspace and summarized in [Dependency inventory](DEPENDENCY-INVENTORY.md). HWC3 had no missing dependency actions. The selected runtime, Minigbm, and software KeyMint closures did.

Eight target-relevant AOSP repositories were recovered from clean commits already present on healthy local storage into only the isolated source copy. Provenance is in `BOOT28/reports/local-aosp-project-recovery.json`. A targeted `repo sync` failed because `android.googlesource.com` did not resolve in this environment; it did not alter the authoritative clean source checkout. The refreshed graph had only four missing-provider diagnostics, all in the selected `com.android.runtime` closure. HWC3, selected Minigbm targets, and software KeyMint were free of missing-provider actions. The focused Minigbm/KeyMint build completed all 853 scheduled actions.

The four remaining projects were recovered from exact `aosp/android17-release` commit objects in the healthy local Repo store, despite absent working directories: `system/incremental_delivery`, `system/libartpalette`, `system/memory/libmemunreachable`, and `tools/apksig`. They were added to the isolated source after that focused build. A following graph exposed two JDK 8 jars and one compiler-rt file, which were also extracted from pinned healthy local AOSP commit objects. The selected six-target closure had 11,568 actions and zero missing-dependency diagnostics, but actual compilation later exposed the missing host header provider `libgsi_headers` in `system/gsid`. The exact AOSP Android 17 release commit was recovered through a public GitHub mirror and its 34-file Git tree was verified against the upstream tree SHA before staging in the isolated source. The isolated `com.android.runtime` target subsequently completed all 770 Ninja actions, including APEX packaging, signing, linker configuration validation, host APEX verification, SELinux policy compilation, and APEX SELinux tests. The resulting APEX is 5,775,360 bytes with SHA-256 `ac8999ef095577c4eabf400d14edda0c43a951c5b19a57804a8ee837bbc60cfe`; record: [runtime build evidence](validation/runtime-build.json). No full AOSP download was needed.

The generic Minigbm build excludes its AMDGPU backend despite listing `amdgpu.c` in its source filegroup. A direct flag enable was tested and rejected: it also needs `dri.c`, libdrm AMDGPU headers, and a DRI interface compatible with the Mesa stack. The current Mesa header removed the old `__DRI_IMAGE_FORMAT_*` tokens, and the staged `libgallium_dri.so` does not export the `__driDriverGetExtensions_radeonsi` entry point expected by Minigbm's AMDGPU code. The original configuration was restored, then [an experimental patch](../../patches/aosp17/0005-minigbm-amdgpu-linear-backend.patch) registered AMDGPU with Minigbm's existing linear DRM dumb-buffer implementation. Its allocator, mapper, and gralloc targets compiled all 42 actions for Jaguar. Host tests allocated/mapped a 1920×1080 buffer, verified PRIME export/import between Minigbm instances, then imported the buffer into Mesa 26.3.1 RadeonSI via EGL dma-buf, rendered a red FBO clear into it, and read the expected pixel back through Minigbm. These tests ran on AMDGPU PCI `1002:1636`, not PS4 Liverpool. ACK 6.18.21 registers AMDGPU dumb-buffer creation. Android AIDL service execution, PS4 HWC3/HDMI presentation, RADV and frame pacing still require device validation. See [build evidence](validation/minigbm-amdgpu-linear-build.json) and [host smoke evidence](validation/minigbm-amdgpu-linear.md).

### Latest continuation: Soong API fix and Mesa GBM target rebuild

The isolated Android source/output workspace is `/home/majorxghost/BOOT28-work/aosp-graph-isolated/source` with output under `source/out`. It is still a partial source checkout. The pinned manifest now includes the exact Android 17 projects for `hardware/st/nfc`, `system/vold`, `external/ot-br-posix`, and `external/junit`, which supplied successive missing graph providers. The user-identified ST NFC revision is `55055c3a3a9ba8d8664dbc3ff6eb49563d4875ca`; it declares `nfc_service_fuzzer` in `aidl/Android.bp`.

The Wi-Fi and Telecom API-surface failures came from Soong checking `CodegenInfoProvider` before the `java_aconfig_library` provider had been published. Patch [0007](../../patches/aosp17/0007-aconfig-java-sdk-check-type.patch) detects the module type at the SDK check and preserves the existing Aconfig exemption. CP2A release configuration correctly selects the updatable Telecom module. Full graph analysis completed with no Aconfig API errors. Strict global bootstrap still encounters optional `tools/apksig` host modules `google-cloud-kms`, `awssdk-kms`, and `awssdk-url-connection-client`; the targeted graph was generated with a one-run `ALLOW_MISSING_DEPENDENCIES=true`, not a saved product setting. This is not a full product bootstrap.

After applying patch 0006 and regenerating the graph, `libminigbm_gralloc` compiled `dri_gbm.c` and `amdgpu.c` with `-DDRV_AMDGPU`, `-march=btver2`, and the Android API 37 x86_64 target. The Stable-C `mapper.minigbm` and AIDL allocator service were then rebuilt against that library. Artifact hashes and detailed output are recorded in [Soong and Minigbm graph evidence](validation/soong-aconfig-and-minigbm-graph.md). These module builds are not a full image build and have not run on Android or PS4.

The Mesa GBM candidate remains preserved separately from the validated linear snapshot. Its `libgbm_mesa.so` exports the symbols used by `dri_gbm.c`; the generated vendor overlay stages it in `/vendor/lib64`, which the Android 17 vendor default and `sphal` linker namespaces search and permit. Runtime `dlopen` and the GFX7 tiled path are still unverified. Do not force tiled allocations on PS4 before legacy KMS and Liverpool/Gladius layouts are validated. See the [candidate comparison](validation/minigbm-candidate-path-comparison.md) and [Soong/Minigbm graph evidence](validation/soong-aconfig-and-minigbm-graph.md).

A separate candidate at `/home/majorxghost/BOOT28-work/android17-generated/candidate-vendor-overlay-minigbm-rebuilt` now stages the graph-built Minigbm library, utilities, Stable-C mapper, legacy gralloc module, and AIDL allocator while retaining the Mesa GBM library and the linear-only default. Its vendor tar was assembled without signing at `/home/majorxghost/BOOT28-work/BOOT28/reports/vendor-minigbm-rebuilt.tar` (SHA-256 `869b32802ffc75fd0f6d622493f08a8f177da5a4de7401f9adf0c404805e6255`). Static ELF dependency lookup resolves across the candidate vendor files and retained Ruby system/APEX files; allocator init/VINTF and SELinux executable labeling were preserved. The overlay is not AVB-signed or booted. See [rebuilt overlay evidence](validation/minigbm-rebuilt-overlay.md).

A static PS4 GFX7 compatibility review found no safe source correction to make without target hardware. The candidate leaves Mesa GBM tiling disabled by default, the allocator does not advertise guessed modifiers, and linear fallback remains selected. PRIME metadata/ownership and GBM map/unmap flows were inspected; runtime `dlopen`, KMS acceptance, dma-buf synchronization, and tiled layouts still require Liverpool/Gladius validation. See [GFX7 audit](validation/minigbm-gfx7-static-audit.md).

### QEMU runtime progress and current blocker

Candidate 006 (`4c3061b73ff09247d7a4c2d7f30440bc32f0c0d32472a3cbe5e6f0d18442b3c9`) passes full offline image, LP metadata and AVB verification. Jaguar-shaped QEMU passed first-stage init, created the logical partitions, and mounted system and vendor with dm-verity. Second-stage init then faulted on `SHA256RNDS2` in the carried Ruby-system `libcrypto.so`; the observation timed out after the kernel panic. This is not Android boot acceptance.

Candidate 007 (`c7b8714461a172750eb8f1b44254dc760007dc8e64ad3fb83d9eab288575ba7d`) replaces that file with the Jaguar-built library while retaining its metadata. Offline image, LP metadata and AVB checks passed. The extended QEMU probe cleared the SHA-NI fault but exposed an AVX2 `vpbroadcastd` in the carried `liblzma.so` at offset `0xc04a` during SELinux policy compilation; `secilc` and then init receive `SIGILL`, so boot is not accepted. The existing Android 17 Jaguar-built `liblzma.so` is the next targeted replacement. See [QEMU candidate 007 evidence](validation/qemu-runtime-candidate-007.md), [QEMU candidate 006 evidence](validation/qemu-runtime-candidate-006.md), and [earlier QEMU candidate 003 evidence](validation/qemu-runtime-candidate-003.md).

The image candidate, build outputs, VM scratch overlay and raw logs remain outside Git. The development AVB private key remains outside the repository with owner-only access; the signing script rejects repository-local keys. This milestone does not establish PS4 boot-chain trust or physical hardware acceptance.

The branch's latest release requirements also include integrated AOSP Recovery, bootloader Fastboot and fastbootd in the same Android installation. Normal boot must auto-start Ruby; Alt+R in a 500 ms HID window enters recovery; Fastboot transitions use TCP over Ethernet because USB gadget support is not assumed. Recovery, BCB storage, payload re-entry, signing and authorized update behavior remain planned and unverified. Treat [Potential Retry Tests](../Potential%20Retry%20Tests.md) as the current acceptance specification for this boot/service path.

## Main references and evidence

- [Repository README](../../README.md)
- [BOOT28 task ledger](BOOT28-TASK-LEDGER.md) if present in the publishing worktree, otherwise see `/home/majorxghost/BOOT28-work/BOOT28-task-ledger.md`
- [Host preflight evidence](validation/host-preflight.md)
- [Pinned partial Android manifest](aosp/manifests/clean-android17-release.xml)
- [Gaming compatibility notes](GAMING-COMPATIBILITY.md)
- [Security HAL audit](BOOT28-SECURITY-HALS.md)
- [Kernel probe notes](BOOT28-KERNEL-PROBE.md)
- [Kernel CPU ISA notes](BOOT28-MINIGBM-JAGUAR-REBUILD.md)
- [Legacy project context](LEGACY-PS4-CHROMEOS.md)
- `patches/aosp17/` contains reproducible platform changes.
- `/home/majorxghost/BOOT28-work/BOOT28/reports/` contains local VINTF, SELinux, linker, vendor, AVB and QEMU reports.
- `/home/majorxghost/GB01/aosp17-clean/` is the authoritative local Android source checkout.
- `/home/majorxghost/GB01/aosp17-clean-out/` is the corresponding build output.

## Suggested continuation sequence

1. Check current process state, disk capacity, Git branch/revisions, and existing artifacts. Do not repeat source sync unless a specific missing project is demonstrated.
2. Test the assembled development candidate in a safe supported environment, beginning with non-destructive boot-chain/trust analysis and then runtime startup; do not write physical PS4 storage without authorization.
3. Resolve whether the project-controlled development AVB key can be accepted by the real launch chain, and verify runtime APEX trust/activation before making any bootability claim.
4. Audit the APEX activation and vendor/runtime ABI against this assembled candidate. Do not swap files solely because names match.
5. Build only any still-missing required target closure using cached outputs and six jobs initially. Avoid cleaning the output directory.
6. Test in order: host static linker checks, a VM test with correct storage boot inputs if available, then authorized physical PS4 acceptance. These are distinct gates.
7. For a real PS4 test, use the user's UDP netconsole receiver with the log filename's `#` replaced by the kernel iteration, e.g. `BOOT28`. A successful kernel probe does not establish Android userspace, desktop, graphics or gaming acceptance.
8. Final hardware acceptance must verify Android boot completion, init/zygote/SystemServer, SurfaceFlinger, physical HDMI at 1080p, HWC3 and legacy KMS, RadeonSI GPU acceleration, RADV, keyboard/mouse, network, audio, Android native and translated games, and sustained frame pacing. No such hardware or gaming pass is presently claimed.

## Current limitations

- No successful physical PS4 boot is confirmed.
- No Android boot-complete, Ruby desktop, hardware HDMI scanout or HWC3 runtime registration is confirmed.
- RadeonSI and RADV files are present, but GPU device initialization/acceleration is unverified.
- No game launch or 1080p60 frame-pacing measurement has been made.
- The goal is active. Hardware acceptance and production AVB signing remain open.
