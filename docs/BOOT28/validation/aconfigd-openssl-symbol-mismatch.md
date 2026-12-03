# aconfigd OpenSSL runtime symbol mismatch

## Runtime evidence

The family22 QEMU candidate 010 probe starts the console diagnostics service
under enforcing SELinux and records two failed launches of
`/system/bin/aconfigd-system`:

```
CANNOT LINK EXECUTABLE "/system/bin/aconfigd-system": cannot locate symbol
"OPENSSL_sk_sort_and_dedup" referenced by "/system/lib64/libopenssl.dylib.so"
```

The complete serial log is `logs/qemu-candidate010-console-diagnostics.log`.
This is an ELF dynamic-link failure, independent of the initial SIGILL
investigation. The same probe has no `/dev/dri`; its graphics allocator failure
therefore does not establish a Minigbm implementation failure.

## Source and graph evidence

The regenerated Jaguar graph maps
`libopenssl-android_x86_64_jaguar_dylib-install` to
`out/target/product/vsoc_x86_64_only/system/lib64/libopenssl.dylib.so`. The
provider is the pinned `external/rust/crates/openssl` Rust `libopenssl` module;
its Android build enables the BoringSSL backend. Pinned BoringSSL provides
`OPENSSL_sk_sort` in `src/crypto/stack/stack.cc` and its public stack header,
but neither that source tree nor the pinned Rust crate defines
`OPENSSL_sk_sort_and_dedup`.

The candidate system wrapper SHA-256 is
`ad50e419070256195b33672cda60af680de09904313637b4873b55fe39c0450f`. The
graph's Jaguar dylib target has no completed output in its intermediate path.
A dry-run of that exact install target schedules 1,991 actions because its
required target outputs are absent. No broad product build was started.

## Resolution status

Unresolved. Do not add a guessed BoringSSL alias or replace the missing symbol
with `OPENSSL_sk_sort`: their semantics have not been proven equivalent. The
next resolution step is to identify the source or release revision that
produced the candidate wrapper, compare its complete imports and BoringSSL
dependency against the pinned AOSP Rust/BoringSSL pair, then rebuild the
matched pair or correct the project-controlled integration. Preserve symbol
versions, ABI, and Jaguar compiler flags. Re-run the closure audit and QEMU
probe after a verified fix.

The generated Ninja graph is under
`/home/majorxghost/BOOT28-work/aosp-graph-isolated/source/out/soong`; the
current build output set is too incomplete for an economical isolated rebuild
of the Rust wrapper, so this finding is recorded without substituting a
prebuilt or weakening runtime validation.
