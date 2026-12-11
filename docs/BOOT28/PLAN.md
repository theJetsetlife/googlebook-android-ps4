# BOOT28 plan

The working plan, on one page. [PLAN-platform-stability.md](PLAN-platform-stability.md) keeps the detail,
evidence and history behind every row (its section 7 sequence and 7c register are superseded by this page; nothing
there was deleted). Fixed rules: ENG variant only; the physical PS4 is the only runtime acceptance environment;
no property, CPU, thermal, attestation or build-identity spoofing ([hardware policy](HARDWARE-COMPAT-POLICY.md));
Ruby's desktop services are adapted, never removed to make a boot pass; the SSD flash is the last step.

## Operating principle

Native first, static rewrite second, runtime emulation last.

1. **Build for Jaguar** wherever source exists (the R01 libraries, the BPF programs, the EC service, Berberis).
2. **Rewrite closed binaries ahead of time.** The static recompiler is a permanent build stage: it removes BMI2 and
   AVX2 from every x86-64 ELF in `system`, `vendor` and GBVENDOR and writes a per-file ledger. A new Ruby release
   needs no new patches.
3. **The kernel emulator is a diagnostic**, not a dependency. What the rewriter leaves (four-byte encodings, EVEX,
   gathers) is counted per file against a reviewed baseline, and first-boot counters decide what to rewrite next.
4. **Only ARM applications use binary translation routinely.**
5. **Releases are incremental.** A new Ruby build is hashed, diffed against the pinned one by content, and only new or
   changed binaries are processed ([incremental releases](INCREMENTAL-RELEASES.md)).

## Gates, re-evaluated

An earlier result stays on record; a gate is marked *superseded* when its inputs changed, never deleted.

| Gate | Earlier result | What changed | Status | Closes when |
| --- | --- | --- | --- | --- |
| **R01** native libcrypto, libssl, libz, libhwui | Built, byte-checked | Patch 0023 adds the BoringSSL symbol the donor libraries need; SurfaceFlinger, cameraserver and audioserver stay donor binaries (the pinned AOSP snapshot and the donor libraries are different versions and the native builds do not link) | Valid; re-run by the sealed G01 consumer build | G01 consumer build passes and the link gate finds the symbol exported |
| **P04** provenance | 116 entries, 8 explained changes | The donor changes with a Ruby update | Valid for the pinned build; **re-derive on adoption** | Diff against the new lock is unchanged or explained |
| **R02C** native platform authority, ODM | Properties and identity set | The ARM64 properties are checked by the readiness script | Valid; confirm on the assembled image | `boot28-arm64-readiness.py` passes on the candidate |
| **R03** service inventory | Not run on an assembled image | EC service, camera overrides and the native services change the set; a new Ruby can too | **Superseded**; run on the assembled image | Every service has a recorded decision; health HAL reads `ps4-ac`/`ps4-battery` |
| **R04** CPU baseline | A full audit of the earlier image (4,205 binaries) | The measure changes: the audit counted unsupported instructions; the recompiler removes them ahead of time | **Re-scoped**: zero BMI2, per-file residual within the committed baseline, AVX-512 dispatch-gated, emulator inventory with no unexplained decline. The audit re-run is incremental (cache by content hash) | Ledger gate passes; baseline file committed from the first reviewed ledger |
| **Link** whole-image dynamic dependencies | Did not exist | Added after native builds failed to link against donor libraries | **New hard gate** in G01 (APEX libraries included) | No unresolved symbol or library beyond the committed baseline |
| **Recompile ledger** | Did not exist | Static recompiler stage | **New hard gate** in G01 | No BMI2 left; no file exceeds its residual ceiling |
| **GBLOG** log partition | Never mounted | Formatted FAT32 at assembly, mounted by init | **New check** in G01 (filesystem must fit the partition, under one cluster unused) | Read-back passes at assembly |
| **G01** sealed candidate run | An earlier sealed run produced the image that booted once | Device policy, service overrides, native EC service, camera package, the static recompiler and three new stage gates changed its inputs | **Superseded**; one sealed run is in progress on the pinned Ruby build as a pipeline proof, and the run that is flashed is the one on the adopted Ruby build | Source lock sealed and CI replay clean beforehand; every stage passes; link, recompile-ledger and GBLOG gates pass |
| **R05** signed ENG image | Pending | Needs the final kernel and a new vbmeta digest | Pending | After G02 and the final G01 |
| **G02** ACK 6.18.21 kernel | Booted on the PS4; Rust-binder build flashed | Still missing: UVC/media (K1), emulator patches (K2), logging (K5), netfilter and wakelocks (K6) | Pending: **one** combined rebuild | Every option survives `olddefconfig`; boots; netconsole shows the log |
| **G03** physical acceptance (25 steps) | One early boot, failed on services and ISA | Not run on the current design | Pending | All 25 steps per southbridge variant owned; steps 14 and 15 are the desktop and app-launch checks |
| **G04** speed | Not run | Counters now come from a recompiled image | Pending | Chrome page load and Play services idle measured |
| **G05** reproducibility | Not run | The pipeline is cache-assisted | Pending | A clean checkout rebuilds to the same hashes with an empty cache |

## Critical path

| # | Step | State |
| --- | --- | --- |
| 1 | Sealed G01 on the pinned Ruby build proves the recompile, link and GBLOG gates end to end | Running |
| 2 | Validate incremental processing between the pinned and the newest Ruby build (manifests, diff, cache hits, equivalence) | Newest build downloaded; extraction under way |
| 3 | Adopt the newest Ruby build: derive its partition images, a new image-bundle lock, reseal the source lock, re-derive P04, run G01 incrementally | After 2 |
| 4 | Combined kernel rebuild (K1, K2, K5, K6), built twice (C binder, Rust binder) | Independent of 1-3; needs a free build slot |
| 5 | R03 and R04 on the assembled image; commit the recompile and link baselines | After 3 |
| 6 | Re-sign (R05): vbmeta digest, `bootargs.txt` with the netconsole argument; the final sealed G01 on the adopted Ruby build and the new kernel | After 4 and 5 |
| 7 | Flash the serial-verified SSD (read back, no backups), operator boots, read netconsole and GBLOG | Last |
| 8 | G03 passes on hardware; then G04 and G05 | After 7 |

## Open work (what is left to build)

| ID | Item | Gate |
| --- | --- | --- |
| K1, K2, K5, K6 | Kernel options and the two emulator patches in one rebuild | G02 |
| E1-E4, S1-S5 | EC service, `crossystem` stand-in, SELinux from AVC records, status light, service first-boot confirmations | R03, G03 |
| C1, C2 | Camera: vendor libraries into the artifact lists; ten plug/unplug cycles per USB controller with the generic UVC webcam | G03 |
| N9 | Rewrite what the emulator still serves, ordered by first-boot counters (SurfaceFlinger, cameraserver, audioserver first); extend the recompiler to product, system_ext and nested APEX/APK binaries | R04, G04 |
| N10 | ART, JIT and `libndk_translation` generated code contain no instruction outside the Jaguar set | G03 |
| P1, P2 | AVX-512 dispatch gating for APEX payload files; FMA edge cases and displacement-only gathers in the emulator harness | R04 |
| A2 | ARM64 test app built from source; abilist, install, run, no `jaguar_isa: unhandled`, no tombstone | G03 |
| R1-R3 | REA reconstruction of Ruby-owned closed libraries, starting with `libcros_ml_core_internal.so`, ordered by counters | none (parallel) |
| Docs | Update README and handoff with the measured boot result after the flash | publish |

Retired or folded: C3 (the generic UVC webcam is the camera device); K3 (netconsole decided, no kernel change);
N1-N4 (source coverage and Jaguar builds) are the *build for Jaguar* rule above, applied as files are found;
N7/A1 (translator readiness only, no app bundle).
