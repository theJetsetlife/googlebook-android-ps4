# BOOT28 — Full Context Map for a New Engineer

**Prepared:** 2026-12-05  
**Companion narrative:** [Project snapshot](CLAUDE-PROJECT-SNAPSHOT-2026-12-05.md)  
**Authority:** This map explains where evidence and inputs live. The user's stop/pause instructions in the companion snapshot take precedence over any “next step” written in older project notes.

## 1. One-screen dependency/context graph

```mermaid
flowchart TD
  GOAL[Master BOOT28 objective<br/>Android 17 + original Ruby desktop on PS4]
  REPO[cleanroom Git repo<br/>product, patches, tools, evidence]
  MANIFEST[Android 17 manifest<br/>1,087 exact AOSP project revisions]
  SRC[full AOSP source tree<br/>healthy BOOT28_BUILD volume]
  OUT[Android Soong/Ninja outputs<br/>NVMe aosp-out]
  KERNEL[PS4 ACK kernel + Jaguar ISA emulator<br/>pinned source/config/build]
  MESA[Mesa API 37 + RadeonSI/RADV/GBM]
  MINIGBM[Minigbm linear + experimental Mesa GBM<br/>Stable-C mapper + AIDL allocator]
  RUBY[original Ruby base disk + GBVENDOR<br/>private image bundle, immutable inputs]
  BUILD[staging/build candidate partitions]
  SIGN[development AVB + APEX trust<br/>private local identities]
  IMAGE[assembled candidate<br/>preserve original raw ranges/LP metadata]
  QEMU[strict Jaguar-shaped QEMU<br/>read-only backing + disposable overlay]
  HW[physical PS4 validation<br/>not yet demonstrated]
  DESKTOP[Ruby desktop acceptance<br/>not yet demonstrated]
  GOAL --> REPO
  REPO --> MANIFEST --> SRC
  REPO --> KERNEL
  SRC --> OUT
  SRC --> MESA --> MINIGBM
  REPO --> MINIGBM
  RUBY --> BUILD
  OUT --> BUILD
  KERNEL --> IMAGE
  MINIGBM --> BUILD
  BUILD --> SIGN --> IMAGE
  IMAGE --> QEMU --> DESKTOP
  QEMU --> HW
  HW --> DESKTOP
```

## 2. Repo directory map

| Path | Role | How to use it / caveats |
|---|---|---|
| `README.md` | Project overview and top-level workflow | Helpful first read; dated evidence may be newer. |
| `docs/BOOT28/HANDOFF.md` | Main engineering handoff | Current broad runtime history and open gates; compare report timestamps. |
| `docs/BOOT28/SESSION-CONTEXT-2026-12-05.md` | Captured session interruption and measured ABI lead | Useful, but contains older checkpoint paths/HEAD and a paused-job description from an earlier session. Do not assume every item is still live. |
| `docs/BOOT28/BUSINESS-ACCOUNT-HANDOFF-2026-12-05.md` | Prior new-account onboarding record | A useful transition artifact; superseded by later Candidate 020 state and user's key-stop instruction where conflicting. |
| `docs/BOOT28/CLAUDE-PROJECT-SNAPSHOT-2026-12-05.md` | Narrative onboarding document | Companion to this map. Includes operationally sensitive local signing path; keep local/private. |
| `docs/BOOT28/CLAUDE-CONTEXT-MAP-2026-12-05.md` | This file | Component, artifact, storage and evidence relationships. |
| `docs/BOOT28/SOURCE-LOCK.md` | Kernel/AOSP source pin and provenance record | Authoritative source-lock details at its timestamp. |
| `docs/BOOT28/CLEANROOM-BUILD.md` | Clean-room Android source/product build instructions | Read before any new checkout or graph/build action. It includes Fish/Bash variants and local Ruby image acquisition. |
| `docs/BOOT28/ISA-COMPATIBILITY-AUDIT.md` | ISA scanning/classification strategy and remaining scan scope | Static audit is incomplete; do not claim whole-image compatibility. |
| `docs/BOOT28/MESA-PROVENANCE.md` | Mesa 26.3.1 provenance and API 37 build evidence | Compilation evidence; not runtime or physical PS4 acceptance. |
| `docs/BOOT28/DEPENDENCY-INVENTORY.md` | Targeted Soong/Ninja graph/missing-provider history | Dated inventory; do not revive old global retrieval loops without exact target relevance. |
| `docs/BOOT28/reports/` | Candidate runtime/build/source reports (JSON) | Highest-value candidate-specific machine-readable evidence. Hashes and scope are recorded per report. |
| `docs/BOOT28/validation/` | Focused prose/JSON audit records | ISA, image, APEX, Minigbm, linker and source-recovery evidence. Many reports are candidate-specific. |
| `docs/BOOT28/build-reports/` | Targeted component/product build summaries | Compile-level evidence only unless report explicitly says more. |
| `docs/BOOT28/aosp/manifests/` | Full and partial pinned AOSP manifests | Full lock has 1,087 projects; use exact pins. |
| `patches/aosp17/` | Ordered Android 17 source patch series | See `README.md`; profiles: core, mesa-gbm, all. Do not edit source without understanding stack order. |
| `device/sony/ps4/` | Product makefiles, BoardConfig, init/VINTF/SELinux integration | `local-imports.json` and ADB key are machine-local and sensitive. |
| `scripts/` | Bootstrap, source parity, artifact builders, QEMU/ISA/ELF audits | Read script help and matching report before using. Some create/modify large candidates. |
| `tests/` | Script/product/parser regression checks | Existing results predate later changes; running tests is not authorized while goal remains paused. |
| `kernel/` / `googlebook/` | PS4 kernel and Googlebook port foundation | Contains inherited BOOT24–27 material; many recipes address old boot attempts. |
| `mesa/` | Mesa patch inputs/build recipes | Distinguish experimental snapshots from exact patch bytes and from staged artifacts. |
| `artifacts/` | Small tracked evidence bundles | Large images are kept outside ordinary Git. |
| `.git` history | Preserved earlier project/branch ancestry | Active branch at last inspection is `cleanroom`; do not force-push or rewrite history. |

## 3. External workspaces and storage map

Paths are as last documented/observed; mount points can change. Check safely before reuse, and do not perform writes while the project goal is paused.

| Location | Contents | Trust/handling |
|---|---|---|
| `/home/majorxghost/BOOT28-work/boot28-publish-current` | Active Git worktree, branch `cleanroom` | Local uncommitted changes exist. Preserve them. |
| `/run/media/majorxghost/BOOT28_BUILD` | Healthy 1 TB ext4 build volume (historically `/dev/sdc1`) with AOSP checkout, build evidence, QEMU, candidates, logs, caches | Main large project store. Confirm mount/health/free space before use; do not clean automatically. |
| `/run/media/majorxghost/BOOT28_BUILD/aosp-source/android17-full` | Full AOSP Android 17 source, 1,087 pinned projects | Use only with the checked-in manifest and patch profile. Earlier docs report exact parity at a checkpoint. |
| `/home/majorxghost/GB01/aosp-out` | Android Soong/Ninja output/cache; linked as source `out` | Expensive, valuable, and intentionally separate. Preserve. |
| `/run/media/majorxghost/BOOT28_BUILD/kernel/` | Kernel builds including VAES-capable Jaguar validation kernel | Match exact kernel hash/config with candidate/runtime report. |
| `/run/media/majorxghost/BOOT28_BUILD/candidates/` | Candidate inputs/output trees | Preserve immutable bases; use overlays for QEMU. Check `candidate.json`/hashes. |
| `/run/media/majorxghost/BOOT28_BUILD/reports/` | QEMU serials, result JSON, ISA scans, build logs, detailed closures | Often more complete than checked-in summaries; some may be sensitive. Never paste secrets. |
| `/home/majorxghost/GB01/` | Some output/candidate artifacts | Preserve. Do not assume all content is expendable. |
| `/run/media/majorxghost/276eaec5-e001-40ca-a909-7eab06b48e7b1` | Historical 640 GB Toshiba/archive volume noted in older handoff | Historically read-only/failed checkout. User instructed stop searching for the key. Do not search, repair, or depend on this volume. |
| `/run/media/majorxghost/781E-BE0E/BOOT28-complete-signing-backup-2026-12-05` | Known USB backup location for the development AVB key | Key copy is reported unencrypted. Never publish or upload it. User has prohibited further release-key search. |

## 4. Source and build pipeline map

```text
Git product + patch series
       │
       ├── pinned full Android 17 manifest (1,087 revisions)
       │         │
       │         └── Soong/Kati/Ninja graph for gb01_ps4-cp2a-userdebug
       │                          │
       │                          └── targeted Jaguar Android components
       │
       ├── PS4 kernel patches/config/emulator ────────────────┐
       ├── Mesa API 37 source + PS4 patches ──┐                │
       └── Minigbm integration patches ───────┼────────────────┤
                                              ▼                ▼
 Ruby original partitions ──> stage Android product/vendor/system modifications
                                              │
                                              ├── rebuild mapper and AIDL allocator together
                                              ├── retain linear allocation fallback
                                              ├── preserve ownership/modes/SELinux labels
                                              ├── regenerate filesystem/AVB metadata
                                              ▼
                                candidate raw image + candidate manifest
                                              │
                                AVB/APEX trust + offline integrity verification
                                              │
                                read-only raw backing + disposable qcow2 overlay
                                              ▼
                                strict Jaguar-shaped QEMU probe + full logs
```

Do not skip provenance: every run needs candidate image SHA-256, kernel SHA-256/config, initramfs hash, QEMU binary/profile, bootargs, overlay and complete serial output recorded together. A result without exact inputs is not a reliable comparison.

## 5. Component map and their interfaces

| Component | Main sources/artifacts | Contract into next layer | Current status boundary |
|---|---|---|---|
| PS4 ACK kernel | `kernel/`, `googlebook/kernel-boot24/`, source lock | PS4 storage/GPU/input/network drivers; module ABI; Jaguar emulator | Source and builds exist. Kernel/module mismatch has appeared; physical hardware validation incomplete. |
| Jaguar ISA emulator | Kernel patch/source; ISA reports/tests | Decode/execute eligible unsupported-user instructions with Linux exception semantics | Some VAES support corrected and compiled. Whole audited image/runtime path is not proven. |
| Android Bionic/bootstrap linker | AOSP `bionic`, patches 0014+ and candidate binaries | ELF load/relocation, CPU dispatch, namespaces, APEX/runtime loading | Jaguar-aware rebuild evidence exists. Whole system namespace/dispatch validation incomplete. |
| AVB/vbmeta | Candidate partition assembler and project development key | Authenticate raw and logical partition content | Candidate-specific verification passed. Does not validate original release key or bootloader behavior. |
| APEX activation | `/system/apex`, runtime/APEX public identity fingerprints | Package verification, mount, native runtime services | Candidate 018/020 activated 46 packages; later user services still fail. |
| Rust runtime closure | Rust executables and `.dylib.so` libraries | ABI/symbol compatibility, consistent toolchain/provider revisions | Candidate 016→020 fixes moved the missing symbol; Candidate 020 `casefolding_remover` still exits 1. |
| SELinux/`secilc` | policy source/staging, `secilc` closure reports | Compile/load enforcing policy while allowing only intended services | Policy and binary audit evidence exists; full runtime service authorization not proven. |
| KeyMint/Gatekeeper/etc. | `docs/BOOT28-SECURITY-HALS.md`, VINTF/sepolicy | HAL interface availability, identity/security service contracts | Software candidate and targeted FCM checks exist; full device service validation missing. |
| Mesa | `mesa/`, `scripts/build-boot28-mesa-api37.sh`, provenance | RadeonSI/RADV/EGL/GLES/GBM runtime on AMDGPU | API 37 compile/stage completed; Android runtime registration and Liverpool GPU use unverified. |
| Minigbm | AOSP patch 0005/0006, `validation/minigbm-*` | Buffers, modifier/plane metadata, PRIME fd export/import/map | Linear path retained; Mesa backend compiled with `dri_gbm.c`/`DRV_AMDGPU` per report. PS4 compatibility/runtime unverified. |
| Stable-C mapper + AIDL allocator | AOSP modules `mapper.minigbm`, allocator, gralloc | Android HAL binder/API contracts for buffer allocation/import | Targeted builds completed. Must rebuild together after backend changes. Runtime service start unknown. |
| HWC3 Composer3 V5 | `device/sony/ps4`, HWC3 sources/patches | Composer/display API to SurfaceFlinger through legacy KMS | Compile + host tests exist; no physical KMS/display acceptance. |
| Ruby desktop | Original private image and proprietary services/apps | Real user session and app compatibility | Preserved as goal/input. No current candidate has reached Ruby desktop startup. |

## 6. Candidate lineage (read before comparing images)

Candidate numbers are not monotonically better and a candidate may diagnose only one layer. Preserve original backing images.

| Candidate / checkpoint | Established evidence | Important limitation / later status |
|---|---|---|
| Candidate 011 (Dec 4 baseline) | Existing Ruby image; source/boot baseline; historical QEMU evidence; on Toshiba archive | User build, SELinux enforcing, no product ADB key. Archive volume is not a valid active workspace. Historical result only. |
| Candidate 012–014 | Partition mapping and BoringSSL work; Candidate 014 uses actual `GBVENDOR` path and passed offline AVB/readback | KVM boot still hit other ISA failures; KVM host CPU is not Jaguar. Candidate-specific. |
| Candidate 015 | Jaguar Rust `libstd`/related rebuild and replacement set; image integrity gates reported | Not all later runtime dependencies were matched. Superseded for progression. |
| Candidate 016 | Under corrected strict profile, APEX bootstrap and 46 APEX activations were observed | `prng_seeder` missing Rust `clap_builder` symbol; boot completion/desktop not reached. |
| Candidate 017 | Three runs reached first-stage/mount/APEX scan; repeated `apexd-bootstrap` SIGSEGV | Later investigation shows null-pointer/ABI lead, not established CPU fault. Not the latest bootstrap state. |
| Candidate 018 | `apexd-bootstrap` exit 0, 46 APEXes activated under strict Jaguar TCG | `prng_seeder` still has Rust symbol mismatch; module ABI mismatch; no boot completion. |
| Candidate 019 | Rebuilt `prng_seeder` plus clap_builder removed the prior symbol error; trial Rust closure/ISA static checks pass | New Tokio symbol failure appeared. |
| Candidate 020 | Broader Rust closure staged; APEX bootstrap succeeds; casefold failure and RNG behavior recorded | Two runs: `casefolding_remover` exits 1. 83 unresolved strong Rust imports in static closure model; guest diagnostic missing. Virtio RNG did not prove conditioner completion. |
| Candidate 021 diagnostic attempt | Intended to add service logging for casefold linker diagnostics; EROFS/AVB image pieces prepared | Assembly was interrupted after user said “give up.” Do not claim assembled, signed, booted, or validated. Partial artifacts should be preserved. |

For exact run IDs, hashes and logs, consult `docs/BOOT28/reports/candidateNNN-*.json`, then the external `BOOT28_BUILD/reports/` path in the report. Do not use KVM results as proof of Jaguar behavior, and do not compare runs that also changed kernel/initramfs/CPU profile without acknowledging confounds.

## 7. Latest confirmed failure chain

The latest checked-in Candidate 020 JSON evidence establishes the following partial order:

```text
Linux/QEMU kernel starts
  → Android first-stage init
  → system/vendor/product mounted
  → 46 APEX packages scanned and activated
  → apexd-bootstrap exits 0
  → prng_seeder starts; no HWRNG in baseline kernel gives ENODEV
  → BoringSSL vendor self-test exits 0
  → casefolding_remover exits 1 (two runs)
  → boot_completed not observed
```

The virtio RNG diagnostic changed the RNG observation (no ENODEV before the probe timeout), not the casefold outcome. It did not log conditioner success. The first known service failure after APEX/bootstrap is the casefold utility. Because it is oneshot and init may continue, “first service failure” is not identical to “the specific gate preventing all later boot.” Continue to separate observations from causal claims.

### Rust symbol closure interpretation

- A static closure model traversed 33 objects for `casefolding_remover` and had no unresolved `DT_NEEDED` names.
- It counted 83 unresolved **strong imports** across four objects (`casefolding_remover`, `librustix.dylib.so`, `libandroid_os_casefoldingremover.dylib.so`, `libbinder_rs.dylib.so`).
- That strongly suggests a Rust standard-library/provider version or namespace mismatch. It does **not** prove which exact relocation the Android linker rejected at runtime.
- The planned logging diagnostic was not completed into a validated runtime candidate. The next useful evidence is the actual guest linker message plus exact loader namespace/provider set; only then make a coherent Rust ABI/toolchain correction.

## 8. Configuration and source-lock map

| Item | Expected value/evidence |
|---|---|
| Android release | Android 17, API 37 (`cp2a` release configuration) |
| Product | `gb01_ps4-cp2a-userdebug` |
| Full AOSP pins | `docs/BOOT28/aosp/manifests/android17-full-pinned.xml`; 1,087 exact commits at recorded parity audit |
| Target CPU | x86_64, Jaguar / `btver2`; generic runtime dispatch where appropriate |
| Kernel | PS4 ACK 6.18.21 lineage and local patches/config; exact source lock in `SOURCE-LOCK.md` |
| Cuttlefish | Separate compile and virtualization reference; never label it PS4 validation |
| Source patches | `patches/aosp17/README.md`; profiles core/mesa-gbm/all; core patch stack includes Jaguar-safe crypto and external output changes |
| Mesa | 26.3.1; official source archive and patch provenance in `MESA-PROVENANCE.md`; API 37 build via NDK r30 |
| Minigbm | AOSP source patch 0005 linear backend and patch 0006 Mesa GBM allocator; current candidate should remain linear-only by default |
| Image base | Private, checksum-locked Ruby base bundle referenced by `ruby-image-bundle-candidate016-2026-12-05.json`; not ordinary Git content |
| ADB | Stage public key only through product tooling; private ADB key stays local |

## 9. Security/integrity context map

```text
Ruby source/input image identity (private asset hashes)
  ├── partition bytes and logical-partition metadata
  ├── system/vendor/product/system_ext/odm + boot/init_boot/recovery
  ├── SELinux labels, file ownership/mode, VINTF and init contracts
  ├── APEX package signatures/trust identities
  └── AVB vbmeta descriptors/signatures over relevant partitions
         └── bootloader policy decides acceptance (not validated on PS4)
```

- `vbmeta` development AVB signatures are distinct from APEX container/package identities.
- `docs/BOOT28/validation/apex-development-public-identities.json` contains public hashes/fingerprints, not private key availability.
- A public key hash or locally signed candidate does not mean the user's release key is present.
- The user asks the new engineer to know the known development key location; exact file and USB directory are in the companion snapshot. There is no key material in either document.
- User-directed stop condition: **no further release-key search**. Do not inspect archives/drives for it, and do not attempt recovery unless user explicitly changes this instruction.
- Do not stage key files in Git, Git LFS, GitHub Releases, a chat attachment, or the Ruby image bundle.

## 10. Artifact and report index by question

| If you need to answer… | Start here | Then check |
|---|---|---|
| What is current runtime status? | `docs/BOOT28/HANDOFF.md` | `reports/candidate020-casefolding-2026-12-05.json`, `candidate020-prng-conditioner-2026-12-05.json` |
| What did Candidate 017 SIGSEGV mean? | `docs/BOOT28/SESSION-CONTEXT-2026-12-05.md` | Candidate 017 report, tombstone/backtrace files under external report root; do not treat measured ABI sizes as proof of the fault without object-level confirmation |
| What failed in Candidate 019 Rust closure? | `reports/candidate019-rust-linker-2026-12-05.json` | External serial and closure reports in that JSON |
| Which Jaguar features were validated? | `docs/BOOT28/ISA-COMPATIBILITY-AUDIT.md` | `validation/` source classification JSON and exact kernel/QEMU reports; ensure CPU profile matches |
| What is built for Minigbm? | `validation/minigbm-stablec-target-build.md`, `validation/minigbm-amdgpu-linear.md` | `validation/minigbm-gfx7-static-audit.md`, `validation/soong-aconfig-and-minigbm-graph.md` |
| Is Mesa a known upstream artifact? | `docs/BOOT28/MESA-PROVENANCE.md` | API 37 manifest/build log path/hashes; distinguishes API 35 and API 37 |
| What product graph/build succeeded? | `docs/BOOT28/reports/product-graph-2026-12-04.json` | `docs/BOOT28/build-reports/ps4-targeted-components-2026-12-04.json` |
| What was built in Cuttlefish reference? | `docs/BOOT28/build-reports/targeted-components-2026-12-04.json` | Module inventory; note FAKE/host targets |
| What happened with Soong source inconsistency? | `docs/BOOT28-SOONG-BUILD-BLOCKER.md` | `docs/BOOT28/DEPENDENCY-INVENTORY.md`, source parity report and exact current graph |
| What is the expected image verification path? | `docs/BOOT28/validation/partition-candidate-pipeline.md` | `scripts/assemble-boot28-development-image.py`, AVB/image reports |
| What security HALs exist? | `docs/BOOT28-SECURITY-HALS.md` | targeted VINTF/FCM report and candidate product VINTF/sepolicy |
| What local signing-key location is known? | Companion snapshot §7 | Do not read/print key material; do not search for release key |

## 11. Tool map

| Tool | Purpose | Caution |
|---|---|---|
| `scripts/bootstrap-boot28-cleanroom.py` | Pinned Repo checkout and patch bootstrap | Refuses non-empty dirs; use only after explicit resume and storage check. |
| `scripts/report-boot28-source-parity.py` | Compare pinned manifest/patches with source tree | Run only when authorized; record output and exact workspace. |
| `scripts/build-boot28-ps4-isa-consumers.sh` | Coordinated Jaguar rebuild of known ISA-sensitive consumers | Uses large Android build output; avoid duplicate invocation; exact target/OUT_DIR matters. |
| `scripts/boot28-isa-audit.py` or `scripts/boot28-isa-system-delta.py` | ISA inventory/classification and incremental report | Cache/report schema and decoder dependencies matter; report is not hardware proof. |
| `scripts/boot28-elf-closure-audit.py` | ELF DT_NEEDED/symbol closure | Static search paths do not equal runtime linker namespaces or actual relocation resolution. |
| `scripts/boot28-target-graph-inventory.py` | Target-scoped Soong/Ninja provider graph | Build graph is not compilation; old missing modules can be unrelated to current component target. |
| `scripts/build-boot28-mesa-api37.sh` | Reproducible API 37 Mesa build | Compilation/staging only; never claim PS4 runtime rendering. |
| `scripts/build-minigbm-vendor-image-candidate.py` | Build/stage Minigbm vendor candidate | Keep linear fallback, validate candidate metadata and coherent mapper/allocator. |
| `scripts/assemble-boot28-development-image.py` | Integrate candidate partitions while preserving disk layout | Writes large candidate data; must use healthy storage and immutable base; verify all raw-range/LP/EROFS/AVB invariants. |
| `scripts/build-boot28-dev-vbmeta.py` | Development vbmeta generation/signing | Uses local signing private key; never log its bytes. Do not use release key unless authorized and available. |
| `scripts/run-boot28-qemu-probe.py` | Bounded runtime QEMU probe with recorded input profile | Use disposable QCOW2 overlay; preserve complete serial; strict Jaguar profile for Jaguar conclusions. |
| `scripts/prepare-boot28-qemu-bundle.py` / `verify-boot28-artifact-bundle.py` | Bundle/checksum run inputs | Do not include private keys or publish proprietary images outside approved private release process. |

## 12. Evidence quality rules

Use this ladder and state the level explicitly:

1. **Source intent:** patch or source suggests behavior.
2. **Build graph:** target exists and dependencies resolve.
3. **Compilation/link:** exact object was rebuilt with exact flags; output hash/build ID recorded.
4. **Static artifact:** ABI, ELF closure, ISA scan, labels and partition metadata are checked.
5. **QEMU runtime:** exact image/kernel/initramfs/QEMU/CPU profile ran; complete logs show behavior.
6. **PS4 hardware:** real device boot, PS4 kernel/drivers/GPU/display/input exercised.
7. **Acceptance:** full Android boot, authenticated access, security, desktop and intended apps verified; Recovery/Fastboot gates also pass.

Avoid these invalid leaps:

- “Patch applied” → “backend compiled.”
- “Backend compiled” → “Android loaded it.”
- “Ninja graph exists” → “target compiled.”
- “ELF DT_NEEDED closes” → “Android namespace resolves runtime symbols.”
- “No ISA scanner finding” → “binary is Jaguar-safe” if decoder coverage/issues are unresolved.
- “TCG boot” → “physical Jaguar behaves identically.”
- “Host KVM boot” → “Jaguar compatibility.”
- “AVB verification passes” → “PS4 bootloader trusts it.”
- “APEXes activated” → “Android boot completed.”
- “SurfaceFlinger starts on Virtio” → “Liverpool accelerated display works.”
- “Public identity exists” → “private signing key available.”

## 13. Next-step decision tree (only after user resumes)

```text
User resumes platform work?
  ├─ no → preserve files; do not build/test/search keys
  └─ yes
       ├─ verify git/process/storage state read-only
       ├─ identify whether Candidate 021 assembly is complete or partial
       │    ├─ partial → preserve; validate exact manifests and decide a new candidate id
       │    └─ complete → verify bytes/AVB/partition metadata before any boot
       ├─ capture casefolding_remover guest linker diagnostic with exact image
       ├─ reconcile the complete Rust provider/source/SONAME/namespace ABI as a group
       ├─ keep RNG/conditioner and module ABI issues as separate workstreams
       ├─ rebuild only exact affected targets and their consumers/mapper stack as needed
       ├─ run static ELF/ISA/label/VINTF/AVB/EROFS checks
       ├─ run strict Jaguar QEMU on read-only backing + disposable overlay
       └─ advance one boot milestone at a time, retaining full serial/tombstone logs
```

No branch of this tree authorizes searching for the release key, touching physical PS4 storage, or discarding previous candidates.
