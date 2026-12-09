# BOOT28 physical PS4: Berberis native bridge experiment (2026-12-08)

Status: standalone ARM64 execution reported PASS on physical PS4; application JNI integration NOT TESTED. Follow-up to diagnostics PR #12. Keep the xHCI overcurrent/tasklet storm and Conscrypt SHA-NI installation bottleneck separate.

## Physical observations

* AMD family 22 model 28, AuthenticAMD Jaguar, AVX and BMI1 exposed; no AVX2, BMI2, FMA or SHA-NI in the reported CPU flags.
* Minecraft 1.26.32.2 (com.mojang.minecraftpe) installed for user 10; PackageManager reports primaryCpuAbi=arm64-v8a. Activity resolves to .MainActivity. Installation eventually finished after severe SHA-NI emulation overhead; this is not a gameplay result.
* Repeated launch logs show Houdini 17.0.0_z.39885.g RELEASE entering app mode then failing initialization with 0x00010002. Native loader subsequently rejects ARM64 libc++_shared.so as EM_AARCH64 (183) instead of EM_X86_64 (62). Exact proprietary error meaning unknown.
* Both bridges ship in Ruby. libndk_translation.so (9038928 bytes), ndk_translation_program_runner_binfmt_misc_arm64 (101848 bytes), guest linker and Bionic, EGL/GLES/Vulkan and JNI proxies are present. Secondary zygote uses libzygote_species_android_native.so; its presence alone does not establish translation.
* /system/build.prop sets ro.dalvik.vm.native.bridge=libhoudini.so, ro.dalvik.vm.isa.arm64=x86_64, ro.berberis.is_2nd_native_bridge=true, ro.berberis.version=16.0.0. The active binfmt handlers point to /system/bin/houdini64.
* Ruby's /system/etc/init/berberis_arm_or_arm64.rc registers ARM64 executable handlers when libndk_translation.so is selected and bind mounts /system/lib64/berberis/arm64 onto /system/lib64/arm64 when the secondary bridge flag is true.
* Active system root is EROFS on system-verity (dm-7), system_a is dm-0, verity enforcing, verifiedbootstate orange. Standard adb remount unavailable on the hybrid build. No live system image or property was modified.

## Reproduce the standalone smoke test

On the host (Clang/LLD):

```sh
mkdir -p ~/ps4-diagnostics/berberis
printf '%s\n' '.global _start' '.text' '_start:' 'mov x0, #42' 'mov x8, #93' 'svc #0' |
  clang --target=aarch64-linux-gnu -fuse-ld=lld -nostdlib -static -x assembler - -o ~/ps4-diagnostics/berberis/arm64-test
file ~/ps4-diagnostics/berberis/arm64-test
adb push ~/ps4-diagnostics/berberis/arm64-test /data/local/tmp/arm64-test
adb shell chmod 755 /data/local/tmp/arm64-test
adb shell 'p=/data/local/tmp/arm64-test; timeout 30 /system/bin/ndk_translation_program_runner_binfmt_misc_arm64 "$p" "$p"; echo "EXIT=$?"'
```

Operator reported EXIT=42 on physical hardware. This tests a small ARM64 instruction sequence and exit syscall, not general ISA correctness, JNI, dynamic linking, rendering, or performance. The runner is invoked explicitly so the active Houdini binfmt handlers remain untouched.

## Controlled application bridge candidate

Prefer changing the exact system image's original property file, rather than assuming a vendor override will work. AOSP init loads vendor after system but checks vendor_init property permissions and later partitions can override values (see [PropertyLoadBootDefaults and LoadProperties](https://android.googlesource.com/platform/system/core/+/master/init/property_service.cpp)). Ruby's exact init policy must be verified before relying on a vendor override. Do not weaken SELinux or verified boot to make the experiment work.

The new staging helper is opt-in, checks all four observed properties and refuses duplicate, missing or unexpected values and existing output files. It changes exactly one assignment, preserving all other bytes. Extract the property file from the **exact selected known-good system_a image** using the existing host tooling; don't reuse a live pulled prop from a different candidate.

```sh
python3 scripts/stage-boot28-berberis.py --source "$EXTRACTED_SYSTEM_TREE/system/build.prop" --output "$STAGED_BUILD_PROP"
diff -u "$EXTRACTED_SYSTEM_TREE/system/build.prop" "$STAGED_BUILD_PROP"
sudo python3 scripts/build-runtime-system-candidate.py \
  --system-partition "$SYSTEM_A_INPUT" \
  --replace-file "system/build.prop=$STAGED_BUILD_PROP" \
  --avbtool "$AVBTOOL" --fec "$FEC" --output "$NEW_CANDIDATE_DIR"
```

These are operator-supplied absolute paths. Do not combine with --system-build-prop in this experiment: preserve existing debug configuration from the exact candidate. The existing builder checks round-trip metadata and adds the system hashtree footer; it explicitly does not sign/rebuild the top-level vbmeta or deploy. Complete the repository's matching super/vbmeta assembly and validation pipeline, preserve original image and known-good rollback, and obtain approval before any physical storage write. Do not dd the live dm device. No new proprietary binaries or game files are included.

## Acceptance gates

1. Verify the one-line diff, all source and output hashes, filesystem metadata roundtrip, matching verified boot descriptors and complete candidate provenance. Check remaining property files for competing assignments. Validate a bootable rollback before deployment.
2. Boot controlled QEMU candidate (strict Jaguar configuration where applicable), verify sys.boot_completed, both zygotes, root ADB, native x86_64 app regression and no new crash loops. Distinguish emulation from hardware evidence.
3. On a separately authorized physical test, verify getprop ro.dalvik.vm.native.bridge returns libndk_translation.so, guest bind mount and both binfmt handlers point to Berberis; capture fresh init/nativebridge/nativeloader logs. No blind zygote restart or live property hacking.
4. Repeat the exit=42 test; exercise a minimal ARM64 JNI app, then launch existing Minecraft as user 10 with adb shell am start --user 10 -n com.mojang.minecraftpe/.MainActivity. Verify native library loading and absence of architecture mismatch, then separately measure actual graphics, input, audio and gameplay. Capture any unsupported instruction traps and GPU faults.
5. Revert to known-good image if boot or native x86_64 regressions occur. Track xHCI overcurrent and Conscrypt APEX performance as independent workstreams.

Current PR is source-only staging and documentation, not a built, signed, deployed or validated Android application fix. Local uncommitted changes were not available for inspection.
