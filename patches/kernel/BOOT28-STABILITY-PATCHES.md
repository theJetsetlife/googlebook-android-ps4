# BOOT28 ACK stability patches

These patches are preserved as local source inputs; firmware payloads are not included.

- K01: imported from the operator's `BOOT28-STABILITY-FIX2-batch01` download and already present in the selected ACK source snapshot before this G02 work. It delays Baikal secondary root-hub runtime-PM handling; it does not change overcurrent protection.
- K02: imported from the operator's `K02-ps4-desktop-power.patch` download and applied during G02 work. It adds an AC-online and 100% virtual battery representation for PS4 desktop use; no hardware writes.
- K03: imported from the operator's `K03-baikal-overcurrent-diagnostics.patch` download and applied during G02 work. It adds read-only xHCI/ICC diagnostic logging; it does not disable electrical safety protections or prove an overcurrent fault is resolved.
- K04: added during G02 after reviewing the physical 2026-12-08 dmesg. It filters only a stuck active `PORT_OC` on disconnected, unenabled port 1 of the Sony Baikal secondary xHCI controller (BAR4), and only when no reset or port-change bits are pending. `PORT_OCC` events, connected ports, other ports/controllers, and hardware current limiting remain unchanged. The changed xHCI object compiled successfully; physical acceptance remains a G03 check.

See `boot28-baikal-idle-port-oc-filter.patch` in this repository and `usb-overcurrent-false-positive.md` on the external build drive for the source patch and evidence.
See `G02-kernel-work-20261210/stability-patch-inputs.sha256` on the external build drive for the imported patch hashes and application evidence.
