# BOOT28 project handoff

Updated 2026-12-04. This is the current engineering handoff for Android 17 and the Googlebook Ruby desktop on PlayStation 4. It supersedes older status notes where they conflict.

## Latest runtime evidence — December 4 evening

Candidate 012 is assembled on the active HDD at `$BOOT28_BUILD_ROOT/candidates/candidate012/BOOT28-development.raw`. Its assembly records report AVB verification and partition readbacks passing. Earlier statements below that no new raw candidate exists are superseded by this entry. Android boot completion, authenticated root ADB and Ruby startup remain unverified.

Both system and vendor BoringSSL pairs match Candidate 011 byte-for-byte. Candidate 011 already passed the vendor self-test. Historical runs changed CPU profile, kernel and initramfs together, so their different boot progression cannot establish an image-only regression. See [crypto parity evidence](reports/candidate012-crypto-parity-2026-12-04.json).

Candidate 012's first QEMU bundle selected the older BOOT27 kernel with Virtio GPU disabled. The replacement `candidate012-qemu-boot-002` uses the checksum-verified Candidate 011 QEMU kernel and compiled PS4 debug init, retaining the authorized permissive boot argument. Its seven checksum entries pass. The original Candidate 011 initramfs was under `/tmp` and is absent; this replacement is not an exact replay. The bounded `candidate012-fast-kvm-003` run completed: Android first-stage and partition mounts succeeded, but the vendor BoringSSL self-test again received SIGILL and requested a reboot. Root ADB and boot completion were not reached. Restoring the later kernel did not resolve this KVM failure. KVM uses host Renoir features; it is not Jaguar or Liverpool validation.

The conservative strict TCG profile has QMP expansion evidence and early kernel startup only. The previous strict run trapped AESENCLAST with AES masked; physical PS4 AES capability remains unverified. See [QEMU audit](reports/qemu-environment-audit-2026-12-04.json). Preserve all candidate backing images and use disposable QCOW2 overlays.

## Partition mapping correction — December 4

Candidate 013's KVM probe (`candidate013-fast-kvm-001`, image SHA-256 `c7afeb48f02ee23e169e7b9e34b056963e02985e786d2d9c78c01096bb1534b7`) confirmed that Android mounts the physical `GBVENDOR` GPT partition at `/vendor`. The serial log records `source=/dev/block/by-name/GBVENDOR,target=/vendor`. Candidate 013 had replaced the separate logical `vendor_a` library; its `/vendor/lib64/libcrypto.so` therefore retained the original Build ID `22766d58e8e84766e354380dfd455560`, and the BoringSSL self-test still SIGILLed at `gcm_init_vpclmulqdq_avx2+98`. The earlier `vendor_a` parity entries describe a different partition and do not identify the library loaded by this service. The corrected partition mapping and hashes are in [crypto parity evidence](reports/candidate012-crypto-parity-2026-12-04.json).

The same Candidate 013 run also recorded SIGILL in `aconfigd-system`. Candidate 014 applies the BoringSSL pair to the actual GBVENDOR EROFS image and passes offline AVB and partition readback checks. Its bounded KVM run reached Android first-stage, mounted system/vendor/product, and both BoringSSL self-test services exited successfully. It timed out without boot completion; `aconfigd-system` still SIGILLs and `keystore2` also restarts after SIGILL. Extracting `libstd.dylib.so` from Candidate014 and disassembling the tombstone PC proved the instruction is `vgf2p8affineqb` (GFNI) at `alloc::fmt::format::format_inner+177`, object offset `0x58671`, build ID `d1beecdbb00e1a534a15f4495a971eeb`. The generic Android 35 `libstd` from the pinned Rust 1.93.1 toolchain is GFNI-free but was rejected as a replacement because its SONAME and Rust symbols do not match the candidate's dependency ABI. The matching Rust source/toolchain and a coordinated `btver2` rebuild of the Rust shared libraries are required. ADB authorization and Ruby startup were not reached. See the [partition candidate pipeline](validation/partition-candidate-pipeline.md) and [Candidate 014 assembly/runtime report](reports/candidate014-gbvendor-assembly-2026-12-04.json).

The GBVENDOR snapshot contains a second `libstd.dylib.so`, but it has the same `vgf2p8affineqb` instruction at the same function offset and resolves the same 77 of 99 sampled `clap_builder` Rust symbols; it is not a fix. The complete Android 17 source is available on the mounted BOOT28 HDD at `/run/media/majorxghost/BOOT28_BUILD/aosp-source/android17-full`; the earlier partial `/home/majorxghost/GB01/aosp17-clean` build failure was from a separate incomplete checkout. A canonical `gb01_ps4-cp2a-userdebug` build completed `aconfigd-system` and `keystore2` successfully with the Jaguar product variant. The rebuilt `aconfigd-system` and `libstd.dylib.so` contain no GFNI, resolving the specific static ISA finding behind the earlier aconfigd SIGILL. Source and symbol review maps all 571 AVX2 sites in `keystore2`, `libaho_corasick`, `libmemchr`, and `libregex_automata` to runtime-dispatched implementations; the Soong Jaguar Rust flags also explicitly disable AVX2 as a baseline. A new Candidate 015 replaces both executables and the 50 Rust shared libraries as one ABI set; its EROFS metadata round trip, development AVB verification, logical partition readback, and unchanged-range checks passed. Candidate 014 remains unchanged. Three strict Jaguar TCG probes were stopped around the 90°C host thermal limit, including a CPU-affinity and quota-limited run; only early kernel logs were collected, before Android init or the rebuilt Rust consumers started. Do not treat these attempts as a Rust runtime pass. Continue TCG validation on a host with adequate cooling or thermal headroom. Details and hashes are in the [Rust Jaguar remediation build report](reports/candidate014-rust-jaguar-rebuild-attempt-2026-12-04.json); the full symbolized ISA scan and source classifications remain on the HDD under `/run/media/majorxghost/BOOT28_BUILD/reports/`.

## Product and acceptance target

Preserve the original Googlebook Ruby desktop and existing PS4 stack: ACK 6.18.21 kernel, Jaguar x86_64 CPU and ISA emulator, Liverpool/Gladius AMDGPU, Mesa RadeonSI/RADV, Minigbm, AIDL HWC3 V5, and the PS4 legacy KMS display path. The target is a bootable, interactive Android 17/API 37 `userdebug` system with permissive SELinux during development, authenticated root ADB, stable Android services, physical keyboard/mouse input, and eventually hardware-accelerated 1920x1080 at 60 Hz. Do not present QEMU/Virtio success as PS4 hardware validation.

## GitHub repository

- Canonical repository: <https://github.com/theJetsetlife/googlebook-android-ps4>
- Default branch: `cleanroom`. Short-lived topic branches are used for reviewable pull requests.
- The consolidation commit preserves the prior remote branch heads in its ancestry while keeping the clean-room source tree. The GitHub repository description identifies the project as Android 17 Googlebook/Ruby development for PS4.
- Do not commit AVB private keys, signing credentials, proprietary Googlebook/Ruby images or firmware. The GitHub repo contains pinned manifests, source patches, scripts, build instructions, and validation notes.

## Current source and build workspace

- Full Android source checkout: `$BOOT28_BUILD_ROOT/aosp-source/android17-full` on the project 1 TB ext4 HDD. On this host, `BOOT28_BUILD_ROOT=/run/media/majorxghost/BOOT28_BUILD` (`/dev/sdc1`, ext4); set the variable again if the drive mounts elsewhere.
- Repo enumerated 1,087 projects in that checkout. The checked-in full manifest is `docs/BOOT28/aosp/manifests/android17-full-pinned.xml` (1,087 pinned projects; SHA-256 `9c198bb3d1f42bad6ec813cd5660c75eafcfcbf6a4255fafceedfdd7d0afbadb`).
- Revision-by-revision source parity is now verified: the active `repo manifest -r` export and the checked-in lock each contain 1,087 projects, with all paths, names, normalized repository URLs and resolved commits matching. Active export SHA-256: `940514d566538f0e3f491b7bf5999e9b85e286dbd2e2bd060d674025c01f7f62`. The older `.repo/manifests/default.xml` hash `a556d5b3ffd194ce9f9d2d1c17bf57ef6232d9f3bc34a84b61d4bdad8f1f6c28` identifies the manifest source file, not the expanded resolved project set. The export uses relative remote metadata (`fetch=".."`) while the pinned lock stores the equivalent absolute URL; this is a formatting/metadata difference, not a source revision mismatch.
- All eleven core patches pass reverse `git apply --check`, including the external-output fixes in patches 0012 and 0013. The source-parity report rechecks all eleven patches and finds no unexplained revision or patch differences. Its fresh Repo status input lists 33 local entries across eight projects: 30 tracked modifications and 3 untracked files. The two HWC3 untracked sources are included by patch 0001. The remaining untracked file, `external/protobuf/Android.bp.orig`, was byte-verified as the intermediate state produced by patch 0004 against the pinned protobuf file; it is not used by the build.
- A second Android tree and Candidate 011/QEMU artifacts are on the mounted 640 GB Toshiba volume at `/run/media/majorxghost/276eaec5-e001-40ca-a909-7eab06b48e7b1`. Its `default.xml` lists 1,087 projects, but the saved `sync.log` reports `Cannot checkout platform/development`. Repo also failed to write its trace file there with `Read-only file system`. Treat the source checkout as a read-only historical archive, not the verified active checkout; no repair or source writes were made there. Candidate 011's raw image is present at `BOOT28-assembled-candidate-011/BOOT28-development.raw`, hash `0d8bfafc9b29f48f0b8f14161c611834b82d9c2b0c5fa94476abedb8a1805ed9`; its existing QEMU runs remain historical baseline evidence.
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
set -gx BOOT28_BUILD_ROOT /run/media/majorxghost/BOOT28_BUILD
cd "$BOOT28_BUILD_ROOT/aosp-source/android17-full"
set -gx OUT_DIR "$HOME/GB01/aosp-out"
bash -c 'source build/envsetup.sh && lunch aosp_cf_x86_64_pc-cp2a-userdebug && m -j4 android.hardware.composer.hwc3-service.drm gralloc.minigbm libgbm com.android.runtime init adbd apexd android.hardware.security.keymint-service.nonsecure'
```

Equivalent Bash commands:

```bash
export BOOT28_BUILD_ROOT=/run/media/majorxghost/BOOT28_BUILD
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
- Full image reproduction still requires validated PS4 partition integration and operator-supplied proprietary Ruby assets. Mesa 26.3.1 provenance and the API 37 build are recorded in [`MESA-PROVENANCE.md`](MESA-PROVENANCE.md); its HDD paths now use `BOOT28_BUILD_ROOT`. Private signing identities remain local-only.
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

1. Finish the targeted `adb_keys` rebuild and verify the staged file appears in the PS4 product output without exposing its contents.
2. Audit the PS4 component outputs for ELF dependency closure, Jaguar ISA, linker namespaces, APEX signatures/trust, and install ownership; resolve the external-kernel OTA VINTF warning and complete the missing security HAL, init/fstab, SELinux, and Ruby input decisions.
3. Implement and validate a full GPT candidate assembler that repacks dynamic `super`, regenerates `vbmeta_a`, and preserves the immutable original raw and all partition metadata.
4. Run strict Jaguar TCG and fast KVM profiles separately. Continue OpenCV runtime diagnostics with CPUID/XGETBV and instruction-execution probes.
5. Test on PS4 only after host preflight. Record hardware results separately from QEMU results.

Keep the original Ruby image, known-good BOOT26/BOOT27 recovery bundles, and development signing material intact. Never write the physical PS4 disk without explicit operator authorization.
