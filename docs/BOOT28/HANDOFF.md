# BOOT28 project handoff

Updated 2026-12-04. This handoff describes the current Android 17 / Googlebook Ruby desktop port for PlayStation 4 and the live development workspace. It replaces older handoffs with stale source paths and build status.

## Product and acceptance target

Preserve the original Googlebook Ruby desktop and existing PS4 stack: ACK 6.18.21 kernel, Jaguar x86_64 CPU and ISA emulator, Liverpool/Gladius AMDGPU, Mesa RadeonSI/RADV, Minigbm, AIDL HWC3 V5, and the PS4 legacy KMS display path. The target is a bootable, interactive Android 17/API 37 `userdebug` system with permissive SELinux during development, authenticated root ADB, stable Android services, physical keyboard/mouse input, and eventually hardware-accelerated 1920x1080 at 60 Hz. Do not present QEMU/Virtio success as PS4 hardware validation.

## GitHub repository

- Canonical repository: <https://github.com/theJetsetlife/googlebook-android-ps4>
- Default and only branch: `cleanroom`.
- The consolidation commit preserves the prior remote branch heads in its ancestry while keeping the clean-room source tree. The GitHub repository description identifies the project as Android 17 Googlebook/Ruby development for PS4.
- Do not commit AVB private keys, signing credentials, proprietary Googlebook/Ruby images or firmware. The GitHub repo contains pinned manifests, source patches, scripts, build instructions, and validation notes.

## Current source and build workspace

- Full Android source checkout: `/home/majorxghost/GB01/BOOT28-build-storage/aosp-source/android17-full` on the 1 TB HDD, mounted from `/dev/sdc1` as ext4.
- Repo enumerated 1,087 projects in that checkout. The checked-in full manifest is `docs/BOOT28/aosp/manifests/android17-full-pinned.xml` (1,087 pinned projects; SHA-256 `9c198bb3d1f42bad6ec813cd5660c75eafcfcbf6a4255fafceedfdd7d0afbadb`).
- Each of the nine patches in the `core` profile passed a reverse `git apply --check` against its corresponding active AOSP project, confirming that the current source contains those patch changes. This targeted check does not replace a full `repo status` or revision-by-revision manifest comparison.
- A second Android tree and Candidate 011/QEMU artifacts are on the 640 GB Toshiba volume at `/run/media/majorxghost/276eaec5-e001-40ca-a909-7eab06b48e7b1`. Its `default.xml` lists 1,087 projects, but the saved `sync.log` reports `Cannot checkout platform/development`. Repo also failed to write its trace file there with `Read-only file system`. Treat this as a read-only historical source/evidence archive, not the verified active checkout; no repair or writes were made to it.
- Active build output: `/home/majorxghost/GB01/aosp-out` on NVMe, linked into the source checkout as `out`. Do not remove or move it during an active build.
- Product: `aosp_cf_x86_64_pc-cp2a-userdebug`, Android 17/API 37. `TARGET_ARCH=x86_64`, `TARGET_ARCH_VARIANT=jaguar`, `TARGET_CPU_VARIANT=generic`; target code uses Jaguar `btver2` while runtime dispatch remains generic. This is a Cuttlefish compile context, not a completed PS4 product definition.
- AOSP `m nothing` previously completed successfully for this product configuration. The current targeted compilation is a separate run.

### Live targeted build

The active command is equivalent to:

```fish
cd /home/majorxghost/GB01/BOOT28-build-storage/aosp-source/android17-full
set -gx OUT_DIR /home/majorxghost/GB01/aosp-out
bash -c 'source build/envsetup.sh && lunch aosp_cf_x86_64_pc-cp2a-userdebug && m -j4 android.hardware.composer.hwc3-service.drm gralloc.minigbm libgbm com.android.runtime init adbd apexd android.hardware.security.keymint-service.nonsecure'
```

At the last direct poll on 2026-12-04, Soong reported 5,911 of 8,495 actions (69%). It was compiling HWC3, Minigbm, Android runtime, init, adbd, apexd, and nonsecure KeyMint dependencies. No terminal build result has been observed. Compiler warnings appeared; no fatal compile error had appeared in the captured output. The build is not a full system image build.

The NVMe had about 34 GiB free at that poll. Keep the live output directory. Move or remove other large workspaces only after their contents and archive copies are checked.

## Reproducible inputs and known limits

- The clean-room bootstrap script, pinned full AOSP manifest, Jaguar/Android patches, PS4 ACK 6.18.21 source patch, and portable kernel config are tracked in this branch. Follow `CLEANROOM-BUILD.md` on native Linux, Debian, or Debian under WSL2.
- `scripts/boot28-build-deps.py` is included as an experimental static Ninja closure scanner. It passed Python syntax and `--help` checks; its analysis output has not yet been independently validated against the active build graph.
- The active checkout has not yet completed a full all-project `repo status`/manifest comparison against the tracked patch set. Verify its local project diffs and patch application before claiming byte-for-byte reproduction.
- Full image reproduction still lacks the exact Mesa 26.3.1 source provenance, a committed PS4 Android product definition, and operator-supplied proprietary Ruby assets. Private signing identities remain local-only.
- The current build has not established a complete Android image, successful boot, permissive SELinux, root ADB, Ruby desktop startup, or hardware acceleration.

## Existing evidence and unresolved failures

- Host HWC3 legacy-KMS regression coverage passed for mode setting, acquire fences, page flips, error recovery, framebuffer lifetime, timeout quarantine and CRTC disable. This is host-side regression evidence, not PS4 display evidence.
- Earlier QEMU runs reached Android first-stage init and later started HWC3/SurfaceFlinger/Zygote/SystemServer in a bounded Virtio probe, but did not reach `sys.boot_completed=1`; camera crashes and other service failures remained. Virtio is not Liverpool validation.
- Candidate 011 camera-provider crashes narrowed to OpenCV's AVX baseline rejection, followed by a null-write failure path. The exact rejected feature and CPUID/XCR0 evidence remain unresolved. See `validation/candidate011-opencv-and-debug-logging.md`.
- A Ruby bootstrap `linker64` GFNI instruction caused SIGILL in earlier strict Jaguar QEMU evidence. A Jaguar-compatible replacement passed a scoped host `--list` comparison; that did not boot Android or validate PS4 hardware. Preserve the distinction in `validation` notes and local comparison reports.
- Previous HWC3, kernel, VINTF, SELinux, image and QEMU results are recorded in `docs/BOOT28-TASK-LEDGER.md` and `docs/BOOT28/validation/`. Verify artifacts before reuse; do not infer that historical candidates are the active build output.
- No physical PS4 Android boot, HDMI scanout, RadeonSI acceleration, Ruby desktop interaction, audio, or 60 FPS result is confirmed.

## Next actions

1. Let the current targeted build finish; capture its exit code and inspect produced target artifacts and ELF dependencies.
2. Compare the active checkout's pinned manifest and local diffs with the clean-room manifest and patch series. Export any required unapplied source changes into reproducible patches.
3. Complete the runtime, VINTF, SELinux, Jaguar ISA and APEX checks, then assemble an independent debug candidate with preserved metadata and hashes.
4. Run strict Jaguar TCG and fast KVM profiles separately. Continue OpenCV runtime diagnostics with CPUID/XGETBV and actual instruction probes.
5. Test the candidate on PS4 only after host preflight; record hardware results independently from QEMU results.

Keep the original Ruby image, known-good BOOT26/BOOT27 recovery bundles, and development signing material intact. Never write the physical PS4 disk without explicit operator authorization.
