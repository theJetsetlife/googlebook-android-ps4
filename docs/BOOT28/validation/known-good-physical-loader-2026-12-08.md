# Known-good physical PS4 loader — 2026-12-08

The operator supplied the current payload used to boot from OrbisOS into Android on physical PS4. The uploaded artifact was inspected locally without executing it.

- Filename: `googlebook-loader.bin`
- Size: 329152 bytes
- SHA-256: `6e6a84e5adc966c55c74cfa5fde3451d3c1cd5177b2f63f06675cb221744edfe`

The size and digest match the loader recorded in [the native candidate report](../reports/boot28-ps4-native-candidate.json). The digest also matches the check in [the loader launcher](../../../scripts/launch-boot28-loader.py). Preserve this exact payload for the stability rebuild and rollback baseline; no payload modification is proposed by this PR.

Verify an operator-local copy with `sha256sum googlebook-loader.bin`. The binary itself is not included in this commit. No loader execution or additional hardware validation was performed by the assistant.
