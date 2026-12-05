# BOOT28 task ledger

## December 4 evening runtime update

- Completed: Candidate 012 assembly and recorded AVB/partition readback checks; direct EROFS crypto-pair parity against Candidate 011.
- Completed: identified older QEMU kernel selection; assembled and checksum-checked bundle 002 with Candidate 011's Virtio-capable kernel and compiled debug init.
- QEMU-tested: bounded KVM run `candidate012-fast-kvm-003` reached Android first-stage and mounts, then vendor BoringSSL SIGILL triggered reboot; root ADB and boot completion remain false. Historical runs differ in CPU, kernel and initramfs, and cannot isolate an image regression.
- Remaining: root ADB, boot completion, Ruby desktop, process-visible CPUID/XSTATE, strict-profile validation, OpenCV diagnosis and physical PS4 acceptance.
- Evidence: [current handoff](BOOT28/HANDOFF.md), [crypto parity](BOOT28/reports/candidate012-crypto-parity-2026-12-04.json), [QEMU audit](BOOT28/reports/qemu-environment-audit-2026-12-04.json). This update supersedes older candidate-availability statements below.

## December 4 partition correction and candidate update

- QEMU-tested: Candidate 013 mounted physical `GBVENDOR` at `/vendor`; the earlier Candidate 013 `vendor_a` library replacement therefore did not change the BoringSSL library used by the failing vendor service.
- Implemented and host-validated: added a raw GBVENDOR EROFS replacement path with ownership, mode, timestamp, and SELinux-xattr round-trip verification. Candidate 014 contains that image and passes vbmeta verification, logical-partition readback, and GBVENDOR EROFS checks.
- QEMU-tested: bounded Candidate 014 KVM run passed both BoringSSL self-tests after the GBVENDOR correction, but `aconfigd-system` and `keystore2` still SIGILLed; the run timed out without boot completion or authorized ADB.
- Remaining: identify and fix the earliest Jaguar-incompatible userspace instruction path. No Ruby desktop, graphics, or physical PS4 acceptance is claimed.
- Evidence: [partition candidate pipeline](BOOT28/validation/partition-candidate-pipeline.md), [Candidate 014 assembly report](BOOT28/reports/candidate014-gbvendor-assembly-2026-12-04.json).


Status as of 4 December 2026. The [engineering handoff](BOOT28/HANDOFF.md) is the source of truth for active host paths and detailed build evidence. This ledger summarizes delivery state without treating compile success as boot or hardware acceptance.

## Completed

- Consolidated the public repository onto its sole default branch, `cleanroom`, while retaining prior branch history in the merge ancestry.
- Added a full Android 17 manifest containing 1,087 pinned project revisions and a clean-room bootstrap workflow. Completed revision-level parity against `repo manifest -r`: all 1,087 project paths, names, normalized remotes, and resolved commits match. All eleven core patches pass reverse-apply checks. The full project-by-project evidence, local status inventory, and patch hashes are in [`source-parity-2026-12-04.json`](BOOT28/reports/source-parity-2026-12-04.json).
- Added the Android Soong x86_64 Jaguar variant (`-march=btver2`) while retaining generic runtime CPU dispatch in the Cuttlefish compile context.
- Integrated the AIDL HWC3 legacy-KMS backend and Minigbm/Jaguar source changes into the tracked AOSP patch series. Host mock regressions cover modesetting, fences, page flips, framebuffer lifetime, timeout recovery, and disable handling.
- Ran `m nothing` successfully against the active complete Android 17 source checkout.
- Completed the earlier Cuttlefish-reference component build on 4 December: 8,384 Ninja actions in 54:01 with four jobs. It included HWC3, Minigbm, `com.android.runtime`, apexd, and nonsecure KeyMint. The requested `init` target resolved to a FAKE package and `adbd` to a host executable, so neither is evidence of a device init/adbd build. Artifact hashes are in the [Cuttlefish build report](BOOT28/build-reports/targeted-components-2026-12-04.json).
- Completed dedicated PS4 product graph validation for `gb01_ps4-cp2a-userdebug`, Android 17/API 37, Jaguar target variant, and generic runtime CPU dispatch. The initial `m -j6 nothing` passed in 21:10; after adding authenticated ADB TCP, a full regenerated Soong/Kati graph passed `m -j2 nothing` in 27:07. Generated metadata confirms `AdbKeys=device/sony/ps4/adb_keys` and `persist.adb.tcp.port=5555`. Neither graph-only command compiled Android product binaries; the targeted PS4 component build is recorded separately. See [`product-graph-2026-12-04.json`](BOOT28/reports/product-graph-2026-12-04.json).
- Completed a targeted PS4 product component build with 20,435 Ninja steps in 1:30:26 and exit status 0. It compiled first- and second-stage init, `apexd`, the runtime and ADB APEXes, device `adbd`, HWC3 DRM, the Minigbm allocator/mapper, and log persistence. Artifact hashes and the exact command are in the [PS4 build report](BOOT28/build-reports/ps4-targeted-components-2026-12-04.json). No complete partition image was assembled.
- Hardened bootstrap and product staging checks pass: 27 bootstrap tests and 20 PS4 product tests, including local ADB key validation, idempotency, and safe migration of the old product backup. Six QEMU ADB-key tests cover the Android RSA-2048 payload structure, rejection of malformed and OpenSSH keys, and host key selection. Python syntax checks and `git diff --check` pass for the current changes.
- Wired authenticated ADB through AOSP's `PRODUCT_ADB_KEYS`; the staging utility copies only the operator's Android-format RSA-2048 public key into the local AOSP product source and validates its 524-byte AOSP payload structure. Backups now live under `.boot28-local-backups/` at the AOSP root so product discovery cannot treat them as a second product. The QEMU harness no longer injects an unsupported key kernel argument and selects the paired host private key via `ADB_VENDOR_KEYS`, with networking forwarded only to loopback. The PS4 `adb_keys` module compiled successfully and its 727-byte product-partition output matches the staged public key. The regenerated product graph includes `persist.adb.tcp.port=5555`; the property build.prop and authenticated guest session remain unbuilt and untested.
- Captured the ACK 6.18.21 PS4 source snapshot, portable kernel configuration, and kernel-only BOOT28 probe bundle. The probe has not established a PS4 Android userspace boot.
- Assembled an earlier separate raw HWC3 candidate and completed host image preflight. It is not assembled from the 4 December targeted build outputs and has not been booted on PS4; see the [development image candidate](BOOT28/validation/development-image-candidate.md) and [host preflight](BOOT28/validation/host-preflight.md).
- Recorded host VINTF and SELinux policy checks for the earlier HWC3 candidate. Those checks apply to their identified artifacts and do not establish current-candidate runtime behavior.
- Updated the public documentation for Fish and Bash workflows on native Linux, Arch/CachyOS, Debian, and Debian under WSL2. Added a project navigation index and contribution guide.

## In progress

- Module discovery is complete; see [module inventory](BOOT28/reports/module-inventory-2026-12-04.json). The six-job PS4 build is complete and recorded above. Its module selection does not establish APEX activation, boot behavior, Ruby compatibility, or hardware composition. No image is assembled yet. KeyMint, Gatekeeper, SharedSecret, SecureClock, and Weaver were not part of this PS4 target batch.
- Establish the minimum compatible Android runtime replacement set, including linker, Bionic, crypto, compression, APEX signing, linker namespaces, symbol versions, and Ruby framework compatibility.
- Complete PS4 Android product integration while preserving the existing Ruby desktop and PS4 boot, kernel, and graphics stack. The current product tree remains a scaffold; it has not selected a first-stage fstab or integrated Ruby runtime assets.
- Generated Ninja settings confirm `ALLOW_PERMISSIVE_SELINUX=1` for Jaguar first-stage init and libinit; see [compiler-setting evidence](BOOT28/reports/init-debug-flags-2026-12-04.json). Integrate and runtime-test the development `userdebug` configuration, permissive SELinux boot behavior, authenticated root ADB, and persistent AVC/logcat collection. The key input is now staged in the active source tree, but component compilation does not establish these behaviors in a booted image.
- Validate KeyMint, Gatekeeper, SharedSecret, SecureClock, and any supported Weaver implementation. Do not represent software HALs as hardware-backed security.
- Complete VINTF and SELinux integration for the assembled candidate, including init service declarations, contexts, permissions, and permissive development logging.
- Resolve the Candidate 011 OpenCV AVX-baseline rejection with Jaguar CPUID, XCR0, and instruction-execution evidence.
- Finish reproducible strict-TCG and KVM QEMU profiles, including the separation of Virtio graphics results from PS4 Liverpool validation. No new assembled raw candidate currently exists on the active 1 TB HDD. Candidate 011 is available on the mounted 640 GB archive at `/run/media/majorxghost/276eaec5-e001-40ca-a909-7eab06b48e7b1/BOOT28-assembled-candidate-011/BOOT28-development.raw` with its partition readbacks and prior QEMU runs; its reported SHA-256 is `0d8bfafc9b29f48f0b8f14161c611834b82d9c2b0c5fa94476abedb8a1805ed9`. Preserve it as the runtime recovery baseline. Read-only EROFS inspection shows Candidate 011 is not a debug candidate: `/system/build.prop` says `ro.build.type=user`, `ro.debuggable=0`, and its product partition lacks `/etc/security/adb_keys`; it also ran SELinux enforcing. The image assembler now extracts source `super` metadata from the selected source image instead of relying on a prior worktree path. The next QEMU run needs a new candidate with the PS4 userdebug init, authenticated ADB key/property and updated AVB product descriptor. The graph-only validation did not produce that image.
- Resolve the Kati warning about OTA VINTF kernel requirements and the external prebuilt PS4 kernel before image/package assembly.

## Physical PS4 acceptance pending

- Boot the assembled Android candidate, retain stable init and SystemServer, and reach Android boot completion.
- Start HWC3, SurfaceFlinger, and the original Ruby desktop without recurring service restarts.
- Verify physical 1920×1080 HDMI output and RadeonSI rendering on Liverpool/Gladius. Host AMDGPU, Virtio, and configured display modes are not substitutes for this evidence.
- Validate USB input, networking, audio, application launch, persistent logging, frame pacing, and sustained performance.
- Keep SELinux permissive only in the authorized development candidate; final release must run enforcing.

## Recovery and publication constraints

- Preserve the original Ruby image and BOOT26/BOOT27 recovery bundles. Build candidates independently and retain hashes.
- Do not format, repartition, or write to physical PS4 storage as part of development without explicit operator authorization.
- Do not publish AVB private keys, signing credentials, proprietary Googlebook/Ruby content, user data, or PS4 firmware.
- The clean-room repository reproduces the pinned open-source checkout and patches and now includes a PS4 product scaffold. It does not yet reproduce a complete PS4 image without validated partition integration and locally supplied Ruby assets.
