# GB01 BOOT24 — PS4 Jaguar / Android 17

Builds on BOOT23 (ACK 6.18.21). Keep BOOT23 boot files and custom GBRUNCH backup as recovery. No payload loader, AVB, SELinux, FPU, storage configuration, or signed APEX changes. No cryptographic operations are skipped.

## Changes

1. Register-only ADCX, ADOX and MULX fast path before the general decoder. Exact prefix/opcode/ModRM checks, 32/64-bit results, carry/overflow isolation, destination alias handling, and bounded length. Memory forms and other encodings use the previous decoder. One instruction per trap; no cross-instruction batching. This removes decode and classifier work but not exception entry/exit. Does not establish that the older implementation was incorrect or that the current stall is resolved.
2. Remove redundant vector arithmetic during opcode recognition, by using the same classifier with zero lanes; real arithmetic still executes once. Existing dispatch order and register/memory semantics preserved.
3. Existing global ISA samples now include PID and TGID; `inspect-boot24.py` associates them with init service names. ASLR addresses alone cannot identify a process.
4. Optional separate repair of eight confirmed `insmod` directives in custom `/oem/init.gbrunch.rc`. Five are only skipped if corresponding ACK features are built in; three Intel Wi-Fi modules are excluded for PS4. Requires exact observed commands and expected action. The remaining three vendor/system module ABI errors are not addressed; module ABI checks are not weakened.
5. Carry forward BOOT23 graphics source preparation/staging tools (unchanged). AMD allocator, Mesa and HWC binary compilation/deployment remains outstanding. No speculative security HAL change, no changes to ext4 casefold or blkio permissions in this build.

## Build on CachyOS (Fish)

```fish
cd ~/Downloads
unzip gb01-boot24.zip
python3 gb01-boot24/run-tests.py
python3 gb01-boot24/test_tools.py
python3 gb01-boot24/build.py --kernel ~/android-kernel-ps4 --boot ~/GB01/boot-jaguar-boot23 --out ~/GB01/boot-jaguar-boot24 --jobs 2
```

Equivalent Bash build commands:

```bash
cd "$HOME/Downloads"
unzip gb01-boot24.zip
python3 gb01-boot24/run-tests.py
python3 gb01-boot24/test_tools.py
python3 gb01-boot24/build.py --kernel "$HOME/android-kernel-ps4" --boot "$HOME/GB01/boot-jaguar-boot23" --out "$HOME/GB01/boot-jaguar-boot24" --jobs 2
```

The build uses exact BOOT23 header hashes, verifies the local config against the embedded BOOT23 config, and checks the new embedded config for equality. Backups in `.gb01-boot24-backup-*` contain source, config and prior kernel. On failure the builder restores those files; build intermediates may remain. A second application is rejected. Use `--check-only` with the same arguments for preflight. Two build jobs selected for the recently overheating laptop; increase only if temperatures are stable.

```fish
functions deploy_gb01_boot23 | string replace -a boot23 boot24 | string replace -a BOOT23 BOOT24 | source
funcsave deploy_gb01_boot24
deploy_gb01_boot24
```

For Bash on native Linux, or WSL with the exact USB volume attached and mounted, copy and verify BOOT24 with:

```bash
set -euo pipefail
src="$HOME/GB01/boot-jaguar-boot24"
dev="$(readlink -f /dev/disk/by-uuid/781E-BE0E)"
[[ -b "$dev" ]] || { echo "SanDisk boot USB not detected" >&2; exit 1; }
[[ -f "$src/SHA256SUMS" ]] || { echo "BOOT24 bundle is incomplete" >&2; exit 1; }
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

## Separate optional GBRUNCH repair

Run on the laptop only with PS4 powered off and external Android HDD attached. Verify the exact external device with `lsblk -o NAME,TRAN,MODEL,PARTLABEL,UUID,MOUNTPOINTS`. The observed GBRUNCH filesystem UUID is `86352ffa-1644-458f-a61a-ee80580bf2a4` (not GBLOG and not the SanDisk boot drive). Mount the verified GBRUNCH partition at `/mnt/gb01-oem` (if already mounted, use its actual mount root; do not mount twice). Example for an unmounted verified partition:

```fish
set dev (readlink -f /dev/disk/by-uuid/86352ffa-1644-458f-a61a-ee80580bf2a4)
lsblk -o NAME,TRAN,MODEL,PARTLABEL,UUID,MOUNTPOINTS "$dev"
sudo mkdir -p /mnt/gb01-oem
sudo mount -o ro "$dev" /mnt/gb01-oem
sudo python3 ~/Downloads/gb01-boot24/repair-oem.py --kernel ~/android-kernel-ps4 --rc /mnt/gb01-oem/init.gbrunch.rc
```

The same read-only preflight in Bash is:

```bash
set -euo pipefail
dev="$(readlink -f /dev/disk/by-uuid/86352ffa-1644-458f-a61a-ee80580bf2a4)"
lsblk -o NAME,TRAN,MODEL,PARTLABEL,UUID,MOUNTPOINTS "$dev"
sudo mkdir -p /mnt/gb01-oem
sudo mount -o ro "$dev" /mnt/gb01-oem
sudo python3 "$HOME/Downloads/gb01-boot24/repair-oem.py" --kernel "$HOME/android-kernel-ps4" --rc /mnt/gb01-oem/init.gbrunch.rc
```

This is a dry run; inspect the diff. The following apply step writes the custom GBRUNCH partition. Run it only with explicit operator authorization, after confirming the external USB identity and preserving a backup:

```fish
sudo mount -o remount,rw /mnt/gb01-oem
sudo python3 ~/Downloads/gb01-boot24/repair-oem.py --kernel ~/android-kernel-ps4 --rc /mnt/gb01-oem/init.gbrunch.rc --apply
sync
sudo umount /mnt/gb01-oem
```

The optional write step in Bash is:

```bash
set -euo pipefail
sudo mount -o remount,rw /mnt/gb01-oem
sudo python3 "$HOME/Downloads/gb01-boot24/repair-oem.py" --kernel "$HOME/android-kernel-ps4" --rc /mnt/gb01-oem/init.gbrunch.rc --apply
sync
sudo umount /mnt/gb01-oem
```

The apply path checks the mount root, actual filesystem UUID, GPT partition label and parent transport `usb`, refuses unexpected config/RC or preexisting backup, preserves file mode/ownership and uses an atomic replacement. Rollback: restore `init.gbrunch.rc.boot23-backup` on the same verified mounted custom partition. Alternatively use `--out` to create a separate candidate file without any device edits. No automatic disk modification by the kernel builder. If the source differs, stop and supply the original RC; do not force.

## Capture

Start netconsole before booting. Keep the existing network configuration; save as `~/GB01-netconsole-boot24.log`. After the test, run this shell-neutral command from Bash or Fish:

```sh
python3 ~/Downloads/gb01-boot24/inspect-boot24.py ~/GB01-netconsole-boot24.log
```

Inspect whether `art_boot` completes, `odsign.key.done` appears, and the sampled TGID maps to `gbrunch.keymint` or another service. Compare trap rate and elapsed time to BOOT23. Stable logd, all 46 APEXes, userdata, keystore2, SELinux enforcing, and existing hardware support must remain. No desktop or kernel performance improvement claimed without PS4 testing.
