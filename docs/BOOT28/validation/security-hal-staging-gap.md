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

The first isolated Gatekeeper APEX build stopped because the graph could not
resolve `libscrypt_static`. The provider is `external/scrypt`, pinned at
Android 17 revision `958140511cebc42a79e9eec852a4f7dfa2bd2755` in the partial
manifest and copied into the isolated source tree. The Gatekeeper target has
not yet been rebuilt against the regenerated graph, so this source correction
is not yet a verified binary build.

Candidate 006 currently queues the same vendor image while correcting the
init boot path. It remains an intermediate candidate. After boot-path
validation, integrate the intended software HALs with their matching runtime
dependencies, init services, VINTF declarations and SELinux labels, and verify
actual service registration and operations. Do not infer that step from the
earlier successful isolated KeyMint compilation or offline VINTF check.

## Matching upstream packaging

The pinned Gatekeeper `aidl/software/Android.bp` marks its service binary
`installable: false` and installs it through
`com.android.hardware.gatekeeper.nonsecure`. Its APEX manifest name is
`com.android.hardware.gatekeeper` with `vendorBootstrap: true`; its init service
uses the corresponding `/apex/.../bin/hw/` path as user/group system. Neither
the staged vendor tree nor the isolated installed vendor APEX directory has
a Gatekeeper APEX. Integrating this implementation therefore includes vendor
bootstrap APEX activation, signing/trust and its SharedSecret/gatekeeper
declaration; copying only the service executable is insufficient.

The newly built nonsecure KeyMint is Rust and uses the upstream vendor init
path ending in `.nonsecure`. Its matching fragment declares KeyMint V5 and
remotely provisioned component V3, with separate SharedSecret/default and
SecureClock/default fragments. The current vendor `gb01-sharedsecret.xml`
already declares both default and gatekeeper instances. Reconcile those
declarations during staging so each intended instance is declared once,
and rerun offline VINTF before runtime registration tests.
