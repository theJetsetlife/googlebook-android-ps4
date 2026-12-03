# Jaguar `apexd` build and runtime ABI status

## Source providers restored

The target-specific `apexd` build exposed three missing Android 17 r1 source
projects. Their exact revisions now appear in
[`clean-android17-release.xml`](../aosp/manifests/clean-android17-release.xml):

- `system/tools/sysprop` at `deead2d06508faeca98c236feea7e59bb4c43c8c`, which
  provides the `sysprop_cpp` host tool.
- `frameworks/proto_logging` at `a07b791ea1e2a4dae1c535c8423235fdc22aaf02`,
  which provides `stats-log-api-gen`.
- `external/fsverity-utils` at `d229a02345e07b8105c805c7563b902a7d2f9206`,
  which provides `libfsverity` for `libsigningutils`.

All three commits equal their Android 17.0.0_r1 tag revisions. The NFC
provider `hardware/st/nfc` is already pinned there at the user-specified
`55055c3a3a9ba8d8664dbc3ff6eb49563d4875ca`.

## First Jaguar build

The Android 17 r1 Soong target compiled `apexd` for the Jaguar variant. The
instruction-aware audit found zero unsupported instructions, zero
unverified-feature instructions, and no decode errors. The audited unstripped
ELF SHA-256 is
`8bc444466957828316eea4060c78edbff0da78a400beab4374c4a5bf20e48bf0`.
Machine-readable output is in
[`apexd-jaguar-rebuild-001.json`](apexd-jaguar-rebuild-001.json).

That build is not staged. Its protobuf dependency name differs from candidate
010's Ruby library: the Jaguar binary requests
`libprotobuf-cpp-full-6.33.5.so`, and candidate 010 contains
`libprotobuf-cpp-full-6.33.5-absl20260526.so`. The candidate library has 4,929
defined dynamic symbols; the Jaguar library has 4,936. After normalizing only
the Abseil inline namespace, 58 old symbols and 65 new symbols still differ.
This is why the binary was not copied into the image.

## Compatibility correction in progress

Android 17 r2's official Abseil and protobuf source revisions use the
`lts_20260526` namespace and the matching protobuf SONAME. A full r2 protobuf
checkout cannot be consumed by the current r1 Soong source because it uses an
unrecognized `kotlin-lite` proto type. The working source tree therefore stays
on the pinned r1 project revisions and applies the narrow ABI identifier patch
[`0011-ruby-absl-protobuf-abi.patch`](../../../patches/aosp17/0011-ruby-absl-protobuf-abi.patch).

The rebuilt Jaguar `apexd` must still pass these gates before image staging:

1. Same `DT_NEEDED` SONAME set as candidate 010.
2. Every dynamic import resolves through candidate 010's libraries.
3. Full dependency-closure ISA scan reports no unsupported or uncertain sites.
4. SELinux labels, AVB verification, and QEMU boot to successful APEX
   activation.

Candidate 010 reached second-stage init with SELinux enforcing. Its preserved
serial log shows SIGILL in `desktop_init_dev_config` and `apexd-bootstrap`;
the first is mapped to AVX2 `vpermpd` in the proprietary Ruby binary. No
replacement image has yet been built with the ABI-aligned `apexd`.
