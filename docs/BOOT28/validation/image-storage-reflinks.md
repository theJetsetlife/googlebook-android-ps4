# Image storage preservation

The healthy NVMe reached approximately 6 GiB free during the static first-stage
init build. Existing offline candidates remain preserved. Byte-identical
extracted partition images are being replaced atomically with independent
Btrfs reflink copies after SHA-256 comparison. Duplicate super images undergo
byte comparison and comparison with their recorded SHA-256 before replacement.
These operations change extent sharing, not image contents. The failing and
erased source disks are not involved.

The assembler now first tries Linux FICLONERANGE when extracting the super
partition into a standalone image. Unsupported-filesystem, cross-filesystem
and alignment errors fall back to the existing sparse copy. Other errors,
including ENOSPC, propagate.

Validation covered an offset range clone, the unsupported-operation fallback,
and propagation of ENOSPC. Extraction from candidate 005's full raw image
matched its recorded super SHA-256:
`c1f5a3b156e1deb2fcde89461585ac9e9302464f704c8e42e3152ab99ec7a11c`.
Btrfs reported 7.60 GiB shared and zero exclusive data bytes for that extracted
test image. The storage pass increased observed free space to approximately
12 GiB while the init build continued. This is storage validation only; it
does not change candidate 005's documented init-stage limitation.
