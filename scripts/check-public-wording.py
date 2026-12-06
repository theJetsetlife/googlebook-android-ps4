#!/usr/bin/env python3
"""Fail when tracked text files contain local machine paths.

Published documents and scripts should refer to the build drive and work trees
through variables ($BOOT28_BUILD_ROOT, $BOOT28_WORK, $HOME) rather than one
developer's absolute paths. Verbatim evidence, such as captured serial logs and
hash-pinned kernel configuration records, is exempt because editing it would
change the recorded bytes; those files are listed in
docs/BOOT28/public-wording-allowlist.txt with a reason.
"""

from __future__ import annotations

import argparse
from fnmatch import fnmatch
from pathlib import Path
import re
import subprocess
import sys

REPO = Path(__file__).resolve().parents[1]
ALLOWLIST = REPO / "docs/BOOT28/public-wording-allowlist.txt"
PATTERNS = [
    re.compile(r"/run/media/[A-Za-z0-9_.-]+/"),
    re.compile(r"/home/(?!public/|user/|read\b|linux\.img)[A-Za-z0-9_.-]+/"),
    re.compile(r"/tmp/claude-\d+/"),
]


def allowlist() -> list[str]:
    if not ALLOWLIST.exists():
        return []
    globs = []
    for line in ALLOWLIST.read_text().splitlines():
        line = line.split("#", 1)[0].strip()
        if line:
            globs.append(line)
    return globs


def tracked_text_files() -> list[Path]:
    names = subprocess.run(["git", "ls-files", "-z"], cwd=REPO, capture_output=True,
                           check=True).stdout.split(b"\0")
    files = []
    for name in names:
        if not name:
            continue
        path = REPO / name.decode()
        try:
            head = path.read_bytes()[:8192]
        except (FileNotFoundError, IsADirectoryError):
            continue
        if b"\0" not in head:
            files.append(path)
    return files


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    exempt = allowlist()
    findings = []
    for path in tracked_text_files():
        rel = path.relative_to(REPO).as_posix()
        if any(fnmatch(rel, pattern) for pattern in exempt):
            continue
        for number, line in enumerate(path.read_text(errors="replace").splitlines(), 1):
            if any(p.search(line) for p in PATTERNS):
                findings.append(f"{rel}:{number}: {line.strip()[:120]}")
    for finding in findings:
        print(finding)
    if findings:
        print(f"\n{len(findings)} local path(s) found. Use $BOOT28_BUILD_ROOT, $BOOT28_WORK or "
              "$HOME, or add verbatim evidence to docs/BOOT28/public-wording-allowlist.txt.")
        return 1
    print("No local machine paths in tracked text files.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
