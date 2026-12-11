#!/usr/bin/env python3
"""Content-addressed storage and incremental-update bookkeeping for donor (Ruby) releases.

One local store holds every distinct file content once, addressed by SHA-256, and records everything that is
derived from it:

  objects/ab/<sha256>        immutable file contents, mode 0444, never rewritten in place
  manifests/<release>.json   a release described as paths -> content hash + metadata (the source of truth for
                             reconstruction and rollback; the file tree itself need not be kept)
  results/ab/<key>.json      the output of a deterministic transform (static recompile) keyed by input hash,
                             tool hash and target configuration, pointing at an object
  scan/<sha>.<tool>.json     per-file site counts (the existing static-recompiler scan cache)
  pins/<name>                names a manifest that must stay reconstructible
  active/<pid>               a running build that protects the objects it reads

Content and metadata are kept apart: the hash identifies bytes only, while mode, ownership, SELinux label,
capabilities, other extended attributes and symlink targets are stored per path, so two paths with equal bytes
but different labels stay different and a restored tree is exact.

Materialization never hardlinks a file that a build may modify. `materialize` makes a copy-on-write clone where
the filesystem supports it (btrfs/XFS) and a plain copy otherwise, so editing an assembled tree cannot reach a
shared object. Hardlinks are offered only for explicit read-only use.

The store lives outside Git. Nothing here deletes a source tree, a recovery image or an active candidate; the
only deletion is `gc --execute` of unreferenced store objects, and it is a dry run unless asked.
"""
import argparse
import concurrent.futures
import hashlib
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import zipfile

SCHEMA = 1
ELF_MAGIC = b"\x7fELF"
EM_X86_64 = 62
# The target the recompiler adapts to; part of every cached result's key.
TARGET = {"arch": "x86_64", "cpu": "btver2-jaguar", "features": "-bmi2,-avx2,-avx512,-fma,-f16c-vex-subset"}
XATTR_NAMES_SKIP = ()


def sha256_file(path, block=1 << 20):
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        for chunk in iter(lambda: stream.read(block), b""):
            digest.update(chunk)
    return digest.hexdigest()


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


def atomic_json(path, value):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    temporary = "%s.%d.tmp" % (path, os.getpid())
    with open(temporary, "w") as stream:
        json.dump(value, stream, sort_keys=True, indent=1)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


def free_bytes(path):
    probe = path
    while not os.path.exists(probe):
        probe = os.path.dirname(probe) or "/"
    usage = os.statvfs(probe)
    return usage.f_bavail * usage.f_frsize


def require_space(path, needed, reserve=2 << 30):
    """Stop before a large write if `path` cannot hold `needed` bytes plus a safety reserve."""
    available = free_bytes(path)
    if available < needed + reserve:
        raise SystemExit("Not enough space at %s: %.1f GiB available, %.1f GiB needed (plus %.1f GiB reserve)" % (
            path, available / 2**30, needed / 2**30, reserve / 2**30))
    return available


def file_kind(path):
    """'elf64x86' for a little-endian ELF64 x86-64 file, else ''. Reads at most 20 bytes."""
    try:
        with open(path, "rb") as stream:
            head = stream.read(20)
    except OSError:
        return ""
    if len(head) == 20 and head[:4] == ELF_MAGIC and head[4] == 2 and head[5] == 1 \
            and int.from_bytes(head[18:20], "little") == EM_X86_64:
        return "elf64x86"
    return ""


class Store:
    def __init__(self, root):
        self.root = os.path.abspath(str(root))
        for name in ("objects", "manifests", "results", "scan", "pins", "active", "tmp"):
            os.makedirs(os.path.join(self.root, name), exist_ok=True)

    # ---- objects -------------------------------------------------------------------------------------
    def object_path(self, digest):
        return os.path.join(self.root, "objects", digest[:2], digest)

    def has(self, digest):
        return os.path.isfile(self.object_path(digest))

    def put_file(self, path, digest=None):
        """Store the bytes of `path`; returns (sha256, newly_stored). Safe to interrupt and repeat."""
        digest = digest or sha256_file(path)
        destination = self.object_path(digest)
        if os.path.isfile(destination):
            return digest, False
        os.makedirs(os.path.dirname(destination), exist_ok=True)
        fd, temporary = tempfile.mkstemp(dir=os.path.join(self.root, "tmp"), prefix=digest[:12] + ".")
        os.close(fd)
        try:
            self._clone_or_copy(path, temporary)
            if sha256_file(temporary) != digest:  # the source changed while it was being stored
                raise SystemExit("Content changed while storing %s" % path)
            os.chmod(temporary, 0o444)
            os.replace(temporary, destination)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)
        return digest, True

    def put_bytes(self, data):
        digest = sha256_bytes(data)
        destination = self.object_path(digest)
        if not os.path.isfile(destination):
            os.makedirs(os.path.dirname(destination), exist_ok=True)
            fd, temporary = tempfile.mkstemp(dir=os.path.join(self.root, "tmp"), prefix=digest[:12] + ".")
            with os.fdopen(fd, "wb") as stream:
                stream.write(data)
            os.chmod(temporary, 0o444)
            os.replace(temporary, destination)
        return digest

    @staticmethod
    def _clone_or_copy(source, destination):
        clone = subprocess.run(["cp", "--reflink=always", "--no-preserve=mode,ownership", source, destination],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if clone.returncode != 0:
            shutil.copyfile(source, destination)

    def materialize(self, digest, destination, link=False):
        """Create `destination` with the object's bytes.

        The default is an independent file (clone or copy), writable by the caller. `link=True` hardlinks the
        immutable object and is only for files nothing will modify; the result is read-only.
        """
        source = self.object_path(digest)
        if not os.path.isfile(source):
            raise SystemExit("Object %s is not in the store" % digest)
        os.makedirs(os.path.dirname(destination) or ".", exist_ok=True)
        if os.path.lexists(destination):
            os.unlink(destination)
        if link:
            try:
                os.link(source, destination)
                return "hardlink"
            except OSError:
                pass
        temporary = destination + ".%d.part" % os.getpid()
        clone = subprocess.run(["cp", "--reflink=always", "--no-preserve=mode,ownership", source, temporary],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        method = "reflink"
        if clone.returncode != 0:
            shutil.copyfile(source, temporary)
            method = "copy"
        os.chmod(temporary, 0o644)
        os.replace(temporary, destination)
        return method

    def verify_object(self, digest):
        path = self.object_path(digest)
        return os.path.isfile(path) and sha256_file(path) == digest

    # ---- manifests and pins --------------------------------------------------------------------------
    def manifest_path(self, release):
        return os.path.join(self.root, "manifests", release + ".json")

    def save_manifest(self, manifest):
        atomic_json(self.manifest_path(manifest["release"]), manifest)

    def load_manifest(self, release):
        with open(self.manifest_path(release)) as stream:
            return json.load(stream)

    def releases(self):
        return sorted(name[:-5] for name in os.listdir(os.path.join(self.root, "manifests")) if name.endswith(".json"))

    def pin(self, name, release):
        atomic_json(os.path.join(self.root, "pins", name), {"release": release})

    def unpin(self, name):
        path = os.path.join(self.root, "pins", name)
        if os.path.exists(path):
            os.unlink(path)

    def pinned_releases(self):
        pinned = set()
        directory = os.path.join(self.root, "pins")
        for name in os.listdir(directory):
            with open(os.path.join(directory, name)) as stream:
                pinned.add(json.load(stream)["release"])
        return pinned

    # ---- results (cached transforms) -----------------------------------------------------------------
    @staticmethod
    def result_key(input_sha256, tool_hash, config):
        return sha256_bytes(canonical({"input": input_sha256, "tool": tool_hash, "config": config,
                                       "target": TARGET, "schema": SCHEMA}))

    def _result_path(self, key):
        return os.path.join(self.root, "results", key[:2], key + ".json")

    def get_result(self, key):
        path = self._result_path(key)
        if not os.path.isfile(path):
            return None
        with open(path) as stream:
            record = json.load(stream)
        output = record.get("output")
        if output and not os.path.isfile(self.object_path(output)):
            return None  # the object was lost: treat as a miss, never as a result
        return record

    def put_result(self, key, input_sha256, tool_hash, config, output_path, report):
        output = None
        if output_path is not None:
            output, _ = self.put_file(output_path)
        atomic_json(self._result_path(key), {
            "schema": SCHEMA, "input": input_sha256, "tool": tool_hash, "config": config,
            "output": output, "report": report, "created": int(time.time())})
        return output

    def results(self):
        base = os.path.join(self.root, "results")
        for folder in sorted(os.listdir(base)):
            for name in sorted(os.listdir(os.path.join(base, folder))):
                if name.endswith(".json"):
                    path = os.path.join(base, folder, name)
                    with open(path) as stream:
                        yield path, json.load(stream)

    @property
    def scan_dir(self):
        return os.path.join(self.root, "scan")

    # ---- active builds -------------------------------------------------------------------------------
    def mark_active(self, label):
        path = os.path.join(self.root, "active", "%d" % os.getpid())
        atomic_json(path, {"label": label, "started": int(time.time())})
        return path

    def active_builds(self):
        live = []
        directory = os.path.join(self.root, "active")
        for name in os.listdir(directory):
            try:
                os.kill(int(name), 0)
            except (ValueError, ProcessLookupError):
                continue
            except PermissionError:
                pass
            live.append(name)
        return live


# ---- manifests ---------------------------------------------------------------------------------------
def _xattrs(path):
    try:
        names = os.listxattr(path, follow_symlinks=False)
    except OSError:
        return {}
    values = {}
    for name in sorted(names):
        try:
            values[name] = os.getxattr(path, name, follow_symlinks=False).hex()
        except OSError:
            values[name] = None
    return values


def _walk(tree):
    for directory, names, files in os.walk(tree, followlinks=False):
        names.sort()
        for name in sorted(files) + names:
            yield os.path.join(directory, name)


def expand_apex(apex_path, scratch):
    """Extract the payload of an APEX (EROFS or ext4) into `scratch`/root; returns the root or None."""
    root = os.path.join(scratch, "root")
    os.makedirs(scratch, exist_ok=True)
    payload = os.path.join(scratch, "apex_payload.img")
    try:
        with zipfile.ZipFile(apex_path) as archive:
            if "apex_payload.img" not in archive.namelist():
                return None
            with archive.open("apex_payload.img") as source, open(payload, "wb") as target:
                shutil.copyfileobj(source, target)
    except zipfile.BadZipFile:
        return None
    with open(payload, "rb") as stream:
        stream.seek(1024)
        erofs = stream.read(4) == b"\xe2\xe1\xf5\xe0"
    os.makedirs(root, exist_ok=True)
    if erofs:
        subprocess.run(["fsck.erofs", "--extract=" + root, payload],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
    else:
        subprocess.run(["debugfs", "-R", "rdump / " + root, payload],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
    os.unlink(payload)
    return root


def _entry(path, relative, hashes, inode_hash):
    info = os.lstat(path)
    mode = stat.S_IMODE(info.st_mode)
    base = {"mode": mode, "uid": info.st_uid, "gid": info.st_gid, "xattrs": _xattrs(path)}
    if stat.S_ISLNK(info.st_mode):
        base.update(type="l", target=os.readlink(path))
    elif stat.S_ISDIR(info.st_mode):
        base.update(type="d")
    elif stat.S_ISREG(info.st_mode):
        key = (info.st_dev, info.st_ino)
        digest = inode_hash.get(key)
        if digest is None:
            digest = hashes(path)
            inode_hash[key] = digest
        base.update(type="f", size=info.st_size, sha256=digest)
        kind = file_kind(path)
        if kind:
            base["kind"] = kind
    else:
        base.update(type="o")
    return base


def build_manifest(release, trees, store=None, jobs=8, expand_apexes=True, ingest=False):
    """Describe `trees` ({label: directory}) as a manifest, optionally storing every file's bytes.

    Nested APEX payloads are expanded and listed under `<apex path>!/` so their contents take part in diffing.
    """
    started = time.time()
    entries = {}
    inode_hash = {}
    pool = concurrent.futures.ThreadPoolExecutor(max_workers=jobs)
    stored_new = [0, 0]  # objects, bytes

    def hashes(path):
        return sha256_file(path)

    def add_tree(label, tree, prefix=""):
        paths = list(_walk(tree))
        # hash regular files in parallel first, then record metadata in order
        pending = {}
        for path in paths:
            info = os.lstat(path)
            if stat.S_ISREG(info.st_mode):
                key = (info.st_dev, info.st_ino)
                if key not in pending:
                    pending[key] = pool.submit(sha256_file, path)
        for key, future in pending.items():
            inode_hash[key] = future.result()
        for path in paths:
            relative = "%s/%s%s" % (label, prefix, os.path.relpath(path, tree))
            entries[relative] = _entry(path, relative, hashes, inode_hash)
            record = entries[relative]
            if ingest and store is not None and record["type"] == "f":
                _, new = store.put_file(path, record["sha256"])
                if new:
                    stored_new[0] += 1
                    stored_new[1] += record["size"]
            if expand_apexes and record["type"] == "f" and path.endswith(".apex"):
                with tempfile.TemporaryDirectory(prefix="apexman.", dir=store.root + "/tmp" if store else None) as scratch:
                    root = expand_apex(path, scratch)
                    if root:
                        add_tree(label, root, prefix=os.path.relpath(path, tree) + "!/")

    try:
        for label, tree in sorted(trees.items()):
            entries[label + "/"] = {"type": "d", "mode": 0, "uid": 0, "gid": 0, "xattrs": {}}
            add_tree(label, str(tree))
    finally:
        pool.shutdown()
    body = {"schema": SCHEMA, "release": release, "entries": entries}
    body["manifest_sha256"] = sha256_bytes(canonical(entries))
    body["stats"] = {
        "files": sum(1 for e in entries.values() if e["type"] == "f"),
        "bytes": sum(e.get("size", 0) for e in entries.values() if e["type"] == "f"),
        "elf64x86": sum(1 for e in entries.values() if e.get("kind") == "elf64x86"),
        "distinct_contents": len({e["sha256"] for e in entries.values() if e["type"] == "f"}),
        "seconds": round(time.time() - started, 2),
        "stored_new_objects": stored_new[0], "stored_new_bytes": stored_new[1]}
    return body


def _meta(entry):
    return {k: entry.get(k) for k in ("type", "mode", "uid", "gid", "xattrs", "target")}


def diff_manifests(old, new):
    """Classify paths: unchanged, metadata_only, modified, added, removed, relocated."""
    old_entries, new_entries = old["entries"], new["entries"]
    result = {"unchanged": [], "metadata_only": [], "modified": [], "added": [], "removed": [], "relocated": []}
    for path, entry in new_entries.items():
        previous = old_entries.get(path)
        if previous is None:
            result["added"].append(path)
        elif entry["type"] != previous["type"] or entry.get("sha256") != previous.get("sha256") \
                or entry.get("target") != previous.get("target"):
            result["modified"].append(path)
        elif _meta(entry) != _meta(previous):
            result["metadata_only"].append(path)
        else:
            result["unchanged"].append(path)
    result["removed"] = [path for path in old_entries if path not in new_entries]
    # a relocation is a removed path and an added path with the same non-empty content hash
    removed_by_hash = {}
    for path in result["removed"]:
        digest = old_entries[path].get("sha256")
        if digest and old_entries[path].get("size", 0) > 0:
            removed_by_hash.setdefault(digest, []).append(path)
    moved_new, moved_old = set(), set()
    for path in result["added"]:
        digest = new_entries[path].get("sha256")
        candidates = removed_by_hash.get(digest or "", [])
        if candidates:
            base = os.path.basename(path)
            source = next((c for c in candidates if os.path.basename(c) == base), candidates[0])
            candidates.remove(source)
            result["relocated"].append({"from": source, "to": path, "sha256": digest})
            moved_new.add(path)
            moved_old.add(source)
    result["added"] = [p for p in result["added"] if p not in moved_new]
    result["removed"] = [p for p in result["removed"] if p not in moved_old]
    return result


def plan_incremental(old, new, difference, tool_hash, config, store):
    """For every x86-64 ELF in `new`, decide whether a cached recompile result already covers it.

    A file is reused when a result exists for (content hash, tool hash, target, config) -- independent of path,
    so an unchanged file, a relocated file and a duplicate all hit. Everything else must be processed.
    """
    rows = {"hit": [], "miss": []}
    changed = set(difference["modified"]) | set(difference["added"]) | {r["to"] for r in difference["relocated"]}
    for path, entry in new["entries"].items():
        if entry.get("kind") != "elf64x86":
            continue
        key = Store.result_key(entry["sha256"], tool_hash, config)
        hit = store.get_result(key) is not None
        rows["hit" if hit else "miss"].append({"path": path, "sha256": entry["sha256"],
                                              "changed_vs_previous": path in changed})
    return rows


# ---- reconstruction -----------------------------------------------------------------------------------
def restore_manifest(store, manifest, destination, label=None, apply_owner=None):
    """Rebuild the tree(s) a manifest describes from the store; returns counts. Exact metadata where permitted."""
    entries = manifest["entries"]
    created = {"files": 0, "dirs": 0, "links": 0, "skipped_nested": 0, "owner_applied": 0}
    if apply_owner is None:
        apply_owner = os.geteuid() == 0
    ordered = sorted(entries.items(), key=lambda item: (item[0].count("/"), item[0]))
    for path, entry in ordered:
        if "!/" in path:
            created["skipped_nested"] += 1  # nested APEX contents are reconstructed from the .apex itself
            continue
        if label and not path.startswith(label + "/"):
            continue
        target = os.path.join(destination, path)
        if path.endswith("/") and entry["type"] == "d":
            os.makedirs(target, exist_ok=True)
            continue
        if entry["type"] == "d":
            os.makedirs(target, exist_ok=True)
            created["dirs"] += 1
        elif entry["type"] == "l":
            os.makedirs(os.path.dirname(target), exist_ok=True)
            if os.path.lexists(target):
                os.unlink(target)
            os.symlink(entry["target"], target)
            created["links"] += 1
        elif entry["type"] == "f":
            store.materialize(entry["sha256"], target)
            created["files"] += 1
        else:
            continue
        if entry["type"] != "l":
            os.chmod(target, entry["mode"])
        if apply_owner:
            os.chown(target, entry["uid"], entry["gid"], follow_symlinks=False)
            created["owner_applied"] += 1
        for name, value in entry["xattrs"].items():
            if value is not None:
                try:
                    os.setxattr(target, name, bytes.fromhex(value), follow_symlinks=False)
                except OSError:
                    pass
    for path, entry in sorted(entries.items(), key=lambda item: -item[0].count("/")):
        if entry["type"] == "d" and "!/" not in path and not path.endswith("/") \
                and (not label or path.startswith(label + "/")):
            os.chmod(os.path.join(destination, path), entry["mode"])
    return created


# ---- storage lifecycle --------------------------------------------------------------------------------
def referenced_objects(store, current_tool=None):
    """Objects that must stay: contents of pinned manifests, and live cached results."""
    live = set()
    for release in store.pinned_releases():
        if os.path.isfile(store.manifest_path(release)):
            for entry in store.load_manifest(release)["entries"].values():
                if entry.get("sha256"):
                    live.add(entry["sha256"])
    for _, record in store.results():
        if current_tool is None or record.get("tool") == current_tool:
            live.add(record["input"]) if record.get("input") in live else None
            if record.get("output"):
                live.add(record["output"])
    return live


def gc_plan(store, current_tool=None):
    """Dry-run: which objects nothing refers to. Returns details; deletes nothing."""
    keep = referenced_objects(store, current_tool)
    active = store.active_builds()
    reclaimable, kept_bytes, total_bytes = [], 0, 0
    base = os.path.join(store.root, "objects")
    for folder in sorted(os.listdir(base)):
        for name in sorted(os.listdir(os.path.join(base, folder))):
            path = os.path.join(base, folder, name)
            size = os.stat(path).st_size
            total_bytes += size
            if name in keep:
                kept_bytes += size
            else:
                reclaimable.append((name, size))
    return {"objects_total": len(reclaimable) + sum(1 for _ in keep if store.has(_)),
            "bytes_total": total_bytes, "bytes_kept": kept_bytes,
            "reclaimable_objects": len(reclaimable), "reclaimable_bytes": sum(s for _, s in reclaimable),
            "active_builds": active, "candidates": reclaimable}


def gc_execute(store, current_tool=None):
    plan = gc_plan(store, current_tool)
    if plan["active_builds"]:
        raise SystemExit("Refusing to collect while builds are active: %s" % ", ".join(plan["active_builds"]))
    removed = 0
    for digest, _ in plan["candidates"]:
        try:
            os.unlink(store.object_path(digest))
            removed += 1
        except FileNotFoundError:
            pass
    plan["removed"] = removed
    return plan


def disk_report(store, manifests=()):
    physical = 0
    objects = 0
    base = os.path.join(store.root, "objects")
    for folder in os.listdir(base):
        for name in os.listdir(os.path.join(base, folder)):
            physical += os.stat(os.path.join(base, folder, name)).st_size
            objects += 1
    logical = sum(m["stats"]["bytes"] for m in manifests)
    return {"objects": objects, "physical_bytes": physical, "logical_bytes_all_releases": logical,
            "saved_bytes": max(0, logical - physical), "store_free_bytes": free_bytes(store.root)}


# ---- CLI ----------------------------------------------------------------------------------------------
def _parse_trees(items):
    trees = {}
    for item in items:
        label, _, path = item.partition("=")
        if not path or not os.path.isdir(path):
            raise SystemExit("--tree wants LABEL=DIRECTORY: " + item)
        trees[label] = path
    return trees


def _main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--store", default=os.environ.get("BOOT28_CAS", os.path.expanduser("~/BOOT28-work/cas")))
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("manifest", help="describe trees as a release manifest (optionally ingest bytes)")
    p.add_argument("release")
    p.add_argument("--tree", action="append", required=True, metavar="LABEL=DIR")
    p.add_argument("--ingest", action="store_true")
    p.add_argument("--jobs", type=int, default=8)
    p.add_argument("--no-apex", action="store_true")
    p = sub.add_parser("diff", help="classify the difference between two stored releases")
    p.add_argument("old")
    p.add_argument("new")
    p.add_argument("--out")
    p = sub.add_parser("restore", help="rebuild a release's trees from the store")
    p.add_argument("release")
    p.add_argument("destination")
    p.add_argument("--label")
    p = sub.add_parser("pin")
    p.add_argument("name")
    p.add_argument("release")
    p = sub.add_parser("unpin")
    p.add_argument("name")
    p = sub.add_parser("gc", help="report (default) or remove unreferenced objects")
    p.add_argument("--execute", action="store_true")
    sub.add_parser("report", help="disk usage, deduplication savings and reclaimable space")
    args = parser.parse_args(argv)
    store = Store(args.store)
    if args.command == "manifest":
        trees = _parse_trees(args.tree)
        if args.ingest:
            need = sum(os.path.getsize(os.path.join(d, f)) for t in trees.values() for d, _, fs in os.walk(t) for f in fs
                       if os.path.isfile(os.path.join(d, f)) and not os.path.islink(os.path.join(d, f)))
            require_space(store.root, need)
        manifest = build_manifest(args.release, trees, store, args.jobs, not args.no_apex, args.ingest)
        store.save_manifest(manifest)
        print(json.dumps({"release": args.release, "manifest_sha256": manifest["manifest_sha256"],
                          **manifest["stats"]}, indent=1))
    elif args.command == "diff":
        difference = diff_manifests(store.load_manifest(args.old), store.load_manifest(args.new))
        summary = {key: len(value) for key, value in difference.items()}
        print(json.dumps(summary, indent=1))
        if args.out:
            atomic_json(args.out, difference)
    elif args.command == "restore":
        manifest = store.load_manifest(args.release)
        need = manifest["stats"]["bytes"]
        require_space(args.destination, need)
        print(json.dumps(restore_manifest(store, manifest, args.destination, args.label), indent=1))
    elif args.command == "pin":
        store.pin(args.name, args.release)
    elif args.command == "unpin":
        store.unpin(args.name)
    elif args.command == "gc":
        plan = gc_execute(store) if args.execute else gc_plan(store)
        plan.pop("candidates")
        plan["mode"] = "execute" if args.execute else "dry-run"
        print(json.dumps(plan, indent=1))
    elif args.command == "report":
        manifests = [store.load_manifest(r) for r in store.releases()]
        print(json.dumps(disk_report(store, manifests), indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(_main())
