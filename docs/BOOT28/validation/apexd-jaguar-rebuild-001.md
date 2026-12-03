# BOOT28 ISA audit: apexd-jaguar-rebuild-001

- ELF files analyzed: 1
- SHA-256 cache hits: 0
- Unsupported-ISA instructions: 0
- Product-specific/unverified feature instructions: 0
- ELF/image extraction or decode issues: 0

## Unsupported instructions by feature

- None found.

## Profile feature counts

- `AVX`: supported=11960
- `BMI1`: supported=94

## Finding categories

- No instruction findings.

## Boot-priority distribution

- No unsupported instructions classified.

## Highest-priority findings


Static decoding identifies feature use; absent runtime evidence, reachability remains uncertain.

## Scope and ABI finding

This report scans only the first Jaguar-built `apexd`, before staging. It does
not resolve that binary's complete runtime dependency closure. Its SHA-256 is
`8bc444466957828316eea4060c78edbff0da78a400beab4374c4a5bf20e48bf0`.

The first build linked against `libprotobuf-cpp-full-6.33.5.so`, while
candidate 010 contains
`libprotobuf-cpp-full-6.33.5-absl20260526.so`. This mismatch blocks staging.
The follow-up build now aligns the Abseil inline namespace and protobuf SONAME
with candidate 010; ELF closure and QEMU checks remain pending.

The candidate 010 full QEMU serial log is preserved at
[`logs/qemu-isa-candidate-010-serial.log`](logs/qemu-isa-candidate-010-serial.log).
