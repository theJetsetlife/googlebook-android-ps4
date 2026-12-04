# GB01 BOOT23 — batch ISA fixes and separate graphics candidate

Baseline: hardware-tested BOOT22 (ACK 6.18.21 #22). No payload-loader edits, no raw disk writes, no changes to verified partitions or SELinux. BOOT22 remains a recovery boot set.

## Kernel build with Fish

```fish
cd ~/Downloads
unzip gb01-boot23.zip
python3 gb01-boot23/build.py --kernel ~/android-kernel-ps4 --boot ~/GB01/boot-jaguar-boot22 --out ~/GB01/boot-jaguar-boot23
functions deploy_gb01_boot22 | string replace -a boot22 boot23 | string replace -a BOOT22 BOOT23 | source
funcsave deploy_gb01_boot23
deploy_gb01_boot23
```

Equivalent Bash build commands:

```bash
cd "$HOME/Downloads"
unzip gb01-boot23.zip
python3 gb01-boot23/build.py --kernel "$HOME/android-kernel-ps4" --boot "$HOME/GB01/boot-jaguar-boot22" --out "$HOME/GB01/boot-jaguar-boot23"
```

For Bash on native Linux, or WSL with the exact USB volume attached and mounted, copy and verify BOOT23 with:

```bash
set -euo pipefail
src="$HOME/GB01/boot-jaguar-boot23"
dev="$(readlink -f /dev/disk/by-uuid/781E-BE0E)"
[[ -b "$dev" ]] || { echo "SanDisk boot USB not detected" >&2; exit 1; }
[[ -f "$src/SHA256SUMS" ]] || { echo "BOOT23 bundle is incomplete" >&2; exit 1; }
usb="$(findmnt -rn -S "$dev" -o TARGET || true)"
if [[ -z "$usb" ]]; then
    usb=/mnt/gb01-usb
    sudo mkdir -p "$usb"
    sudo mount "$dev" "$usb"
fi
sudo cp -v "$src"/* "$usb/"
(cd "$usb" && sha256sum -c SHA256SUMS)
sync
sudo umount "$usb"
```

Use native Linux for this USB deployment when WSL has not been explicitly given the device through USB pass-through.

`build.py` verifies the previous boot manifest, five existing ISA headers, source anchors, and equality of the local config and the BOOT22 embedded config. It saves the previous kernel/source/config, adds `jaguar_boot23.h`, inserts two small hooks, builds #23, verifies the embedded config remains identical, and packages a fresh directory. Rollback on failure restores the source/config/bzImage, not every intermediate. The original BOOT22 boot directory is unchanged. `--check-only` performs preflight without editing source. Do not rebuild on a different baseline without reviewing it. Full ACK source and BOOT22 bzImage are not present here, so actual kernel compilation and PS4 execution have not been tested in this environment.

## Implemented ISA changes

- VPERMPS (recorded c4e27516c0), 256-bit register and memory; bitwise permutation, including arbitrary NaN representations.
- VBROADCASTSS (recorded c4e27918e0), both widths, register/memory; VBROADCASTSD and VBROADCASTF128 adjacent forms. Scalar memory reads are exact width. VEX-128 zeros upper half.
- MULX (recorded 6767c442bbf6f0), redundant address-size prefixes on register forms only; reuse existing validated BMI2 multiply, preserve flags. Reject memory forms with these prefixes rather than misaddress them. Hook before the normal decoder, within the existing AMD family 16h/user-mode guard.
- Retains prior FMA and other ISA logic; retains decline logging and normal signal delivery. FMA exceptional cases still unsupported. New counters kind 103 (prefixed MULX) and 104 (FP moves).

## Graphics — separate candidate, NOT in the kernel boot bundle

`graphics.py` prepares Mesa 26.3.1 and Android minigbm sources from the existing pinned PS4/OpenBook patches. This is the same source preparation as BOOT22. `graphics-properties.patch` is a new actual diff against the provided Ruby vendor build.prop (verified against the uploaded archive). It requests native Mesa GLES, non-Vulkan HWUI/RenderEngine, no overlay planes, linear minigbm, and conservative color handling. It does not install a Vulkan driver or change the stock Intel Vulkan property; those remain an explicit blocker for Vulkan-dependent applications.

After a local Android 17 AOSP build of patched minigbm and a Bionic Mesa build, `graphics-stage.py --vendor PATH --hal-vendor PATH --mesa-vendor PATH --out PATH` creates a separate replacement-file candidate. It checks required artifacts, stock property hash, x86-64 Android ELF dependency names, SONAMEs for replacements, and a coarse stock consumer symbol check. It does not verify full linker namespaces, actual ABI/SELinux/VINTF compatibility, firmware, ISA suitability, or graphics output. No actual replacement binaries were supplied, built, or deployed. Do not apply the property patch by itself; it would select a missing GLES implementation. Existing HWC is retained for first testing.

Ruby archive evidence: the allocator, mapper and gralloc depend on libminigbm_gralloc.so; its exact backend strings include i915 and virtio_gpu but not amdgpu. That is consistent with allocator status 1 but does not establish the internal reason without logd. Stock HWC and allocator both restart SurfaceFlinger on failure. Stock vendor has Intel Vulkan.

## Module issues

BOOT22 still emitted 11 module ABI mismatch errors, including the three blacklisted names. Do not force loading mismatched modules. `module-audit.py --kernel ~/android-kernel-ps4 --log PATH` checks built-in module provenance and relevant local config. Full replacement of verified vendor_dlkm needs separate matched artifacts and image integration; it is not implemented here. BOOT23 preserves the kernel config and blacklist, rather than making speculative changes.

## Regressions

```sh
python3 ~/Downloads/gb01-boot23/run-tests.py
python3 ~/Downloads/gb01-boot23/check-log.py ~/GB01-netconsole-boot23.log
```

See `regression.txt` and `hardware-boot22.txt`. New host tests plus earlier tests were executed here. No claims of full CPU ISA conformance, module ABI repair, or working AMD graphics. Next hardware gate: no recorded VPERMPS/VBROADCASTSS/prefixed MULX SIGILL; logd and HWC remain up; allocator diagnosis becomes observable. Desktop success requires graphics artifacts and sustained SurfaceFlinger/Zygote, not just their initial start.
