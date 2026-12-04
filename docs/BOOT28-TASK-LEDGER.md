# BOOT28 task ledger

Status as of 4 December 2026. The [engineering handoff](BOOT28/HANDOFF.md) is the source of truth for active host paths and detailed build evidence. This ledger summarizes delivery state without treating compile success as boot or hardware acceptance.

## Completed

- Consolidated the public repository onto its sole default branch, `cleanroom`, while retaining prior branch history in the merge ancestry.
- Added a full Android 17 manifest containing 1,087 pinned project revisions and a clean-room bootstrap workflow. The active checkout enumerates 1,087 projects, but its manifest SHA differs from the pinned export; full revision-level parity is not yet established.
- Added the Android Soong x86_64 Jaguar variant (`-march=btver2`) while retaining generic runtime CPU dispatch in the Cuttlefish compile context.
- Integrated the AIDL HWC3 legacy-KMS backend and Minigbm/Jaguar source changes into the tracked AOSP patch series. Host mock regressions cover modesetting, fences, page flips, framebuffer lifetime, timeout recovery, and disable handling.
- Ran `m nothing` successfully against the active complete Android 17 source checkout.
- Completed the 4 December targeted Android build: 8,384 Ninja actions, four jobs, successful Soong exit. The batch included HWC3, Minigbm, `com.android.runtime`, init, adbd, apexd, and nonsecure KeyMint. Artifact hashes are in the [build report](BOOT28/build-reports/targeted-components-2026-12-04.json).
- Captured the ACK 6.18.21 PS4 source snapshot, portable kernel configuration, and kernel-only BOOT28 probe bundle. The probe has not established a PS4 Android userspace boot.
- Assembled an earlier separate raw HWC3 candidate and completed host image preflight. It is not assembled from the 4 December targeted build outputs and has not been booted on PS4; see the [development image candidate](BOOT28/validation/development-image-candidate.md) and [host preflight](BOOT28/validation/host-preflight.md).
- Recorded host VINTF and SELinux policy checks for the earlier HWC3 candidate. Those checks apply to their identified artifacts and do not establish current-candidate runtime behavior.
- Updated the public documentation for Fish and Bash workflows on native Linux, Arch/CachyOS, Debian, and Debian under WSL2. Added a project navigation index and contribution guide.

## In progress

- Compare every active AOSP project revision and local diff with the checked-in pinned manifest and patch set. The project count matches, but the manifest hash does not.
- Establish the minimum compatible Android runtime replacement set, including linker, Bionic, crypto, compression, APEX signing, linker namespaces, symbol versions, and Ruby framework compatibility.
- Complete the PS4 Android product integration while preserving the existing Ruby desktop and PS4 boot, kernel, and graphics stack.
- Integrate the development `userdebug` configuration, permissive SELinux boot behavior, authenticated root ADB, and persistent AVC/logcat collection. The compiled Cuttlefish targets do not yet establish these behaviors in a PS4 image.
- Validate KeyMint, Gatekeeper, SharedSecret, SecureClock, and any supported Weaver implementation. Do not represent software HALs as hardware-backed security.
- Complete VINTF and SELinux integration for the assembled candidate, including init service declarations, contexts, permissions, and permissive development logging.
- Resolve the Candidate 011 OpenCV AVX-baseline rejection with Jaguar CPUID, XCR0, and instruction-execution evidence.
- Finish reproducible strict-TCG and KVM QEMU profiles, including the separation of Virtio graphics results from PS4 Liverpool validation.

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
- The clean-room repository reproduces the pinned open-source checkout and patches. It does not yet reproduce a complete PS4 image without the PS4 product definition and locally supplied Ruby assets.
