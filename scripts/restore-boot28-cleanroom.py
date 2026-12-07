#!/usr/bin/env python3
"""Restore a BOOT28 build root from the private GitHub releases alone.

Downloads the Ruby image bundle release and a cleanroom input bundle release
with the GitHub CLI, verifies every asset against its lock, and lays out a
build root that a candidate recipe resolves without any other local state:

  <build-root>/cleanroom-bundles/<ruby-bundle>/   Ruby images (recipe ${RUBY_BUNDLE})
  <build-root>/<path>                             every cleanroom input at its recipe path

Then build with, for example:

  BOOT28_BUILD_ROOT=<build-root> scripts/build-boot28-candidate.py \\
      --recipe docs/BOOT28/recipes/candidate024q-virgl-010.json --work <dir> \\
      --steps system,gbvendor,vbmeta,assemble

Private signing keys are never part of either release; supply them through
BOOT28_AVB_KEY and BOOT28_APEX_KEY_DIR as for any build.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
DEFAULT_REPOSITORY = "theJetsetlife/googlebook-android-ps4"
DEFAULT_RUBY_TAG = "boot28-ruby-base-candidate016-2026-12-05"
DEFAULT_RUBY_BUNDLE = "ruby-candidate016-v1"
RUBY_LOCK = "ruby-image-bundle.lock.json"
INPUT_LOCK = "cleanroom-input-bundle.lock.json"


def run(command: list[str]) -> None:
    print("+ " + " ".join(command), flush=True)
    subprocess.run(command, check=True)


def release_sizes(repository: str, tag: str) -> dict[str, int]:
    out = subprocess.check_output(
        ["gh", "api", "--paginate", f"repos/{repository}/releases/tags/{tag}",
         "-q", ".assets[] | \"\\(.name) \\(.size)\""], text=True)
    return {name: int(size) for name, size in (line.rsplit(" ", 1) for line in out.splitlines())}


def download(repository: str, tag: str, destination: Path, attempts: int = 6) -> None:
    """Download every asset of a release, retrying dropped connections.

    An asset whose size differs from the release record (a truncated earlier
    attempt) is deleted and fetched again; content hashes are checked later
    against the bundle lock.
    """
    destination.mkdir(parents=True, exist_ok=True)
    sizes = release_sizes(repository, tag)
    for attempt in range(1, attempts + 1):
        for name, size in sizes.items():
            path = destination / name
            if path.exists() and path.stat().st_size != size:
                path.unlink()
        missing = [n for n, size in sizes.items() if not (destination / n).is_file()]
        if not missing:
            return
        print(f"download attempt {attempt}: {len(missing)} of {len(sizes)} assets to fetch", flush=True)
        result = subprocess.run(["gh", "release", "download", tag, "--repo", repository,
                                 "--dir", str(destination), "--skip-existing"])
        if result.returncode != 0:
            time.sleep(min(60, 10 * attempt))
    raise SystemExit(f"Could not download all assets of {tag} after {attempts} attempts")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--build-root", type=Path, required=True,
                        help="new, empty directory to populate")
    parser.add_argument("--download-dir", type=Path,
                        help="where release assets are downloaded (default: <build-root>/.downloads)")
    parser.add_argument("--repository", default=DEFAULT_REPOSITORY)
    parser.add_argument("--ruby-tag", default=DEFAULT_RUBY_TAG)
    parser.add_argument("--ruby-bundle", default=DEFAULT_RUBY_BUNDLE)
    parser.add_argument("--inputs-tag", required=True,
                        help="cleanroom input bundle release tag")
    parser.add_argument("--keep-downloads", action="store_true")
    args = parser.parse_args()

    root = args.build_root.resolve()
    if root.exists() and any(p for p in root.iterdir() if p.name != ".downloads"):
        raise SystemExit(f"Build root is not empty: {root}")
    root.mkdir(parents=True, exist_ok=True)
    downloads = (args.download_dir or root / ".downloads").resolve()

    ruby_assets = downloads / "ruby"
    download(args.repository, args.ruby_tag, ruby_assets)
    bundle = root / "cleanroom-bundles" / args.ruby_bundle
    (bundle / "assets").mkdir(parents=True)
    for asset in sorted(ruby_assets.iterdir()):
        if asset.name in (RUBY_LOCK, "README.md"):
            shutil.copyfile(asset, bundle / asset.name)
        else:
            shutil.copyfile(asset, bundle / "assets" / asset.name)
    run([sys.executable, str(REPO / "scripts" / "boot28-ruby-image-bundle.py"), "verify",
         "--bundle-dir", str(bundle), "--lock", str(bundle / RUBY_LOCK)])

    input_assets = downloads / "inputs"
    download(args.repository, args.inputs_tag, input_assets)
    run([sys.executable, str(REPO / "scripts" / "boot28-cleanroom-input-bundle.py"), "restore",
         "--asset-dir", str(input_assets), "--lock", str(input_assets / INPUT_LOCK),
         "--build-root", str(root)])
    lock = json.loads((input_assets / INPUT_LOCK).read_text())
    (root / "cleanroom-restore.json").write_text(json.dumps({
        "repository": args.repository,
        "ruby_release": args.ruby_tag,
        "inputs_release": args.inputs_tag,
        "recipe": lock.get("recipe"),
        "entries": len(lock["entries"]),
    }, indent=2) + "\n")

    if not args.keep_downloads and downloads.is_relative_to(root):
        shutil.rmtree(downloads)
    print(f"Build root ready: {root}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
