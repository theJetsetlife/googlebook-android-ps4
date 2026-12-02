#!/usr/bin/env python3
"""Acquire pinned GBRUNCH source and prepare local Googlebook research inputs."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
LOCK = json.loads((ROOT / "googlebook/sources.json").read_text())

def run(*args):
    subprocess.run([str(x) for x in args], check=True)

def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()

def verify(path, expected):
    if path.is_symlink() or not path.is_file() or sha(path) != expected:
        sys.exit("Input integrity check failed: " + str(path))

def source(work):
    src = work / "gbrunch"
    url, rev = (LOCK["gbrunch"][k] for k in ("url", "revision"))
    if not src.exists():
        run("git", "clone", url, src)
    if subprocess.check_output(["git", "-C", str(src), "remote", "get-url", "origin"], text=True).strip() != url:
        sys.exit("Unexpected source remote")
    current = subprocess.run(["git", "-C", str(src), "rev-parse", "--verify", "HEAD"],
                             capture_output=True, text=True)
    if current.returncode == 0 and subprocess.check_output(
            ["git", "-C", str(src), "status", "--porcelain", "--untracked-files=no"],
            text=True).strip():
        sys.exit("Preserve modified upstream source before retrying")
    run("git", "-C", src, "fetch", "--no-tags", "origin", rev)
    run("git", "-C", src, "checkout", "--detach", rev)
    if subprocess.check_output(["git", "-C", str(src), "rev-parse", "HEAD"], text=True).strip() != rev:
        sys.exit("Wrong source revision")
    return src

def checkout_ack(work):
    """Keep a genuine, pinned Git checkout separate from GBRUNCH's audited archive."""
    dst = work / "ack-git"
    revision = LOCK["ack"]["revision"]
    url = LOCK["ack"]["git_url"]
    if not dst.exists():
        dst.mkdir()
        run("git", "-C", dst, "init")
        run("git", "-C", dst, "remote", "add", "origin", url)
    def git(*args):
        return subprocess.check_output(["git", "-C", str(dst), *args], text=True).strip()
    if git("remote", "get-url", "origin") != url:
        sys.exit("Unexpected ACK remote")
    if git("status", "--porcelain"):
        sys.exit("ACK checkout has changes; preserve them before syncing")
    head = subprocess.run(["git", "-C", str(dst), "rev-parse", "--verify", "HEAD"],
                          capture_output=True, text=True)
    if head.returncode == 0 and head.stdout.strip() != revision:
        sys.exit("ACK checkout has a different HEAD; preserve existing port commits")
    if head.returncode != 0:
        tag = "refs/tags/" + LOCK["ack"]["tag"]
        run("git", "-C", dst, "fetch", "--depth=1", "--no-tags", "origin", tag)
        if git("rev-parse", "FETCH_HEAD^{commit}") != revision:
            sys.exit("Official release tag does not match pinned ACK revision")
        run("git", "-C", dst, "checkout", "--detach", revision)
    if git("rev-parse", "HEAD") != revision:
        sys.exit("Wrong ACK checkout revision")
    print("Pinned ACK Git checkout:", dst)
    return dst

def recovery(work, archive=None):
    r = LOCK["recovery"]
    cache = work / "recovery"
    cache.mkdir(exist_ok=True)
    z = archive.resolve() if archive else cache / "ruby-recovery.zip"
    if not z.exists() and not archive:
        part = cache / "ruby-recovery.zip.part"
        run("curl", "--fail", "--location", "--retry", "3", "--proto", "=https",
            "--proto-redir", "=https", "--continue-at", "-", "--output", part, r["url"])
        verify(part, r["zip_sha256"])
        part.rename(z)
    verify(z, r["zip_sha256"])
    raw = cache / "ruby-recovery.raw"
    if not raw.exists():
        part = cache / "ruby-recovery.raw.part"
        with zipfile.ZipFile(z) as package:
            members = [m for m in package.infolist() if not m.is_dir() and m.file_size == r["raw_bytes"]]
            if len(members) != 1:
                sys.exit("Unexpected official recovery ZIP layout")
            with package.open(members[0]) as src, part.open("xb") as dst:
                while chunk := src.read(8 << 20):
                    if chunk.count(0) == len(chunk):
                        dst.seek(len(chunk), os.SEEK_CUR)
                    else:
                        dst.write(chunk)
                dst.truncate(r["raw_bytes"])
        verify(part, r["raw_sha256"])
        part.chmod(0o444)
        part.rename(raw)
    if raw.stat().st_size != r["raw_bytes"]:
        sys.exit("Raw image size mismatch")
    verify(raw, r["raw_sha256"])
    return raw

def inspect(src, raw, work):
    out = work / "recovery-inspection"
    if out.exists():
        sys.exit("Preserve or move the existing inspection directory first")
    run(sys.executable, src / "tools/inspect_recovery.py", raw, out)
    kernel = out / "boot_a/kernel"
    if not kernel.is_file():
        sys.exit("Recovery kernel missing")
    for tool, name in (("extract-ikconfig", "kernel.config"), ("extract-vmlinux", "vmlinux")):
        with (out / name).open("xb") as f:
            subprocess.run(["bash", str(src / "tools" / tool), str(kernel)], stdout=f, check=True)
    print("Read-only recovery inspection:", out)

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("stage", choices=("source", "recovery", "ack", "ack-git", "inspect"))
    p.add_argument("--work", type=Path, default=ROOT / "work/googlebook")
    p.add_argument("--recovery-zip", type=Path)
    a = p.parse_args()
    work = a.work.resolve()
    work.mkdir(parents=True, exist_ok=True)
    if a.stage == "recovery":
        print(recovery(work, a.recovery_zip))
        return
    src = source(work)
    if a.stage == "source":
        print(src)
    elif a.stage == "ack-git":
        checkout_ack(work)
    elif a.stage == "ack":
        run(sys.executable, src / "tools/prepare_amd_build_inputs.py", "--full-source", "--work", work / "ack")
    elif a.stage == "inspect":
        raw = recovery(work, a.recovery_zip)
        print(raw)
        inspect(src, raw, work)

if __name__ == "__main__":
    main()
