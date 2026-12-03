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

Project-controlled RSA-4096 payload keys have now been generated separately
for runtime and Gatekeeper, together with a development container certificate
and PKCS8 key. OpenSSL key checks passed, the container certificate's public
identity matches the PKCS8 key, and all private files are outside Git with
mode 0600 in an owner-only directory. Only public identity fingerprints are
recorded in [the identity record](apex-development-public-identities.json).
The upstream packaged `sign_apex` tool build is queued; no re-signed APEX or
successful activation is claimed yet.
