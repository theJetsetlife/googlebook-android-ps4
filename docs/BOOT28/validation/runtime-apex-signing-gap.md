# Runtime APEX development signing gap

The runtime APEX staged in `system-runtime-candidate-003` has bundled
`apex_pubkey` SHA-256
`309b3887f718ec1696a679e5aa1cf6ca405e11432bc588ccef31dd601f04395e`.
Byte comparison confirmed that this is the pinned AOSP
`bionic/apex/com.android.runtime.avbpubkey`. Its source module selects
`com.android.runtime.key` and `com.android.runtime.certificate`.

The top-level image's project-controlled development AVB signature is a
separate signing layer. It does not change the APEX payload key or outer APK
certificate. Candidate 006 retains this runtime package and therefore does
not complete the requested project-controlled APEX signing configuration.

Before final platform acceptance, sign the runtime APEX payload and outer
container under project-controlled development keys kept outside Git, verify
both signature layers, and confirm activation and trust behavior on the
integrated system. Audit preinstalled and data-updated APEX selection rather
than assuming a missing `apexkeys.txt` is itself a runtime trust failure.
The new Gatekeeper vendor bootstrap APEX needs the same signing review.
This observation does not claim that APEX activation has failed: the current
boot-path work has not yet reached that runtime gate.

Project-controlled RSA-4096 payload keys have been generated separately for
runtime and Gatekeeper, with a development container certificate and PKCS8
key. OpenSSL key checks passed, the certificate matches the PKCS8 key, and
private files remain outside Git with mode 0600 in an owner-only directory.
Only public identity fingerprints are recorded in [the identity
record](apex-development-public-identities.json).

The upstream packaged `sign_apex` tool has now signed a runtime APEX candidate
to `/home/majorxghost/BOOT28-work/android17-generated/runtime-apex-development-signed-001/com.android.runtime.apex`
(SHA-256 `084aaf002c10e9a597d8b5209f12c0b3b73c2fdc96e812e429dd83272a12fccc`).
`apksigner` verified the container's v3 signature; its certificate SHA-256 is
`9948315b664468f95a00e40b691bfe8a1ce4abc7565a2cb2f71e15db2afbcf6c`. AVB
verified the payload footer with the project runtime key, and the embedded
`apex_pubkey` matches the project public-key file (SHA-256
`986c5613d5d04e316836824bf089240a899166bd0c05720bab0e9de74e59f430`). This
candidate has not yet been staged into a system image or activated at runtime.

Revalidation on 2026-12-03 confirmed the same container SHA-256 and v3
certificate fingerprint using the pinned SDK apksigner JAR. `avbtool
verify_image` validated the extracted payload's embedded RSA-4096 signature
and SHA-256 hashtree; this repeat check establishes self-consistency, while
the public identity comparison above establishes the intended key identity.
The extracted runtime `lib64/bionic/libc.so` has SHA-256
`e2fcbab5550b6edddd5a0dfc38596aca7efaaf57fbc26783d396a78fa27b0b24`,
identical to candidate 010 bootstrap libc. The selector machine-code findings
in [the dispatch review](apexd-dispatch-review.md) therefore apply to this
extracted runtime libc as well. Runtime activation and trust selection remain
unverified.
