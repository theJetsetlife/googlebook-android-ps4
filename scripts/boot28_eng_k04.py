"""Require K04 binaries in the primary native ENG build inventory."""

NAMES = ("vold", "fsck.exfat", "mkfs.exfat")
PATHS = frozenset(
    "target/product/ps4/system/bin/" + name
    for name in NAMES
)


def validate_native_artifacts(evidence):
    """Verify K04 outputs came from this record's primary artifact inventory."""
    missing = PATHS - set(evidence.artifacts)

    if missing:
        raise ValueError(
            "K04 outputs must be included in the native ENG build inventory: "
            + ", ".join(sorted(missing))
        )

    for relative in sorted(PATHS):
        evidence.require_artifact(relative)
