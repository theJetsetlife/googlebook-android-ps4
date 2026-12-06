# Contributing

Contributions should preserve the Googlebook Ruby desktop target and the existing PS4 kernel and hardware stack. Read the [current handoff](docs/BOOT28/HANDOFF.md) and [task ledger](docs/BOOT28-TASK-LEDGER.md) before changing integration work.

## Development setup

Use the [clean-room build guide](docs/BOOT28/CLEANROOM-BUILD.md) to prepare the pinned Android 17 source. It supports Fish and Bash on native Linux, Arch/CachyOS, Debian, and Debian under WSL2. Keep the full AOSP checkout and build output outside the Git repository.

The repository is private. Keep intermediate work local. At a major milestone, push the source, reproducible steps, and verification evidence together to `cleanroom`, the sole GitHub branch.

## Private Ruby image inputs

Sign in to GitHub and open **Assets** on the [Candidate 016 release](https://github.com/theJetsetlife/googlebook-android-ps4/releases/tag/boot28-ruby-base-candidate016-2026-12-05). It contains the split raw disk, `GBVENDOR.img`, and individual partition images. To download the bundle, check every file against its pinned SHA-256, and restore the raw disk, follow the [clean-room build guide](docs/BOOT28/CLEANROOM-BUILD.md#acquire-the-required-googlebookruby-image-bundle).

## Change requirements

1. Keep Android source revisions in the checked-in pinned manifest. Place AOSP modifications in `patches/aosp17/` and document the affected upstream project, base revision, and application method.
2. Preserve original images and recovery bundles. Build candidates in separate output paths. Do not format, repartition, or write to physical PS4 storage as part of a source change.
3. Keep AVB private keys, signing credentials, user data, PS4 firmware, and generated candidate images out of Git and release assets. The original Googlebook/Ruby base disk and partition images are intentionally included as versioned assets in the private GitHub release, not as ordinary Git files. Do not copy them to public hosting or a public repository.
4. Record reproducible commands, artifact hashes, source revisions, and validation limits in the relevant topic document. Do not report compilation as runtime or hardware validation.
5. Keep changes focused. Update the root README or documentation index when navigation or current project status changes.

## Evidence terminology

Use these terms consistently in reports:

- **Implemented:** source changes are present.
- **Compiled:** the specified build command completed successfully for the recorded target.
- **Host-tested:** behavior passed a named test on the development host.
- **QEMU-tested:** behavior passed in a recorded virtual-machine profile; state whether the profile used KVM, TCG, Virtio, or PS4 device emulation.
- **PS4-tested:** behavior was observed on physical PS4 hardware. State the console model, boot candidate, test steps, and captured evidence.

An x86_64 Cuttlefish compile target, Virtio graphics, or host GPU acceleration does not establish PS4 hardware compatibility.

## Review checklist

Before submitting a change, confirm that documentation names the exact source and target, distinguishes completed results from open work, and does not expose restricted inputs. Include the relevant build or validation output when available. Preserve existing host and PS4 recovery paths.
