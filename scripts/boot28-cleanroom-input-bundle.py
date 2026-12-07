#!/usr/bin/env python3
"""Package, verify, or restore the BOOT28 cleanroom input bundle.

The Ruby image bundle (boot28-ruby-image-bundle.py) carries the proprietary
Ruby base images. A candidate recipe also uses derived inputs that only exist
on the build drive: derived system and disk images, Jaguar library builds,
Mesa/minigbm VirGL libraries, the pinned QEMU build, the QEMU kernel and
initramfs. This bundle carries every recipe input that the given covering
locks do not already record, plus named extra files or directories, so that a
private release can restore a build root from which the recipe rebuilds.

Every entry is stored under its path relative to the build root. A file is
split into chunks of at most --chunk-bytes uncompressed bytes and each chunk is
compressed with zstd, so no release asset reaches GitHub's 2 GB limit.
Directories are stored as a deterministic tar archive. The lock records the
SHA-256 and size of every file, uncompressed chunk and asset.

  package --recipe R --covered-lock L --build-root B --output DIR --lock-output F
          --release-tag TAG [--extra RELPATH ...]
  verify  --asset-dir DIR --lock F
  restore --asset-dir DIR --lock F --build-root NEW_ROOT
  drop    --lock F --name-prefix P [...] --output-lock F2
          (writes a lock without the matching entries and prints their assets)
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
FORMAT = "BOOT28-cleanroom-input-bundle-v1"
MAX_RELEASE_ASSET_BYTES = 2_000_000_000
DEFAULT_CHUNK_BYTES = 1_500_000_000
BLOCK = 8 * 1024 * 1024
TREE_TAR_LIMIT = 256 * 1024 * 1024


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(BLOCK), b""):
            digest.update(block)
    return digest.hexdigest()


def safe_relative(value: str) -> Path:
    path = Path(value)
    if path.is_absolute() or ".." in path.parts or not path.parts:
        raise SystemExit(f"Unsafe relative path in lock: {value!r}")
    return path


def asset_stem(relative: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "__", relative)


def lock_hashes(lock_path: Path) -> set[str]:
    found: set[str] = set()

    def walk(node):
        if isinstance(node, dict):
            for key, value in node.items():
                if key.endswith("sha256") and isinstance(value, str):
                    found.add(value)
                else:
                    walk(value)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(json.loads(lock_path.read_text()))
    return found


def load_pipeline():
    spec = importlib.util.spec_from_file_location(
        "boot28_pipeline", REPO / "scripts" / "build-boot28-candidate.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def deterministic_tar(directory: Path, destination: Path) -> None:
    """Write directory as a tar whose bytes depend only on content and modes."""
    def normalize(info: tarfile.TarInfo) -> tarfile.TarInfo:
        info.uid = info.gid = 0
        info.uname = info.gname = ""
        info.mtime = 0
        return info

    with tarfile.open(destination, "w", format=tarfile.PAX_FORMAT) as archive:
        entries = sorted(p for p in directory.rglob("*"))
        for path in entries:
            if path.is_symlink() and not path.exists():
                raise SystemExit(f"Dangling symlink inside {directory}: {path}")
            archive.add(path.resolve() if path.is_symlink() else path,
                        arcname=str(path.relative_to(directory)), recursive=False,
                        filter=normalize)


def provenance_note(source: Path) -> str | None:
    for candidate in (source.parent / "README.txt", source.parent / "README.md"):
        if candidate.is_file():
            return candidate.read_text(errors="replace").strip()[:4000]
    return None


def package_file(source: Path, relative: str, out: Path, chunk_bytes: int) -> dict:
    chunks = []
    digest = hashlib.sha256()
    size = 0
    stem = asset_stem(relative)
    with source.open("rb") as stream:
        index = 0
        while True:
            data_digest = hashlib.sha256()
            chunk_size = 0
            asset = out / f"{stem}.part{index:03d}.zst"
            process = subprocess.Popen(["zstd", "-q", "-T0", "-6", "-o", str(asset)],
                                       stdin=subprocess.PIPE)
            while chunk_size < chunk_bytes:
                block = stream.read(min(BLOCK, chunk_bytes - chunk_size))
                if not block:
                    break
                process.stdin.write(block)
                data_digest.update(block)
                digest.update(block)
                chunk_size += len(block)
            process.stdin.close()
            if process.wait() != 0:
                raise SystemExit(f"zstd failed for {source}")
            if chunk_size == 0 and index > 0:
                asset.unlink()
                break
            asset_size = asset.stat().st_size
            if asset_size >= MAX_RELEASE_ASSET_BYTES:
                raise SystemExit(f"Compressed chunk too large for a release asset: {asset}")
            chunks.append({"asset": asset.name, "uncompressed_size_bytes": chunk_size,
                           "uncompressed_sha256": data_digest.hexdigest(),
                           "asset_size_bytes": asset_size, "asset_sha256": sha256_file(asset)})
            size += chunk_size
            index += 1
            if chunk_size < chunk_bytes:
                break
    return {"size_bytes": size, "sha256": digest.hexdigest(), "chunks": chunks}


def package(args) -> None:
    if not shutil.which("zstd"):
        raise SystemExit("zstd is required")
    if not 0 < args.chunk_bytes < MAX_RELEASE_ASSET_BYTES:
        raise SystemExit("--chunk-bytes must be positive and below 2,000,000,000")
    build_root = args.build_root.resolve(strict=True)
    out = args.output.resolve()
    if out.exists():
        raise SystemExit(f"Refusing to overwrite an existing bundle: {out}")
    out.mkdir(parents=True)

    pipeline = load_pipeline()
    recipe = pipeline.load_recipe(args.recipe)
    os.environ["BOOT28_BUILD_ROOT"] = str(build_root)
    variables = pipeline.build_variables(recipe)
    covered: set[str] = set()
    for lock in args.covered_lock:
        covered |= lock_hashes(lock)

    entries = []
    wanted: list[tuple[str, str, str | None]] = []
    for name, entry in sorted(recipe["inputs"].items()):
        if entry["sha256"] in covered:
            continue
        if not entry["path"].startswith("${BUILD_ROOT}/"):
            raise SystemExit(f"Uncovered input outside the build root: {name} {entry['path']}")
        wanted.append((name, entry["path"][len("${BUILD_ROOT}/"):], entry["sha256"]))
    for extra in args.extra:
        wanted.append((f"extra:{extra}", extra, None))

    for name, relative, expected in wanted:
        source = build_root / safe_relative(relative)
        if not source.exists():
            raise SystemExit(f"Missing bundle source: {source}")
        record = {"name": name, "relative_path": relative}
        if source.is_dir() and sum(f.stat().st_size for f in source.rglob("*") if f.is_file()) > TREE_TAR_LIMIT:
            files = sorted(f for f in source.rglob("*") if f.is_file())
            wanted.extend((f"{name}/{f.relative_to(source)}", str(Path(relative) / f.relative_to(source)), None)
                          for f in files)
            print(f"expanded {name} into {len(files)} files", flush=True)
            continue
        if source.is_dir():
            with tempfile.TemporaryDirectory(dir=out) as scratch:
                tar_path = Path(scratch) / "dir.tar"
                deterministic_tar(source, tar_path)
                record["kind"] = "directory-tar"
                record.update(package_file(tar_path, relative + ".tar", out, args.chunk_bytes))
        else:
            record["kind"] = "file"
            record["mode"] = oct(source.resolve(strict=True).stat().st_mode & 0o777)
            record.update(package_file(source.resolve(strict=True), relative, out, args.chunk_bytes))
            if expected and record["sha256"] != expected:
                raise SystemExit(f"{name}: file hash {record['sha256']} differs from recipe {expected}")
            note = provenance_note(source)
            if note:
                record["provenance_readme"] = note
        entries.append(record)
        print(f"packaged {name}: {record['size_bytes']} bytes in {len(record['chunks'])} asset(s)",
              flush=True)

    lock = {
        "format": FORMAT,
        "release_tag": args.release_tag,
        "recipe": recipe["name"],
        "covered_by": [lock.name for lock in args.covered_lock],
        "zstd": subprocess.check_output(["zstd", "--version"], text=True).strip().lstrip("* "),
        "entries": entries,
    }
    args.lock_output.write_text(json.dumps(lock, indent=2) + "\n")
    shutil.copyfile(args.lock_output, out / "cleanroom-input-bundle.lock.json")
    sums = sorted(p for p in out.iterdir() if p.is_file() and p.name != "SHA256SUMS")
    (out / "SHA256SUMS").write_text("".join(f"{sha256_file(p)}  {p.name}\n" for p in sums))
    print(f"wrote {len(entries)} entries, {sum(len(e['chunks']) for e in entries)} assets to {out}")


def verify_assets(asset_dir: Path, lock: dict) -> None:
    for entry in lock["entries"]:
        for chunk in entry["chunks"]:
            asset = asset_dir / chunk["asset"]
            if not asset.is_file():
                raise SystemExit(f"Missing asset: {chunk['asset']}")
            if (asset.stat().st_size != chunk["asset_size_bytes"] or
                    sha256_file(asset) != chunk["asset_sha256"]):
                raise SystemExit(f"Asset hash or size mismatch: {chunk['asset']}")


def read_lock(path: Path) -> dict:
    lock = json.loads(path.read_text())
    if lock.get("format") != FORMAT:
        raise SystemExit(f"Not a {FORMAT} lock: {path}")
    return lock


def verify(args) -> None:
    lock = read_lock(args.lock)
    verify_assets(args.asset_dir, lock)
    print(f"verified {sum(len(e['chunks']) for e in lock['entries'])} assets "
          f"for {len(lock['entries'])} entries")


def restore(args) -> None:
    lock = read_lock(args.lock)
    asset_dir = args.asset_dir.resolve(strict=True)
    verify_assets(asset_dir, lock)
    root = args.build_root.resolve()
    root.mkdir(parents=True, exist_ok=True)
    for entry in lock["entries"]:
        relative = safe_relative(entry["relative_path"])
        target = root / relative
        # A directory may already hold files restored from another entry (the
        # QEMU kernel folder contains the separately listed bzImage); it is
        # merged below, file by file.
        if target.exists() and not (entry["kind"] == "directory-tar" and target.is_dir()):
            raise SystemExit(f"Refusing to overwrite: {target}")
        target.parent.mkdir(parents=True, exist_ok=True)
        staging = target.parent / (target.name + ".restoring")
        digest = hashlib.sha256()
        with staging.open("xb") as destination:
            for chunk in entry["chunks"]:
                process = subprocess.Popen(["zstd", "-q", "-d", "-c", str(asset_dir / chunk["asset"])],
                                           stdout=subprocess.PIPE)
                chunk_digest = hashlib.sha256()
                chunk_size = 0
                for block in iter(lambda: process.stdout.read(BLOCK), b""):
                    if entry["kind"] == "file" and not any(block):
                        destination.seek(len(block), os.SEEK_CUR)
                    else:
                        destination.write(block)
                    digest.update(block)
                    chunk_digest.update(block)
                    chunk_size += len(block)
                process.stdout.close()
                if process.wait() != 0:
                    raise SystemExit(f"zstd failed for {chunk['asset']}")
                if (chunk_size != chunk["uncompressed_size_bytes"] or
                        chunk_digest.hexdigest() != chunk["uncompressed_sha256"]):
                    raise SystemExit(f"Chunk content mismatch: {chunk['asset']}")
            destination.truncate(sum(c["uncompressed_size_bytes"] for c in entry["chunks"]))
            destination.flush()
            os.fsync(destination.fileno())
        if digest.hexdigest() != entry["sha256"]:
            staging.unlink()
            raise SystemExit(f"Restored content hash mismatch: {relative}")
        if entry["kind"] == "directory-tar":
            target.mkdir(parents=True, exist_ok=True)
            with tarfile.open(staging) as archive:
                members = []
                for member in archive.getmembers():
                    existing = target / member.name
                    if not existing.exists() and not existing.is_symlink():
                        members.append(member)
                        continue
                    if member.isdir() and existing.is_dir():
                        continue
                    source = archive.extractfile(member) if member.isfile() else None
                    if (source is None or not existing.is_file() or existing.is_symlink()
                            or hashlib.sha256(source.read()).hexdigest() != sha256_file(existing)):
                        raise SystemExit(f"Refusing to overwrite: {existing}")
                archive.extractall(target, members=members, filter="data")
            staging.unlink()
        else:
            staging.rename(target)
            target.chmod(int(entry.get("mode", "0o644"), 8))
        print(f"restored {entry['name']} -> {relative}", flush=True)
    print(f"restored {len(lock['entries'])} entries into {root}")


def drop(args) -> None:
    lock = read_lock(args.lock)
    kept, removed = [], []
    for entry in lock["entries"]:
        (removed if any(entry["name"].startswith(p) for p in args.name_prefix) else kept).append(entry)
    if not removed:
        raise SystemExit("No entry matches the given prefixes")
    lock["entries"] = kept
    args.output_lock.write_text(json.dumps(lock, indent=2) + "\n")
    for entry in removed:
        for chunk in entry["chunks"]:
            print(chunk["asset"])
    print(f"kept {len(kept)} entries, removed {len(removed)}", file=sys.stderr)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    make = sub.add_parser("package")
    make.add_argument("--recipe", type=Path, required=True)
    make.add_argument("--covered-lock", type=Path, action="append", default=[])
    make.add_argument("--build-root", type=Path, required=True)
    make.add_argument("--output", type=Path, required=True)
    make.add_argument("--lock-output", type=Path, required=True)
    make.add_argument("--release-tag", required=True)
    make.add_argument("--extra", action="append", default=[],
                      help="extra file or directory, relative to the build root")
    make.add_argument("--chunk-bytes", type=int, default=DEFAULT_CHUNK_BYTES)
    check = sub.add_parser("verify")
    check.add_argument("--asset-dir", type=Path, required=True)
    check.add_argument("--lock", type=Path, required=True)
    rebuild = sub.add_parser("restore")
    rebuild.add_argument("--asset-dir", type=Path, required=True)
    rebuild.add_argument("--lock", type=Path, required=True)
    rebuild.add_argument("--build-root", type=Path, required=True)
    prune = sub.add_parser("drop")
    prune.add_argument("--lock", type=Path, required=True)
    prune.add_argument("--name-prefix", action="append", required=True)
    prune.add_argument("--output-lock", type=Path, required=True)
    args = parser.parse_args()
    {"package": package, "verify": verify, "restore": restore, "drop": drop}[args.command](args)


if __name__ == "__main__":
    main()
