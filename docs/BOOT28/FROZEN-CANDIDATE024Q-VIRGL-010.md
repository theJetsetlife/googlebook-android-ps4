# FROZEN QEMU REFERENCE — BOOT28 Candidate 024q-virgl-010

**State: frozen reference, QEMU-only.** This is the known-working Ruby desktop development baseline, not a PS4-native build or deployment image. Do not modify this archival branch, the locked input identities, or the private release assets in place. Continue native PS4 integration on `cleanroom` or a new development branch.

- Original source snapshot commit: `43575296c79ba4335903bd13ba065f57263b7083` (2026-12-07).
- Archival branch: `archive/candidate024q-virgl-010-2026-12-07`.
- Canonical recipe: [candidate024q-virgl-010.json](recipes/candidate024q-virgl-010.json) (`qemu_only: true`).
- Machine-checked artifact lock: [cleanroom-input-bundle-candidate024q-virgl-010-2026-12-07.json](cleanroom-input-bundle-candidate024q-virgl-010-2026-12-07.json).
- Ruby image lock: [ruby-image-bundle-candidate016-2026-12-05.json](ruby-image-bundle-candidate016-2026-12-05.json).
- Runtime evidence: [candidate024q-virgl-010-gates-2026-12-07.json](reports/candidate024q-virgl-010-gates-2026-12-07.json).
- Restoration evidence: [HDD-FORMAT-READINESS.md](HDD-FORMAT-READINESS.md).

## Archive location (no new binary uploads)

All corresponding binaries were already uploaded to these private GitHub prereleases:

- `boot28-ruby-base-candidate016-2026-12-05` — 12 source Ruby images.
- `boot28-cleanroom-inputs-candidate024q-virgl-010-2026-12-07` — 100 locked entries in 133 assets, including the **finished candidate 010 raw disk and partition images**, plus historical inputs and working-desktop evidence.
- `boot28-cleanroom-android-ps4-extras-2026-12-07` — additional PS4 Android source/configuration snapshots; separate from the QEMU disk.

A fresh GitHub-only restore previously verified all 12 Ruby images, 100 locked input-bundle entries and **31/31** recipe inputs by SHA-256. The candidate was **not** subsequently rebuilt from that restored root.

## Canonical finished artifact hashes

**Final preserved assembled QEMU disk** (`preserved/desktop-working-candidate024q-virgl-010-2026-12-07/candidate/assembled/BOOT28-development.raw`):

`1ad6bbe54c1645281f25328d18de5f007bc44bd81277b7ecb496962c4f1f1a2a` (SHA-256)

All partition paths below are relative to `preserved/desktop-working-candidate024q-virgl-010-2026-12-07/candidate/assembled/partitions/` in the restored build root.

| Archived partition artifact | SHA-256 |
|---|---|
| `boot.img` | `243468e178b650cab5c22de14e6ec0e0ff7e3f3dc8855d45fec63e19cdbe3a23` |
| `init_boot.img` | `c5ca940d7482b000cbb0788310cf6cc850eaf07af3460b51e5423c013af23793` |
| `product.img` | `5003b5b52d47b12016e8e1f78292e2fbb9a330ae1b2d705d98b8ccdedb8e8e4b` |
| `product_a.img` | `5003b5b52d47b12016e8e1f78292e2fbb9a330ae1b2d705d98b8ccdedb8e8e4b` |
| `pvmfw.img` | `9e557c168c4bbcc943de6f8ce1d3367cc49c47a23edf2b5bf8c96ed47707be8a` |
| `system.img` | `a6153d99a0eaf514220ea9236bed3cba2872f822c3d77f8cbbfc7ffbd923aab5` |
| `system_a.img` | `a6153d99a0eaf514220ea9236bed3cba2872f822c3d77f8cbbfc7ffbd923aab5` |
| `system_dlkm.img` | `942fbd4c6b9af84cf6971a21fb36e237b08eb227656650cdc0a552bc403f1f34` |
| `system_dlkm_a.img` | `942fbd4c6b9af84cf6971a21fb36e237b08eb227656650cdc0a552bc403f1f34` |
| `system_ext.img` | `da7fd503976de920eb556b56fcc05f6ff4a5af8a1ce8996f7c1591e0711fe0f1` |
| `system_ext_a.img` | `da7fd503976de920eb556b56fcc05f6ff4a5af8a1ce8996f7c1591e0711fe0f1` |
| `vbmeta_a.img` | `6ff036ddfe9496900abc3f7f57f2127632d80a795a94df11b86f6297dfcbf599` |
| `vendor.img` | `871114788bc3d49403c52a75b8268cffa87a925bea0b9cc4ff5cd46a6967beb2` |
| `vendor_a.img` | `871114788bc3d49403c52a75b8268cffa87a925bea0b9cc4ff5cd46a6967beb2` |
| `vendor_boot.img` | `eebfa7877732a53fb7b9e5a36311683bfe67c8753effe2e13790092b78494125` |
| `vendor_dlkm.img` | `6f4089f008aa33d407c2a36bb38c307e478b4fa494d9ff34bc9e4ff44cb6a1cf` |
| `vendor_dlkm_a.img` | `6f4089f008aa33d407c2a36bb38c307e478b4fa494d9ff34bc9e4ff44cb6a1cf` |

The recipe's completed `system` stage expects `a6153d99a0eaf514220ea9236bed3cba2872f822c3d77f8cbbfc7ffbd923aab5`; its `gbvendor` stage expects `8bed03f432806038b12cb2cc2df6b9cda3dacbf1019e18f8dc651149f47da46c`. These values are stage-specific and should not be confused with the archived `vbmeta_a.img` hash.

## Proven function, and explicit limits

- Interactive original Ruby desktop, launcher, taskbar, setup wizard, freeform Files window and graphics rendering observed in QEMU.
- Jaguar-compatible `libcrypto`, `libssl`, `libz` and Ruby-ABI `libhwui` integrated.
- VirGL/Mesa graphics via virtual `virtio_gpu`, **not** the physical Liverpool/Gladius AMDGPU driver.
- Tested with QEMU under a Jaguar-CPUID KVM configuration; host KVM does not enforce absence of unsupported Jaguar instructions. Separate strict Jaguar TCG evidence exists, but native PS4 ISA execution remains untested.
- The gate report has **27 PASS, 5 UNTESTED, 1 FAIL (QEMU hardware-dependent HAL registration), 1 BLOCKED (native PS4)** as of the source snapshot. This is not a completion percentage.
- User-reported Google sign-in, cross-device sign-in notification and Play Store access are runtime observations; no Play Protect certification or native PS4 results are claimed here.

## Policy for downstream PS4 work

1. Treat Candidate 010 as a **read-only software and hash baseline**. Never overwrite or re-sign these canonical QEMU outputs.
2. A PS4-native recipe should consume the **final archived working Ruby partitions directly**, as appropriate, rather than requiring historical Candidate 022/023 reconstruction. Those two candidates remain recorded as inputs to the legacy *reproduction* recipe, not runtime dependencies.
3. Strip or replace QEMU-only `virtio`, VirGL, init wake-lock, device and boot assumptions in PS4-targeted partitions.
4. Generate a **new** PS4-specific image set using the native ACK kernel, PS4 loader/handoff, real DRM/KMS, HAL, fstab and firmware configuration.
5. Do not write this QEMU image unchanged to the external PS4-target HDD. Do not infer native boot success from QEMU runs.
6. Refer to the **original source snapshot SHA** above for an unambiguous historical code reference; branch names are movable unless protected. No tag or branch-protection rule is implied by this record.

**Archival intent:** reproducible identification of the already-preserved known-working QEMU reference without duplicate binary uploads, and isolation from subsequent PS4-native development.
