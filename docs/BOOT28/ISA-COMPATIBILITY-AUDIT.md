# Jaguar ISA compatibility audit

## Scope and current state

The audit is being built around an AMD Family 16h conservative CPU profile and scans executable ELF sections with Capstone, then checks flagged addresses independently with LLVM `llvm-objdump`. The report records file hashes, instruction encodings and operand widths, VMA and file offsets, available function names, dynamic dependencies, init service seeds, and boot-chain priority. It can scan EROFS/EXT4 images, ZIP-based APEX/APK/JAR files, boot images, and compressed CPIO ramdisks. Results are cached by SHA-256, CPU profile, decoder schema and Capstone version. Dependency closure follows exact ELF interpreter paths and selects shared-library candidates using Android partition and bootstrap paths while retaining other basename matches for review. This is a static path model; linkerconfig namespaces and runtime-loaded libraries still require separate confirmation.

The default profile treats BMI1 as supported; the AMD Family 16h documentation lists BMI1 for the relevant models. It treats AVX2, BMI2, FMA3/4, SHA-NI, VAES, GFNI, VPCLMULQDQ, ADX, AVX-512 and other later extensions as unsupported. AES and PCLMULQDQ remain unverified pending exact PS4 CPUID evidence. A QEMU family-16 CPU model is useful for controlled probes but does not establish the physical console's exact feature bits.

Static instruction presence does not establish reachability. The report marks exact runtime observations when logs contain the loaded-object offset. Other findings stay uncertain until code-path analysis or runtime validation establishes their dispatch behavior. A classification map can add source-backed findings; an emulator entry is accepted only for an exact validated instruction encoding, not every instruction with a matching mnemonic.

## First confirmed boot-chain findings

Candidate 007, SHA-256 `c7b8714461a172750eb8f1b44254dc760007dc8e64ad3fb83d9eab288575ba7d`, reaches SELinux compilation under Jaguar-shaped QEMU. The carried `/system/lib64/liblzma.so` has SHA-256 `481f2d652fcc8487b990883b4465e8820b7d076865a7d93979939852c209442c`; the kernel log records an invalid-opcode trap at file offset `0xc04a`, which decodes as AVX2 `vpbroadcastd`. The `secilc` process independently receives SIGILL before init's later fatal handling reaches that `liblzma` fault.

The candidate `secilc` is a 64-bit Android ELF with `DT_NEEDED` entries `libc.so`, `libm.so`, and `libdl.so`; its Android symbol-version requirements include `LIBC`, `LIBC_N`, and `LIBC_Q`. Capstone plus LLVM independently confirmed 96 unsupported instructions in `secilc`: 52 AVX2 and 44 BMI2. Its recovered ELF is stripped, so current static evidence does not identify every containing source function or the exact SIGILL instruction. This establishes an independent incompatibility risk; the `liblzma` fault does not explain the earlier `secilc` SIGILL.

The pinned `external/selinux/secilc` source was rebuilt with the Android 17 Jaguar Soong variant, including a Jaguar-built static `libsepol`. The stripped output SHA-256 is `b5a4d30a6654f99d2312bf8a1ee557d4af64583d386355de7a5266f12a309ac5`; the unstripped output is `dc725cc8efad290f6f94a69f930589175907b21c71c7b12df01cbb994d9fd061`. Both pass Capstone and LLVM checks with zero AVX2, BMI2, or other unsupported instructions; 2,234 AVX instructions and 22 BMI1 instructions match the conservative Jaguar profile. The output retains `/system/bin/bootstrap/linker64` and the candidate's same `libc.so`, `libm.so`, and `libdl.so` dependencies. The focused build used the exact Soong intermediate target `out/soong/.intermediates/external/selinux/secilc/secilc/android_x86_64_jaguar/secilc`; `ALLOW_MISSING_DEPENDENCIES=true` was scoped to that single build invocation. The replacement remains staged outside the image until the complete runtime dependency closure and candidate integrity are checked.

An existing AOSP Android 17 Jaguar-variant `liblzma.so` is available at the build output. It preserves SONAME `liblzma.so`, the same `DT_NEEDED` set, all 241 exported dynamic symbol names, and the same `libc.so` version requirements as the carried library. Its expected image metadata is root:root, mode 0644, and SELinux type `system_lib_file` from the Android 17 `/system/lib(64)?` file-context rule. The overlay copy is kept outside Git and has not been inserted into or signed into a new image.

The first Jaguar build output had 193 unsupported-extension instructions per shared library: 53 AVX2, 56 SHA-NI, and 84 VAES. Source tracing showed 149 in dispatched SHA-NI, AVX2, or VAES paths, but 44 VAES instructions in `AesCbc_Encode_HW`, `AesCbc_Decode_HW`, and `AesCtr_Code_HW` were selected by `CPU_IsSupported_AES()` alone. Adding a `target("aes,no-vaes")` attribute was insufficient: Android LLVM still lowered its 128-bit AES intrinsics to VAES instructions despite the `-vaes` function attribute. The first relink disassembly caught this, and that output was not staged.

Patch `0008-lzma-keep-vaes-out-of-aes-dispatch.patch` now uses explicit legacy AES-NI assembly for the AES-only routines. The patched Jaguar shared library rebuilt successfully with `-march=btver2`; SHA-256 is `2193266299bce552147c9a6f354cc4e7956e0acf8b47f2440266caf21b0ca2f9` (unstripped: `bfaceed09881c29c34352999bb31f43a564c4ddc70d32191c121b9b233cb3008`). Disassembly confirms that `AesCbc_Encode_HW`, `AesCbc_Decode_HW`, and `AesCtr_Code_HW` contain legacy AESENC/AESDEC instructions and no VAES; `AesCbc_Decode_HW_256` and `AesCtr_Code_HW_256` retain VAES and AVX2 only in the separate path guarded by `CPU_IsSupported_VAES_AVX2()`. The AVX2 `LzFind_SaturSub_256` and SHA-NI `Sha256_UpdateBlocks_HW` paths also match their source dispatch checks. The final library keeps SONAME `liblzma.so`, the same three `DT_NEEDED` libraries, 241 exported dynamic symbol names, and matching `LIBC`/`LIBC_N` requirements. Its AES instructions still depend on AES CPUID support, which remains unverified on the physical PS4. The new library remains outside candidate images pending the full audit and image integrity checks.

The existing kernel-emulator v3 host suites were compiled and run on a host exposing AVX2 and BMI2. They passed 114,688 base AVX2/BMI2 comparisons, 131,072 additional AVX2 comparisons, 253,952 new AVX2 comparisons, and 3,074 modeled dispatch/register/memory checks. The dispatch suite exercises the emulator headers with mocked register and user-memory operations; it does not validate Linux's real instruction decoder, FPU context handling, trap delivery, or PS4 hardware. v3 documentation still lists FMA3 and EVEX/AVX-512 as unsupported, plus uncommon AVX2 encodings and precise page-fault semantics as limitations.

## Running the utility

Install the pinned Python decoder dependency:

```sh
python3 -m venv /path/to/isa-audit-venv
/path/to/isa-audit-venv/bin/pip install -r scripts/requirements-isa-audit.txt
```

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

- Finish the candidate 007 system scan, then scan vendor, product, system_ext, ODM and installed APEX/APK payloads, followed by boot and recovery ramdisks.
- Resolve the precise `secilc` instruction and its complete system-library dependency closure; build an Android-target Jaguar binary from pinned source if needed.
- Verify every unsupported instruction in priority boot binaries against CPU dispatch, manually written assembly, source and the active kernel emulator revision.
- Check exact PS4 CPUID bits before treating AES/PCLMUL optimizations as available.
- Do not assemble or sign a replacement image until the boot-critical batch has source-backed classifications and ABI, ownership, permission, SELinux, AVB and APEX checks.
