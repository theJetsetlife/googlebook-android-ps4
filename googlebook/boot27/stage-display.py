#!/usr/bin/env python3
"""Stage PS4 display compatibility changes for the local Android 17 BOOT26 ACK.
Dry-run by default. Never rebuild or replace userspace or boot media.
"""
import argparse
import difflib
import hashlib
import json
import pathlib
import re
import shutil
import subprocess
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
TARGETS = {
    "drivers/gpu/drm/amd/amdgpu/dce_v8_0.c",
    "drivers/gpu/drm/amd/amdgpu/ps4_bridge.c",
}

def git(cwd, *args, data=None):
    return subprocess.run(["git", *args], cwd=cwd, input=data,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE)

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--kernel", required=True, type=pathlib.Path)
    p.add_argument("--out", required=True, type=pathlib.Path)
    p.add_argument("--apply", action="store_true")
    p.add_argument("--include-optional", action="store_true")
    p.add_argument("--expect-report", type=pathlib.Path,
                   help="Required with --apply: successful dry-run report for the same source and patches")
    a = p.parse_args()
    if a.apply and not a.expect_report:
        p.error("--apply requires --expect-report from a successful dry run")
    src = a.kernel.resolve()
    out = a.out.resolve()
    if not (src / "Makefile").is_file():
        p.error("kernel Makefile not found")
    mk = (src / "Makefile").read_text()
    for key, val in (("VERSION", "6"), ("PATCHLEVEL", "18"), ("SUBLEVEL", "21")):
        if not re.search(r"^" + key + r"[ \t]*=[ \t]*" + val + r"[ \t]*$", mk, re.M):
            p.error("expected ACK 6.18.21")
    if not all((src / path).is_file() for path in TARGETS):
        p.error("PS4 display sources missing")
    if out.exists() or out == src or src in out.parents:
        p.error("choose a new output directory outside the kernel checkout")
    root = git(src, "rev-parse", "--show-toplevel")
    if root.returncode or pathlib.Path(root.stdout.decode().strip()).resolve() != src:
        p.error("kernel must be the Git checkout root")
    rev = git(src, "rev-parse", "HEAD")
    if rev.returncode:
        p.error("cannot identify kernel HEAD")
    head = rev.stdout.decode().strip()
    specs = json.loads((HERE / "sources.json").read_text())["patches"]
    chosen = [x for x in specs if x["default"] or a.include_optional]
    out.mkdir(parents=True)
    report = []
    with tempfile.TemporaryDirectory(prefix="gb01-boot27-") as tmp:
        stage = pathlib.Path(tmp)
        original = {}
        for path in sorted(TARGETS):
            dest = stage / path
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src / path, dest)
            original[path] = dest.read_bytes()
        for x in chosen:
            data = (HERE / x["file"]).read_bytes()
            blob = hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()
            if blob != x.get("local_blob"):
                raise RuntimeError("patch blob integrity mismatch: " + x["file"])
            paths = re.findall(rb"^diff --git a/(\S+) b/(\S+)$", data, re.M)
            if not paths or any(a != b or a.decode() not in TARGETS for a,b in paths):
                raise RuntimeError("unexpected patch paths: " + x["file"])
            check = git(stage, "apply", "--check", "-", data=data)
            if check.returncode == 0:
                result = git(stage, "apply", "-", data=data)
                if result.returncode:
                    raise RuntimeError(result.stderr.decode(errors="replace"))
                status = "staged"
            elif git(stage, "apply", "--reverse", "--check", "-", data=data).returncode == 0:
                status = "already present"
            else:
                status = "conflict"
            report.append({"file": x["file"], "status": status,
                           "detail": check.stderr.decode(errors="replace") if status == "conflict" else ""})
            print(status + ": " + x["file"], flush=True)
        parts = []
        for path in sorted(TARGETS):
            after = (stage / path).read_bytes()
            if original[path] != after:
                parts.append(("diff --git a/"+path+" b/"+path+"\n").encode())
                parts.extend(difflib.diff_bytes(difflib.unified_diff,
                    original[path].splitlines(keepends=True), after.splitlines(keepends=True),
                    fromfile=("a/"+path).encode(), tofile=("b/"+path).encode()))
        combined = b"".join(parts)
        (out / "boot27-display.patch").write_bytes(combined)
        conflicts = any(x["status"] == "conflict" for x in report)
        state = {"target": "Android 17 API 37", "kernel": str(src), "head": head,
                 "source_sha256": {p: hashlib.sha256(v).hexdigest() for p,v in original.items()},
                 "patches": report, "patch_blobs": {x["file"]: x["local_blob"] for x in chosen},
                 "combined_sha256": hashlib.sha256(combined).hexdigest(),
                 "complete": False, "applied": False}
        def save_report():
            (out / "report.json").write_text(json.dumps(state, indent=2)+"\n")
        save_report()
        if conflicts:
            print("Conflicts require manual backport; kernel unchanged. Partial diff is for review only.")
            return 2
        if any((src/path).read_bytes() != original[path] for path in TARGETS):
            raise RuntimeError("source changed since staging")
        if combined:
            check = git(src, "apply", "--check", "-", data=combined)
            if check.returncode:
                print(check.stderr.decode(errors="replace"))
                return 3
        if a.apply:
            expected = json.loads(a.expect_report.read_text())
            keys = ("kernel", "head", "source_sha256", "patch_blobs", "combined_sha256")
            if not expected.get("complete") or expected.get("applied") or any(expected.get(k) != state[k] for k in keys):
                raise RuntimeError("dry-run report does not match this checkout and patch batch")
        state["complete"] = True
        save_report()
        if a.apply and combined:
            if any((src/path).read_bytes() != original[path] for path in TARGETS):
                raise RuntimeError("source changed since staging")
            result = git(src, "apply", "-", data=combined)
            if result.returncode:
                raise RuntimeError(result.stderr.decode(errors="replace"))
            state["applied"] = True
            save_report()
        print("Batch validated against checkout; build and hardware tests still required.")
        return 0

if __name__ == "__main__":
    raise SystemExit(main())
