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
