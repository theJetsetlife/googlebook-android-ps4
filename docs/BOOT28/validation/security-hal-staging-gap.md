# Security HAL staging gap

Inspection of `android17-generated/vendor-minigbm-candidate-001/tree` found
the retained API 35 / NDK r28c binaries:

- `bin/hw/android.hardware.gatekeeper-service`, ELF build ID
  `baa9c659b560f3c8554a76c0cd2fc899406697a6`.
- `bin/hw/android.hardware.security.keymint-service`, ELF build ID
  `68ce8e0bf0ce8a6c7e98ffcc185c782ef169c98e`.

The vendor manifest declares Gatekeeper V1, KeyMint V4 and remotely provisioned
component V3. The existing KeyMint init service starts the retained binary as
`nobody` in `early_hal`.

The isolated product output contains the newly built
`vendor/bin/hw/android.hardware.security.keymint-service.nonsecure` (3,213,384
bytes). It is not the binary currently staged in this vendor candidate.
No Gatekeeper binary was found in that product output's `vendor/bin/hw`.
These observations do not establish that the retained services malfunction;
they establish that the complete new native security HAL integration remains
unfinished.

Candidate 006 currently queues the same vendor image while correcting the
init boot path. It remains an intermediate candidate. After boot-path
validation, integrate the intended software HALs with their matching runtime
dependencies, init services, VINTF declarations and SELinux labels, and verify
actual service registration and operations. Do not infer that step from the
earlier successful isolated KeyMint compilation or offline VINTF check.
