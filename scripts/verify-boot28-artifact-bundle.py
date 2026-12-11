#!/usr/bin/env python3
"""Verify strict PS4 ENG artifact bundles."""

import argparse
from pathlib import Path

from boot28_eng_bundle import verify_bundle
from boot28_eng_provenance import EvidenceError


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path)
    args = parser.parse_args()

    try:
        binaries, links = verify_bundle(
            args.bundle.expanduser()
        )

    except (EvidenceError, OSError, ValueError, KeyError, TypeError) as error:
        raise SystemExit(f"ENG verification rejected: {error}")

    print(f"PASS: Verified {binaries} ENG artifacts and {links} symlinks")


if __name__ == "__main__":
    main()
