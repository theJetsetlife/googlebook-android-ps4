# Init stage selection correction

The Jaguar `init_second_stage` intermediate compiled successfully with SHA-256
`32f4f669f39128886dce01faa97391ff00af56f258483e7ca6f71db7173513ff`.
It belongs at `/system/bin/init`. It has a bootstrap ELF interpreter and shared
library dependencies, so it is unsuitable as the ramdisk root `/init`.

The existing init_boot development candidates through 005 were packaged with
that second-stage binary. Their AVB checks validate image integrity only; they
do not establish executable suitability. Preserve these outputs as diagnostic
artifacts, but do not deploy them. Full image candidate 005 inherits this issue.

The ramdisk packager now rejects an ELF with PT_INTERP or DT_NEEDED entries.
The rejection was exercised against the compiled second-stage binary: it
exited with status 1 before creating the output directory.
Android 17 `system/core/init/Android.bp` declares `init_first_stage` with
`static_executable: true`. Its Jaguar target is:

```
out/soong/.intermediates/system/core/init/init_first_stage/android_ramdisk_x86_64_jaguar/init
```

A scoped build of that target was started with the AOSP prebuilt Ninja and
eight jobs. Build evidence is in the generated-output directory's
`init-first-stage-build.log`; compilation was observed progressing. Successful
linking, static ELF inspection, ramdisk repackaging, AVB signing and a new QEMU
boot remain required. The previous QEMU SIGILL diagnosis does not by itself
prove that replacing first-stage init resolves the full boot path.

## QEMU harness verification scope

Inspection of the decompressed, concatenated probe CPIO archives found two
`first_stage_ramdisk/fstab.android-desktop` entries. The later entry mounts
`/dev/block/by-name/GBVENDOR` at `/vendor` with `wait,first_stage_mount` and no
AVB flag. The earlier entry also omits AVB on its logical vendor mount entries.
Consequently, candidate 003/004 QEMU success at system AVB verification does
not establish vendor verified boot. Offline verification of the signed logical
vendor image remains a separate result.

The next verified-boot harness must mount the signed logical `vendor_a` using
the logical, slotselect and `avb=vbmeta` flags, or supply a separately signed
GBVENDOR descriptor and matching hashtree. Merely updating the raw GBVENDOR
EROFS payload cannot establish this contract. Preserve the existing diagnostic
harness and label its results accordingly. The final duplicate fstab entry
must be considered when generating a replacement archive.

`scripts/prepare-verified-vendor-probe.py` now creates a separate probe archive
with all three vendor mount entries across the two fstab copies changed to
logical, slot-selected vendor with `avb=vbmeta`. It preserves other entry names
and payloads and refuses to overwrite an output. The generated archive SHA-256
is `3f87aaddc292f5e5ac9bffac2123fab5c723b8b4cdcf38d67713e6cd7a38192c`.
Reparsing confirmed all three entries have the required flags; a second
transformation produced identical uncompressed bytes. Runtime AVB remains
unverified until this archive, with the static first-stage init inserted, boots
against the matching signed images. Use
`android17-generated/probe-logical-vendor-avb-001.cpio.gz` as the subsequent
init_boot packager's `--probe-initramfs` input. Other inherited harness settings
remain development settings and are not evidence of final platform acceptance.

## Second-stage dependency check

An isolated host invocation of the staged bootstrap linker against
`system-runtime-candidate-003/tree/system/bin/init` exited 0 and listed 32
mappings. libc, libm, libdl and libdl_android resolved from the staged
`/system/lib64/bootstrap` directory. Other dependencies resolved from the
candidate system libraries. The command was:

```sh
bwrap --unshare-all --die-with-parent --new-session --clearenv --ro-bind /home/majorxghost/BOOT28-work/android17-generated/system-runtime-candidate-003/tree/system /system --proc /proc --dev /dev --dir /linkerconfig -- /system/bin/bootstrap/linker64 --list /system/bin/init
```

This checks dependency mapping before APEX activation; it does not execute
init's entry point or constructors, prove Jaguar instruction compatibility of
every library, or establish an Android boot. The generated compile command
for first-stage `first_stage_init.cpp` also explicitly contains both
`-march=btver2` and `-DFIRST_STAGE_INIT=1`; the static first-stage link is still
pending.
