#!/usr/bin/env python3
"""Classify every input of a BOOT28 candidate recipe by how it can be recovered.

An input is "release" when an uploaded bundle lock (the Ruby image bundle or a
cleanroom input bundle) records its SHA-256, and "local-only" otherwise. A
local-only input is lost if the build drive is lost. The report also names
the committed script that rebuilds each input, where one exists; a script is
documentation of provenance, not proof of a reproducible rebuild.

Usage:
  inventory-boot28-cleanroom.py --recipe R [--lock L ...] [--output report.json]

BOOT28_BUILD_ROOT and BOOT28_RUBY_BUNDLE resolve recipe paths exactly as
build-boot28-candidate.py does. Exit status is 0 when every input is covered by
a release lock and its file matches the recipe hash, 1 otherwise.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]

# Committed scripts that build an input, by recipe input name or name prefix.
BUILD_SCRIPTS = {
    "jaguar_libz": "scripts/build-jaguar-libz.py",
    "virgl_": "scripts/build-boot28-mesa-api37.sh",
    "fec": None,
    "qemu": "docs/BOOT28/qemu (pinned QEMU 11.1.3 source and patches)",
    "qemu_kernel": "scripts/build-googlebook-kernel.sh",
}


def load_pipeline():
    spec = importlib.util.spec_from_file_location(
        "boot28_pipeline", REPO / "scripts" / "build-boot28-candidate.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(8 * 1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def lock_hashes(lock_path: Path) -> dict[str, str]:
    """Map SHA-256 to asset name for every hash recorded anywhere in a lock."""
    found: dict[str, str] = {}

    def walk(node, name=""):
        if isinstance(node, dict):
            label = node.get("name") or node.get("asset") or node.get("path") or name
            for key, value in node.items():
                if key in ("sha256", "restored_sha256", "source_sha256") and isinstance(value, str):
                    found.setdefault(value, str(label))
                else:
                    walk(value, str(label))
        elif isinstance(node, list):
            for item in node:
                walk(item, name)

    walk(json.loads(lock_path.read_text()))
    return found


def script_for(name: str) -> str | None:
    if name in BUILD_SCRIPTS:
        return BUILD_SCRIPTS[name]
    for prefix, script in BUILD_SCRIPTS.items():
        if prefix.endswith("_") and name.startswith(prefix):
            return script
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--recipe", type=Path, required=True)
    parser.add_argument("--lock", type=Path, action="append", default=[],
                        help="uploaded bundle lock JSON; repeatable")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--skip-hash", action="store_true",
                        help="trust the recipe hash instead of hashing each file")
    args = parser.parse_args()

    pipeline = load_pipeline()
    recipe = pipeline.load_recipe(args.recipe)
    variables = pipeline.build_variables(recipe)
    covered: dict[str, str] = {}
    for lock in args.lock:
        covered.update(lock_hashes(lock))

    rows = []
    ok = True
    for name, entry in recipe["inputs"].items():
        path = Path(pipeline.expand(entry["path"], variables))
        expected = entry.get("sha256")
        row = {"name": name, "path": entry["path"], "sha256": expected,
               "exists": path.is_file(), "build_script": script_for(name)}
        if path.is_file():
            row["bytes"] = path.stat().st_size
            if not args.skip_hash:
                row["file_matches_recipe"] = sha256_file(path) == expected
        row["class"] = "release" if expected in covered else "local-only"
        if expected in covered:
            row["release_asset"] = covered[expected]
        if row["class"] != "release" or row.get("file_matches_recipe") is False:
            ok = False
        rows.append(row)

    summary = {
        "recipe": recipe.get("name"),
        "locks": [lock.name for lock in args.lock],
        "inputs": len(rows),
        "release": sum(row["class"] == "release" for row in rows),
        "local_only": [row["name"] for row in rows if row["class"] == "local-only"],
        "hash_mismatch": [row["name"] for row in rows if row.get("file_matches_recipe") is False],
        "rows": rows,
    }
    text = json.dumps(summary, indent=2) + "\n"
    if args.output:
        args.output.write_text(text)
    print(json.dumps({k: v for k, v in summary.items() if k != "rows"}, indent=2))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
