# GB01 BOOT22 — independent experimental candidate

Preserve BOOT21. No payload loader edits. No partition or USB writes by these scripts.

## CPU / boot

`build.py` checks BOOT21 SHA256SUMS, verifies ISA3 headers and local config against the embedded BOOT21 config, backs up `isa_emu.c`, configuration and bzImage, adds finite FMA3 (scalar and packed float/double, 132/213/231, alternating and negated variants), reports unhandled #UD bytes, builds #22, and verifies the embedded config exactly. It keeps initramfs and VRAM unchanged, adds only a build marker and an explicit blacklist of three rejected Ruby modules (acpi_cpufreq, snd_hda_core, cdrom). Requires existing PS4 CPUFreq and built-in HDA/CDROM equivalents; does not force-load foreign modules. Blacklisting is containment, not a fix for alias search overhead or a complete module ABI port. Existing security policies and AVB remain unchanged. `--check-only` performs preflight without modifying source. Rollback path printed on build; if build fails it restores the source/config/image. On successful build, original source backed up; remove only the two new headers and restore saved isa_emu.c/config/bzImage if reverting source. Keep BOOT21 USB files available.

FMA implements exact single rounding for finite normal and signed-zero inputs/results, all four rounding modes, masked inexact flags, DAZ inputs; no emulation of NaN/infinity, non-DAZ subnormals, subnormal/overflow output or unmasked inexact. Such cases decline with no destination changes. A missing opcode is logged and still delivers SIGILL. No CPU feature spoofing. Actual libm opcode not yet known; FMA is candidate coverage, not confirmed crash fix. The tests do not prove Linux's decoder, real FPU state or trap handling.

Fish build commands:
```fish
cd ~/Downloads
unzip gb01-boot22.zip
python3 gb01-boot22/build.py --kernel ~/android-kernel-ps4 --boot ~/GB01/boot-jaguar-boot21 --out ~/GB01/boot-jaguar-boot22
```

Equivalent Bash build commands:

```bash
cd "$HOME/Downloads"
unzip gb01-boot22.zip
python3 gb01-boot22/build.py --kernel "$HOME/android-kernel-ps4" --boot "$HOME/GB01/boot-jaguar-boot21" --out "$HOME/GB01/boot-jaguar-boot22"
```

If successful, create the existing deploy function variant (inspect its definition first):
```fish
functions deploy_gb01_boot21 | string replace -a boot21 boot22 | string replace -a BOOT21 BOOT22 | source
funcsave deploy_gb01_boot22
deploy_gb01_boot22
```

For Bash on native Linux, or WSL with this exact USB volume attached and mounted, copy and verify the bundle with:

```bash
set -euo pipefail
src="$HOME/GB01/boot-jaguar-boot22"
dev="$(readlink -f /dev/disk/by-uuid/781E-BE0E)"
[[ -b "$dev" ]] || { echo "SanDisk boot USB not detected" >&2; exit 1; }
[[ -f "$src/SHA256SUMS" ]] || { echo "BOOT22 bundle is incomplete" >&2; exit 1; }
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
Collect next netconsole log, `python3 ~/Downloads/gb01-boot22/check-log.py ~/GB01-netconsole-boot22.log`. `inspect-libm.py /path/to/exact/libm.so` disassembles the reported ELF file offset without rebooting; use the Ruby runtime APEX's libm from the same recovery build, not host glibc. If the actual opcode isn't FMA, provide this output and the unhandled bytes.

## Graphics (separate, source preparation only)

DionKill distro DIY guide: https://dionkill.github.io/ps4-linux-tutorial/distrodiy . The PS4 family and vertex-fetch patches are from your experimental branch (pinned f9af7205f06e012e7fec5daa0d4b82469850b7e6), and AMD minigbm GBM patches from OpenBook commit 6ad829d3f22616458fcc50a6a90b315ba2a01c36. OpenBook's Android 17 recipe is a reference, not a PS4 validation. `graphics.py` applies exact patches with git apply --check to separate copies of local pristine Mesa 26.3.1 and matching Android 17 minigbm source. Supply the local repos, which need the pinned commits available. Stops on mismatches, never silently falls back to vanilla Mesa. Produces Android API 37 Mesa options and conservative candidate graphics properties. RadeonSI GLES first, linear allocation, no Vulkan advertising, no overlay planes. RADV requires separate Liverpool/Neo validation; do not advertise Vulkan yet. Xorg DDX and Arch glibc binaries are not Android components. CLC hunk omitted (CLC not requested); no claim Mesa 26.3.1 hunks actually apply until script runs on source. Must build with NDK r30 and Android dependencies (libelf, libdrm etc.) and check Bionic dynamic dependencies, HAL interface versions, linker namespaces, SELinux labels, explicit sync/PRIME, scanout and actual rendering before staging into GBVENDOR. Do not overwrite original vendor tree or signed partitions. `ro.hwui.use_vulkan=false` is not a complete Vulkan disable; actual feature XML and properties must be reconciled with built drivers and tested. `ps4-graphics.prop` is a proposed fragment, not a bootable overlay. No replacement vendor binaries supplied.

```
python3 graphics.py --mesa /path/to/mesa-26.3.1 --minigbm /path/to/aosp/external/minigbm --ps4-repo /path/to/chromeos-ps4 --openbook /path/to/OpenBook --out ~/GB01/graphics-boot22
```

Host tests in regression.txt. Repeat each using `gcc -O2 -mavx2 -mbmi2 -mfma test_fma.c -o /tmp/test_fma` and `/tmp/test_fma`; test_ops, test_extra, test_batch, test_dispatch, test_fma_dispatch likewise. Use an AVX2/FMA capable host, not the Jaguar itself. No full ACK tree, exact libm binary, Mesa 26.3.1 or AOSP minigbm tree available in this session. The PS4 boot is untested. Graphics is staged separately so a failed graphics build does not prevent the next kernel test.
