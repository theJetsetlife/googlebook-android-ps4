# Jaguar ISA compatibility audit

## Scope and current state

The audit uses LLVM's AMD Jaguar `btver2` feature profile and scans executable ELF sections with Capstone, then checks flagged addresses independently with LLVM `llvm-objdump`. The strict QEMU profile uses one Aeolia sample's AMD Family 22, Model 17, Stepping 3 identity and observed feature flags; this is not a claim that every PS4 SKU has identical CPUID. The report records file hashes, instruction encodings and operand widths, VMA and file offsets, available function names, dynamic dependencies, init service seeds, and boot-chain priority. It can scan EROFS/EXT4 images, ZIP-based APEX/APK/JAR files, boot images, and compressed CPIO ramdisks. Results are cached by SHA-256, CPU profile, decoder schema and Capstone version. Dependency closure follows exact ELF interpreter paths and selects shared-library candidates using Android partition and bootstrap paths while retaining other basename matches for review. This is a static path model; linkerconfig namespaces and runtime-loaded libraries still require separate confirmation.

The Jaguar baseline is LLVM `btver2`, cross-checked against AMD's Jaguar feature matrix in the GDC 2024 optimization guide (page 19) and the published Aeolia PS4 `/proc/cpuinfo` sample for DG1000FGF84HT. That sample reports AMD Family 22, Model 17, Stepping 3 and includes AES, PCLMULQDQ, AVX, F16C, BMI1, XSAVEOPT, MOVBE, SSE4.x, and AMD-specific features; it does not include RDRAND, AVX2, BMI2, FMA, or VAES. The InstLatx64 index independently lists Jaguar for Sony PS4 as signature `00710FXX`, but links no detailed PS4 CPUID dump. These references support the documented Jaguar feature family and one Aeolia SKU sample; they do not prove identical masks across every PS4 revision.

The strict QEMU profile now models the observed family/model/stepping and enables AES-NI, PCLMULQDQ, XSAVEOPT and the observed compiler-baseline features while keeping AVX2, BMI2, FMA, RDRAND and VAES disabled. QEMU 11.1.3 TCG cannot expose `fxsr-opt`, `osvw`, `topoext`, or `misalignsse`; the run report records those gaps instead of claiming exact CPUID equivalence. The OpenCV `system.cpp` reference checks OSXSAVE and XCR0 before accepting AVX support, so the inspected AVX dispatch path does not assume CPUID AVX alone is sufficient. Machine-readable profile provenance is embedded in `scripts/run-boot28-qemu-probe.py`.

Static instruction presence does not establish reachability. The report marks exact runtime observations when logs contain the loaded-object offset. Other findings stay uncertain until code-path analysis or runtime validation establishes their dispatch behavior. A classification map can add source-backed findings; an emulator entry is accepted only for an exact validated instruction encoding, not every instruction with a matching mnemonic.

## Candidate 016 bootstrap blocker and causal classification

Candidate 016's corrected strict profile reached Android first-stage init and mounted system, vendor, and product. Its apparent `apexd-bootstrap` progress was a QEMU false pass: QEMU 11.1.3 TCG accepted VEX.128 VAES when CPUID.VAES was clear. The final QEMU patch keeps CPUID.AES gating for legacy AES but requires CPUID.VAES for all VEX forms, and a standalone TCG guest passes legacy AES while observing #UD for both VAES widths (`BAUUP`, exit 33). With that decoder fixed, Candidate 016 rerun against the existing kernel again faults in `apexd-bootstrap` at bytes `c4 e2 71 de c8`, the expected unsupported 128-bit VAESDEC; the kernel reports the instruction as unhandled. The run then follows the configured APEX failure reboot. This distinguishes the QEMU decoder issue from the separate kernel-emulator coverage gap.

The faulting instruction resolves inside the shared Abseil hash function `hash_internal::CombineLargeContiguousImplOn64BitLengthGt32` in `libprotobuf-cpp-full-6.33.5-absl20260526.so`, a dependency of `apexd-bootstrap`. Source analysis shows the central Abseil implementation chooses AES hashing at compile time without runtime dispatch. The stale candidate's AES intrinsic was lowered by Android LLVM to VAES, yielding a defective baseline encoding for Jaguar. The source remediation enables verified Jaguar AES/PCLMUL but forces the central and ANGLE-vendored Abseil AES rounds to explicit legacy `aesenc`/`aesdec` opcodes; the grouped rebuild and disassembly audit are pending.

There was also a separate gap in the opt-in kernel ISA emulator: its VAES classifier accepted only VEX.L=1 (256-bit) opcodes, although `emu_vaes()` already handles a 16-byte length. The reproducible source patch now admits both widths and compiled in the guarded ACK build. On the same Candidate 016 image under corrected QEMU, the rebuilt kernel proceeds past the unsupported 128-bit VAESDEC, and `apexd-bootstrap` activates 46 APEX packages; the new run reports no unhandled Jaguar instruction, init SIGILL, or kernel panic. This validates the observed emulation path in that workload, not all VAES semantics or PS4 hardware. The bounded run later remains incomplete because `prng_seeder` cannot resolve a Rust `clap_builder`/`core::fmt::Debug::fmt` symbol. The report is [`candidate016-vaes128-kernel-validation-2026-12-05.json`](reports/candidate016-vaes128-kernel-validation-2026-12-05.json). This kernel coverage issue is separate from the Abseil compile-time encoding defect.

The candidate's five system ELFs containing the exact same Abseil hash body are `libprotobuf-cpp-full`, `libprotobuf-cpp-lite`, `pbtombstone`, `service.incremental`, and `libGLESv2_angle`. The first four use the central Abseil/protobuf dependency group; ANGLE carries its own vendored Abseil and receives a separate source patch. Candidate 017 rebuilt all five as one group; replacing just one library would leave the other copies unchanged.

## Candidate 017 post-rebuild runtime classification

The five rebuilt ELF files passed the static Jaguar audit with zero unsupported or unverified instructions, decode errors, scan issues, or recorded ISA runtime faults. This narrows the original VAES encoding defect but does not validate every runtime-dispatch path or explain a process crash.

Two valid strict Jaguar TCG runs and one fast-KVM host-CPU diagnostic of Candidate 017 reached first-stage init, mounted system/vendor/product, and scanned 46 preinstalled APEXes. In all three, `apexd-bootstrap` then exited with SIGSEGV and init followed its configured `bootstrap-apexd-failed` reboot policy. The reboot is downstream of the service failure. Run 001 also logged an ext4 rescuer-kthread creation failure and loop38 mount failure; neither the second TCG run nor the KVM run reproduced those messages, but the service SIGSEGV recurred. No process backtrace or tombstone identified the faulting instruction or object.

Causal classification from the available evidence:

- Unsupported Jaguar instruction: not observed; neither valid run recorded an unhandled instruction or init SIGILL.
- Incorrect QEMU CPU feature configuration: a TCG-only explanation is weakened because fast KVM with the host CPU reproduced the same bootstrap SIGSEGV. This does not establish which runtime path failed, and KVM is not Jaguar compatibility evidence.
- Defective runtime CPU dispatch: not identified. Static instruction checks do not prove the dispatch decision or memory safety at runtime.
- Missing instruction in the kernel ISA emulator: not observed in these runs.
- ext4 workqueue failure: intermittent observation in run 001 only; it is not established as the recurring SIGSEGV cause.
- Earliest repeatable failure: `apexd-bootstrap` SIGSEGV during APEX activation/mount processing, with the direct cause unresolved pending process-level tracing.

All three runs used Candidate 017 SHA-256 `3101ae150bda2d0865ce3cd4cc209fdf337cf26d27d5070b9b5c9ec83f3255d2`, kernel SHA-256 `c7a6daa5de9337ff6772724b8b83e3c04743494873eda9b23110a452b2fbd4f5`, identical generated bootargs, and disposable QCOW2 overlays over a read-only raw backing image. Full run evidence is in [the Candidate 017 runtime report](reports/candidate017-jaguar-runtime-2026-12-05.json).

## First confirmed boot-chain findings

Candidate 007, SHA-256 `c7b8714461a172750eb8f1b44254dc760007dc8e64ad3fb83d9eab288575ba7d`, reaches SELinux compilation under Jaguar-shaped QEMU. The carried `/system/lib64/liblzma.so` has SHA-256 `481f2d652fcc8487b990883b4465e8820b7d076865a7d93979939852c209442c`; the kernel log records an invalid-opcode trap at file offset `0xc04a`, which decodes as AVX2 `vpbroadcastd`. The `secilc` process independently receives SIGILL before init's later fatal handling reaches that `liblzma` fault.

The candidate `secilc` is a 64-bit Android ELF with `DT_NEEDED` entries `libc.so`, `libm.so`, and `libdl.so`; its Android symbol-version requirements include `LIBC`, `LIBC_N`, and `LIBC_Q`. Capstone plus LLVM independently confirmed 96 unsupported instructions in `secilc`: 52 AVX2 and 44 BMI2. Its recovered ELF is stripped, so current static evidence does not identify every containing source function or the exact SIGILL instruction. This establishes an independent incompatibility risk; the `liblzma` fault does not explain the earlier `secilc` SIGILL.

The pinned `external/selinux/secilc` source was rebuilt with the Android 17 Jaguar Soong variant, including a Jaguar-built static `libsepol`. The stripped output SHA-256 is `b5a4d30a6654f99d2312bf8a1ee557d4af64583d386355de7a5266f12a309ac5`; the unstripped output is `dc725cc8efad290f6f94a69f930589175907b21c71c7b12df01cbb994d9fd061`. Both pass Capstone and LLVM checks with zero AVX2, BMI2, or other unsupported instructions; 2,234 AVX instructions and 22 BMI1 instructions match the conservative Jaguar profile. The output retains `/system/bin/bootstrap/linker64` and the candidate's same `libc.so`, `libm.so`, and `libdl.so` dependencies. The focused build used the exact Soong intermediate target `out/soong/.intermediates/external/selinux/secilc/secilc/android_x86_64_jaguar/secilc`; `ALLOW_MISSING_DEPENDENCIES=true` was scoped to that single build invocation. The replacement remains staged outside the image until the complete runtime dependency closure and candidate integrity are checked.

An existing AOSP Android 17 Jaguar-variant `liblzma.so` is available at the build output. It preserves SONAME `liblzma.so`, the same `DT_NEEDED` set, all 241 exported dynamic symbol names, and the same `libc.so` version requirements as the carried library. Its expected image metadata is root:root, mode 0644, and SELinux type `system_lib_file` from the Android 17 `/system/lib(64)?` file-context rule. The overlay copy is kept outside Git and has not been inserted into or signed into a new image.

The first Jaguar build output had 193 unsupported-extension instructions per shared library: 53 AVX2, 56 SHA-NI, and 84 VAES. Source tracing showed 149 in dispatched SHA-NI, AVX2, or VAES paths, but 44 VAES instructions in `AesCbc_Encode_HW`, `AesCbc_Decode_HW`, and `AesCtr_Code_HW` were selected by `CPU_IsSupported_AES()` alone. Adding a `target("aes,no-vaes")` attribute was insufficient: Android LLVM still lowered its 128-bit AES intrinsics to VAES instructions despite the `-vaes` function attribute. The first relink disassembly caught this, and that output was not staged.

Patch `0008-lzma-keep-vaes-out-of-aes-dispatch.patch` now uses explicit legacy AES-NI assembly for the AES-only routines. The patched Jaguar shared library rebuilt successfully with `-march=btver2`; SHA-256 is `2193266299bce552147c9a6f354cc4e7956e0acf8b47f2440266caf21b0ca2f9` (unstripped: `bfaceed09881c29c34352999bb31f43a564c4ddc70d32191c121b9b233cb3008`). Disassembly confirms that `AesCbc_Encode_HW`, `AesCbc_Decode_HW`, and `AesCtr_Code_HW` contain legacy AESENC/AESDEC instructions and no VAES; `AesCbc_Decode_HW_256` and `AesCtr_Code_HW_256` retain VAES and AVX2 only in the separate path guarded by `CPU_IsSupported_VAES_AVX2()`. The AVX2 `LzFind_SaturSub_256` and SHA-NI `Sha256_UpdateBlocks_HW` paths also match their source dispatch checks. The final library keeps SONAME `liblzma.so`, the same three `DT_NEEDED` libraries, 241 exported dynamic symbol names, and matching `LIBC`/`LIBC_N` requirements. Its AES instructions still depend on AES CPUID support, which remains unverified on the physical PS4. The new library remains outside candidate images pending the full audit and image integrity checks.

The existing kernel-emulator v3 host suites were compiled and run on a host exposing AVX2 and BMI2. They passed 114,688 base AVX2/BMI2 comparisons, 131,072 additional AVX2 comparisons, 253,952 new AVX2 comparisons, and 3,074 modeled dispatch/register/memory checks. The dispatch suite exercises the emulator headers with mocked register and user-memory operations; it does not validate Linux's real instruction decoder, FPU context handling, trap delivery, or PS4 hardware. v3 documentation still lists FMA3 and EVEX/AVX-512 as unsupported, plus uncommon AVX2 encodings and precise page-fault semantics as limitations.

## Boot-critical dependency-closure findings

The path-aware static dependency resolver selected the candidate's `/system/bin/bootstrap/linker64`, bootstrap `libc.so`, `libm.so`, `libdl.so`, `libdl_android.so`, and `ld-android.so` for the rebuilt `secilc`. The first closure audit found unguarded VAES in Abseil's `LowLevelHashLenGt64` and `CombineLargeContiguousImplOn64BitLengthGt32` functions. `external/abseil-cpp/absl/hash/internal/hash.cc` enables this implementation at compile time for SSE4.2+AES and has no runtime CPU dispatch at those call sites. Android LLVM emitted VAES from 128-bit AES intrinsics. Patch `0009-abseil-hash-legacy-aesni.patch` first constrained the encoding, then the init audit showed that AES-NI itself was still unguarded and Jaguar support is product-specific. The patch now selects Abseil's existing portable hash implementation in both `absl_hash` variants. Rebuilt linker SHA-256 is `5c1c6978910d85af52ef9d01a0881f99207841bfa6c49a204e59e2707b8c9293`; its scan has no AES-NI, VAES, or VPCLMULQDQ findings. It retains 602 AVX2/BMI2 sites in source-verified Bionic IFUNC and zstd CPUID-dispatched paths, plus 20 legacy PCLMUL sites behind zlib's CPUID check. The offset-level classifications are in `validation/bootstrap-linker-classifications.json`; the full report remains outside Git at `isa-audit-linker-jaguar-002-classified.json`.

The same rebuilt linker initially contained 20 VEX VPCLMULQDQ instructions in zlib's `crc32_sse42_simd_`. Source tracing found the routine is selected after CPUID checks for SSE2, SSE4.2, and PCLMULQDQ, but not VPCLMULQDQ. The 128-bit PCLMUL intrinsics had been strengthened by Android LLVM to VEX encodings. Patch `0010-zlib-legacy-pclmul-dispatch.patch` uses explicit legacy PCLMULQDQ instructions in the SSE4.2 CRC and folding routines and leaves zlib's separate AVX-512 routine and threshold check unchanged. The rebuilt linker has zero VPCLMULQDQ findings; PCLMUL sites now decode as legacy forms. The source dispatch checks the PCLMUL CPUID bit, but physical PS4 support for PCLMUL still needs confirmation.

The remaining linker AVX2/BMI2 findings now have source-backed dispatch paths. Bionic's portable-SIMD x86-64-v3 object is deliberately compiled with AVX2, BMI2 and the rest of v3 enabled, but the Jaguar build compiles `ifuncs.cpp` with `-march=btver2`, so its `__AVX2__` shortcut is not defined. The resolver then checks runtime AVX2 before selecting any v3 implementation; the source comment records the upstream assumption that CPUs with AVX2 support the v3 feature set. This will be confirmed against Jaguar-shaped QEMU CPUID before boot acceptance. zstd's linker objects are also compiled with `-march=btver2`, without `-mbmi2`; its defaults therefore retain `DYNAMIC_BMI2` and `STATIC_BMI2=0`. The specialized zstd code is selected through CPUID BMI1/BMI2 checks and propagated flags. These sites are classified as correctly guarded, pending the runtime probe. The rebuilt closure report remains outside the repository at `isa-audit-secilc-linker-closure-001.json`; it has zero decoder issues and contains the rebuilt `secilc` with no unsupported instructions; after both fixes it reports 807 unsupported instruction sites (337 AVX2 and 470 BMI2) and 36 unverified AES/PCLMUL instructions across the seven ELFs. The new linker preserves the old `ld-android.so` SONAME, dynamic section, and dynamic symbol table. Do not stage that closure into an image until runtime dispatch checks and image metadata/signature validation are complete.

The candidate 007 system scan covers 2,096 x86-64 ELFs and found 399,464 unsupported-extension sites, 7,919 unverified-feature sites, and 60 extraction/decode issues. These are instruction sites rather than confirmed boot failures. The approximately 488 MB JSON report and cache remain on healthy local storage. The separate vendor/product/system_ext/kernel partition and ramdisk scan is still running.

The rebuilt `secilc` SHA-256 is `b5a4d30a6654f99d2312bf8a1ee557d4af64583d386355de7a5266f12a309ac5`. In the focused independent audit it contains zero unsupported or unverified instructions. The audit scanned seven ELF files from its closure staging tree; the resolved runtime closure contains six, with no unresolved dependencies: `secilc`, the updated Jaguar linker, bootstrap `libc.so`, `libdl.so`, `libm.so`, and `ld-android.so`. The staging tree also contains `libdl_android.so`, which is not pulled into this closure. The only incompatible-extension sites in the closure are in the linker and Bionic `libc`; source analysis maps them to runtime AVX2/BMI2 dispatch, while PCLMUL sites remain protected by zlib's runtime PCLMUL check. The offset-level evidence is in `validation/secilc-linker-closure-classifications.json`; the detailed report stays outside Git.

### Init rebuild and first-stage risk batch

The candidate's original first- and second-stage init each contained VAES in Abseil hashing and VPCLMULQDQ in zlib CRC folding, in addition to AVX2/BMI2 and SHA-NI routines. Patch `0009` now disables Abseil's compile-time AES implementation for both `absl_hash` and `absl_hash_notls`, selecting the existing portable hash implementation while PS4 AES-NI CPUID support remains unverified. Patch `0010` keeps both zlib SSE4.2 CRC paths on legacy PCLMULQDQ encoding. Android 17 Jaguar init targets rebuilt successfully after these changes (2,787 steps for the initial batch and 114 incremental steps after the Abseil fallback change).

The staged, isolated rebuild outputs are `init_first_stage` SHA-256 `b4932e07c935ce6c13365a119ed8b29e1ed766a7026142ba24e41bcffecb33be` and `init_second_stage` SHA-256 `2151387fc931dbd861237509584265cb08509ff0371b7086704bd5ca65028cf4`. Their focused Capstone and LLVM scan reports zero VAES, VPCLMULQDQ, AES-NI, and decode issues. It still finds 1,505 unsupported-extension sites (AVX2, BMI2 and SHA-NI) plus 108 legacy PCLMUL sites whose Jaguar availability is unverified. Source tracing associates every site with a guarded optimization path: Bionic's runtime x86-64-v3 IFUNC resolver, zstd's CPUID-gated `DYNAMIC_BMI2` paths, BoringSSL's SHA plus SSSE3 check, or zlib's SSE2/SSE4.2/PCLMUL check. The offset-level records are in `validation/init-jaguar-classifications.json`; the full report is kept outside Git at `isa-audit-init-patched-002-classified.json`.

These binaries remain audit artifacts, not image replacements. First-stage init is static with no `DT_NEEDED` entries; second-stage init uses `/system/bin/bootstrap/linker64` and retains the same 18 `DT_NEEDED` libraries as the previous candidate binary. Both retain executable mode 0755. Android ownership, SELinux labels, AVB digest/signature and image metadata still need validation during a batched candidate assembly. Jaguar-shaped QEMU runtime dispatch validation is also pending.

The five verified binaries are staged as an isolated overlay for candidate 007: ramdisk `/init`, system `/system/bin/init`, `/system/bin/secilc`, `/system/bin/bootstrap/linker64`, and `/system/lib64/liblzma.so`. The install hashes, expected root ownership and modes are in `validation/isa-remediation-batch-001.json`. The combined focused audit covers all five files, reports zero decode issues, and classifies all 2,428 feature findings as guarded paths. The 40 remaining VAES sites are in liblzma's explicitly AVX2/VAES-dispatched AES path; the 172 AES/PCLMUL sites with product-specific support remain behind runtime feature checks. No unguarded VAES, VPCLMULQDQ, or AES-NI path remains in this overlay. Its complete per-instruction report remains outside Git.

The overlay dependency merger, `scripts/boot28-isa-overlay-report.py`, replaces matching ELFs in the saved candidate scan and recomputes affected dependency closures without rescanning unchanged system binaries. The resolver now carries the bootstrap-linker namespace through transitive dependencies. With the overlay, first-stage init resolves as a static single-file closure; second-stage init resolves 34 ELFs with no unresolved edges; and `secilc` resolves six ELFs with no unresolved edges. The merge also reports 105 other closures affected by the changed shared `liblzma.so`; broader APEX/linker-namespace resolution for those unrelated services remains under audit.

## Rebuild the Jaguar bootstrap linker

Apply the source patches from `patches/aosp17/README.md`, then rebuild this exact intermediate with the pinned Android 17 checkout. The resulting linker is for audit staging; candidate image assembly still requires the rest of the verified compatibility batch and metadata checks.

```fish
set -gx AOSP "$HOME/BOOT28/aosp-source/android17-full"
cd "$AOSP"
env TARGET_PRODUCT=aosp_cf_x86_64_pc TARGET_RELEASE=cp2a TARGET_BUILD_VARIANT=userdebug ALLOW_MISSING_DEPENDENCIES=true build/soong/soong_ui.bash --make-mode out/soong/.intermediates/bionic/linker/linker/android_x86_64_jaguar/linker64
```

Equivalent Bash invocation:

```bash
export AOSP="$HOME/BOOT28/aosp-source/android17-full"
cd "$AOSP"
env TARGET_PRODUCT=aosp_cf_x86_64_pc TARGET_RELEASE=cp2a TARGET_BUILD_VARIANT=userdebug ALLOW_MISSING_DEPENDENCIES=true build/soong/soong_ui.bash --make-mode out/soong/.intermediates/bionic/linker/linker/android_x86_64_jaguar/linker64
```

The current verified patched output SHA-256 is `5c1c6978910d85af52ef9d01a0881f99207841bfa6c49a204e59e2707b8c9293`. `ALLOW_MISSING_DEPENDENCIES` is scoped to this command only. The earlier output remains preserved as a separate artifact, but it predates Abseil's portable-hash fallback and must not be used for image assembly.

## Install audit dependencies

```sh
python3 -m venv /path/to/isa-audit-venv
/path/to/isa-audit-venv/bin/pip install -r scripts/requirements-isa-audit.txt
```

## Run the audit

Scan an extracted tree, filesystem images, APK/APEX archives, and boot artifacts by supplying repeated labeled options. Use a writable cache directory on healthy storage:

```sh
/path/to/isa-audit-venv/bin/python scripts/boot28-isa-audit.py \
  --candidate candidate-name \
  --root system=/path/to/system-tree \
  --erofs-image vendor=/path/to/vendor.img \
  --archive product-apks=/path/to/app.apk \
  --boot-image boot=/path/to/boot.img \
  --json-out /path/to/report.json \
  --summary-out /path/to/report.md \
  --cache-dir /path/to/isa-cache
```

Pass a previous JSON report to `--baseline` to compare candidate findings. `--cpu-profile`, `--source-map`, `--symbol-map`, `--classification-map`, `--emulator-inventory`, and `--runtime-log` accept JSON/text inputs for hardware evidence, source provenance, matching unstripped symbols, source-backed reachability classification, validated emulator encodings, and runtime fault offsets. Classification-map keys may be `sha256:file_offset:feature`. Do not mark an opcode form emulator-supported without semantic and kernel-path validation.

## Open audit work

- Recompute the completed system report with the path-aware closure schema; investigate its 60 extraction/decode issues and classify boot-priority findings by source and dispatch.
- Finish the vendor, product, system_ext, ODM and installed APEX/APK payload scan, followed by boot and recovery ramdisks.
- Confirm Bionic IFUNC AVX2 and zstd BMI2 guards in the rebuilt linker and init at runtime under Jaguar-shaped QEMU.
- Verify every unsupported instruction in priority boot binaries against CPU dispatch, manually written assembly, source and the active kernel emulator revision.
- Check exact PS4 CPUID bits before treating AES/PCLMUL optimizations as available.
- Do not assemble or sign a replacement image until the boot-critical batch has source-backed classifications and ABI, ownership, permission, SELinux, AVB and APEX checks.
