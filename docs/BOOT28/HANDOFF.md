# BOOT28 project handoff

Updated 2026-12-04. This is the current engineering handoff for Android 17 and the Googlebook Ruby desktop on PlayStation 4. It supersedes older status notes where they conflict.

## Product and acceptance target

Preserve the original Googlebook Ruby desktop and existing PS4 stack: ACK 6.18.21 kernel, Jaguar x86_64 CPU and ISA emulator, Liverpool/Gladius AMDGPU, Mesa RadeonSI/RADV, Minigbm, AIDL HWC3 V5, and the PS4 legacy KMS display path. The target is a bootable, interactive Android 17/API 37 `userdebug` system with permissive SELinux during development, authenticated root ADB, stable Android services, physical keyboard/mouse input, and eventually hardware-accelerated 1920x1080 at 60 Hz. Do not present QEMU/Virtio success as PS4 hardware validation.

## GitHub repository

- Canonical repository: <https://github.com/theJetsetlife/googlebook-android-ps4>
- Default and only branch: `cleanroom`.
- The consolidation commit preserves the prior remote branch heads in its ancestry while keeping the clean-room source tree. The GitHub repository description identifies the project as Android 17 Googlebook/Ruby development for PS4.
- Do not commit AVB private keys, signing credentials, proprietary Googlebook/Ruby images or firmware. The GitHub repo contains pinned manifests, source patches, scripts, build instructions, and validation notes.

## Current source and build workspace

- Full Android source checkout: `$HOME/GB01/BOOT28-build-storage/aosp-source/android17-full` on the project 1 TB ext4 HDD.
- Repo enumerated 1,087 projects in that checkout. The checked-in full manifest is `docs/BOOT28/aosp/manifests/android17-full-pinned.xml` (1,087 pinned projects; SHA-256 `9c198bb3d1f42bad6ec813cd5660c75eafcfcbf6a4255fafceedfdd7d0afbadb`).
- The active checkout's `.repo/manifests/default.xml` has SHA-256 `a556d5b3ffd194ce9f9d2d1c17bf57ef6232d9f3bc34a84b61d4bdad8f1f6c28`, which differs from the checked-in exported manifest. Matching project counts and successful compilation do not establish revision-by-revision source parity; a full manifest and local-diff audit remains open.
- Each of the nine patches in the `core` profile passed a reverse `git apply --check` against its corresponding active AOSP project, confirming that the current source contains those patch changes. This targeted check does not replace a full `repo status` or revision-by-revision manifest comparison.
- A second Android tree and Candidate 011/QEMU artifacts are on the 640 GB Toshiba volume at `/run/media/majorxghost/276eaec5-e001-40ca-a909-7eab06b48e7b1`. Its `default.xml` lists 1,087 projects, but the saved `sync.log` reports `Cannot checkout platform/development`. Repo also failed to write its trace file there with `Read-only file system`. Treat this as a read-only historical source/evidence archive, not the verified active checkout; no repair or writes were made to it.
- Active build output: `$HOME/GB01/aosp-out` on NVMe, linked into the source checkout as `out`. Do not remove or move it before artifact review.
- Product: `aosp_cf_x86_64_pc-cp2a-userdebug`, Android 17/API 37. `TARGET_ARCH=x86_64`, `TARGET_ARCH_VARIANT=jaguar`, `TARGET_CPU_VARIANT=generic`; target code uses Jaguar `btver2` while runtime dispatch remains generic. This is a Cuttlefish compile context, not a completed PS4 product definition.
- AOSP `m nothing` completed successfully before the targeted component build recorded below.

### Targeted Android build

The active command is equivalent to:

```fish
cd "$HOME/GB01/BOOT28-build-storage/aosp-source/android17-full"
set -gx OUT_DIR "$HOME/GB01/aosp-out"
bash -c 'source build/envsetup.sh && lunch aosp_cf_x86_64_pc-cp2a-userdebug && m -j4 android.hardware.composer.hwc3-service.drm gralloc.minigbm libgbm com.android.runtime init adbd apexd android.hardware.security.keymint-service.nonsecure'
```

Equivalent Bash commands:

```bash
cd "$HOME/GB01/BOOT28-build-storage/aosp-source/android17-full"
export OUT_DIR="$HOME/GB01/aosp-out"
bash -c 'source build/envsetup.sh && lunch aosp_cf_x86_64_pc-cp2a-userdebug && m -j4 android.hardware.composer.hwc3-service.drm gralloc.minigbm libgbm com.android.runtime init adbd apexd android.hardware.security.keymint-service.nonsecure'
```

The targeted build completed successfully on 2026-12-04. Soong/Ninja reported 8,384 completed actions, Soong returned success, and the elapsed build time was 54:01. The batch included HWC3, Minigbm, `com.android.runtime`, init, adbd, apexd, and nonsecure KeyMint. The selected artifacts are x86_64 Android 37 ELFs and an Android runtime APEX. This was a Cuttlefish compile-context build; it did not create or boot a PS4 image.

Selected output hashes are recorded in [`build-reports/targeted-components-2026-12-04.json`](build-reports/targeted-components-2026-12-04.json). The output is under `$HOME/GB01/aosp-out`; the NVMe had about 33 GiB free immediately after the build. Keep this output until artifact review and the next build dependency decision are complete.

## Reproducible inputs and known limits

- The clean-room bootstrap script, pinned full AOSP manifest, Jaguar/Android patches, PS4 ACK 6.18.21 source patch, and portable kernel config are tracked in this branch. Follow [`CLEANROOM-BUILD.md`](CLEANROOM-BUILD.md) for Fish or Bash on native Linux, Debian, Arch/CachyOS, or Debian under WSL2.
- `scripts/boot28-build-deps.py` is included as an experimental static Ninja closure scanner. It passed Python syntax and `--help` checks; its analysis output has not yet been independently validated against the active build graph.
- The active checkout has not yet completed a full all-project `repo status`/manifest comparison against the tracked patch set. Verify its local project diffs and patch application before claiming byte-for-byte reproduction.
- Full image reproduction still lacks the exact Mesa 26.3.1 source provenance, a committed PS4 Android product definition, and operator-supplied proprietary Ruby assets. Private signing identities remain local-only.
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

1. Review the successful build artifacts and their ELF dependencies, then record any additional compatibility findings.
2. Compare the active checkout's project revisions and local diffs with the clean-room manifest and patch series. Export required source changes as reproducible patches.
3. Complete runtime, VINTF, SELinux, Jaguar ISA, and APEX compatibility checks before assembling an independent debug candidate with preserved metadata and hashes.
4. Run strict Jaguar TCG and fast KVM profiles separately. Continue OpenCV runtime diagnostics with CPUID/XGETBV and instruction-execution probes.
5. Test on PS4 only after host preflight. Record hardware results separately from QEMU results.

Keep the original Ruby image, known-good BOOT26/BOOT27 recovery bundles, and development signing material intact. Never write the physical PS4 disk without explicit operator authorization.
