#!/usr/bin/env python3
"""Incremental processing of a donor (Ruby) release against a previous one, with a measured report.

  boot28_ruby_incremental.py run --old NAME --new NAME --tree-old LABEL=DIR ... --tree-new LABEL=DIR ... --out REPORT

For each release it (1) writes a SHA-256 manifest of every file, nested APEX contents included, and stores the
bytes once in the content-addressed store; (2) classifies the new release against the old one by content;
(3) scans and statically recompiles the x86-64 binaries, taking every result from the store when the same bytes
were already processed with the same tools and target. Only new or modified binaries, and binaries whose cached
result was invalidated by a tool or configuration change, are processed. The whole-image dynamic link check is not
skipped; it is run on the finished trees (see boot28_image_link_check.py).

Nothing is deleted: scratch outputs created here are the only files removed, and every source tree stays.
"""
import argparse
import json
import os
import shutil
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import boot28_cas as cas  # noqa: E402
import boot28_static_recompile as recompile  # noqa: E402


def _trees(items):
    trees = {}
    for item in items:
        label, _, path = item.partition("=")
        if not path or not os.path.isdir(path):
            raise SystemExit("expected LABEL=DIRECTORY: " + item)
        trees[label] = path
    return trees


def process_release(store, manifest, trees, jobs, scratch):
    """Scan and recompile the ELFs of one release through the store. Returns measurements."""
    tools = recompile.tool_hash()
    result = {"elf64x86": 0, "scan_hits": 0, "scan_misses": 0, "with_sites": 0, "rewrite_hits": 0,
              "rewrite_misses": 0, "scan_seconds": 0.0, "rewrite_seconds": 0.0, "sites_found": 0,
              "left_for_emulator": 0, "remaining_bmi2": 0, "output_sha256": {}, "freestanding_images": [],
              "integrity_checked_modules": []}
    by_label = {}
    for path, entry in manifest["entries"].items():
        if entry.get("kind") == "elf64x86" and "!/" not in path:  # nested APEX binaries are reported, not rewritten
            label, _, relative = path.partition("/")
            by_label.setdefault(label, []).append((relative, entry["sha256"]))
    for label, items in sorted(by_label.items()):
        standalone = [r for r, _ in items if recompile.is_freestanding_image(os.path.join(trees[label], r))]
        result["freestanding_images"] += ["%s/%s" % (label, r) for r in standalone]
        checked = [r for r, _ in items if recompile.has_integrity_self_check(os.path.join(trees[label], r))]
        result["integrity_checked_modules"] += ["%s/%s" % (label, r) for r in checked]
        items = [(r, d) for r, d in items if r not in standalone and r not in checked]
        result["elf64x86"] += len(items)
        for _, digest in items:
            hit = os.path.isfile(os.path.join(store.scan_dir, "%s.%s.json" % (digest, tools[:16])))
            result["scan_hits" if hit else "scan_misses"] += 1
        started = time.time()
        found = recompile.find_targets(trees[label], jobs, store.scan_dir, relative=[r for r, _ in items])
        result["scan_seconds"] += time.time() - started
        result["with_sites"] += len(found)
        work = os.path.join(scratch, label)
        os.makedirs(work, exist_ok=True)
        pending = [(os.path.join(trees[label], name), os.path.join(work, recompile.scratch_name(name)),
                    os.path.join(work, recompile.scratch_name(name) + ".json")) for name in sorted(found)]
        started = time.time()
        done = recompile.rewrite_many(pending, jobs, store)
        result["rewrite_seconds"] += time.time() - started
        result["rewrite_hits"] += recompile.LAST_STATS.get("cache_hits", 0)
        result["rewrite_misses"] += recompile.LAST_STATS.get("cache_misses", 0)
        for source, record in done.items():
            relative = os.path.relpath(source, trees[label])
            result["output_sha256"]["%s/%s" % (label, relative)] = record["output_sha256"]
            entry = recompile.ledger_entry(relative, record, "rewritten")
            result["sites_found"] += entry.get("sites_found", 0)
            result["left_for_emulator"] += entry.get("left_for_emulator", 0)
            result["remaining_bmi2"] += entry.get("remaining_bmi2", 0)
        shutil.rmtree(work, ignore_errors=True)  # the outputs live in the store now
    for key in ("scan_seconds", "rewrite_seconds"):
        result[key] = round(result[key], 2)
    return result


def verify_sample(store, manifest, trees, samples, scratch):
    """Rewrite `samples` files with no store and compare each result with the stored one (content equivalence)."""
    tools = recompile.tool_hash()
    mismatches, checked = [], 0
    candidates = [(p, e) for p, e in sorted(manifest["entries"].items())
                  if e.get("kind") == "elf64x86" and "!/" not in p]
    step = max(1, len(candidates) // max(1, samples))
    for path, entry in candidates[::step][:samples]:
        label, _, relative = path.partition("/")
        key = cas.Store.result_key(entry["sha256"], tools, recompile.CONFIG)
        cached = store.get_result(key)
        if not cached or not cached.get("output"):
            continue
        out = os.path.join(scratch, "verify", "%d.so" % checked)
        os.makedirs(os.path.dirname(out), exist_ok=True)
        recompile.rewrite_many([(os.path.join(trees[label], relative), out, out + ".json")], 1, None)
        checked += 1
        if cas.sha256_file(out) != cached["output"]:
            mismatches.append(path)
    shutil.rmtree(os.path.join(scratch, "verify"), ignore_errors=True)
    return {"checked": checked, "mismatches": mismatches}


def run(args):
    store = cas.Store(args.store)
    store.mark_active("ruby-incremental")
    old_trees, new_trees = _trees(args.tree_old), _trees(args.tree_new)
    for trees in (old_trees, new_trees):
        need = sum(os.path.getsize(os.path.join(d, f)) for t in trees.values() for d, _, fs in os.walk(t) for f in fs
                   if os.path.isfile(os.path.join(d, f)) and not os.path.islink(os.path.join(d, f)))
        cas.require_space(store.root, need // 2)
    scratch = os.path.join(store.root, "tmp", "incremental-%d" % os.getpid())
    os.makedirs(scratch, exist_ok=True)
    report = {"old": args.old, "new": args.new, "tool_hash": recompile.tool_hash()}
    manifests = {}
    for name, trees in ((args.old, old_trees), (args.new, new_trees)):
        started = time.time()
        manifest = cas.build_manifest(name, trees, store, args.jobs, True, True)
        store.save_manifest(manifest)
        store.pin(name, name)
        manifests[name] = manifest
        report["manifest_" + name] = {**manifest["stats"], "manifest_sha256": manifest["manifest_sha256"],
                                      "wall_seconds": round(time.time() - started, 2)}
    difference = cas.diff_manifests(manifests[args.old], manifests[args.new])
    files = lambda names: sum(1 for p in names if (manifests[args.new]["entries"].get(p)
                                                  or manifests[args.old]["entries"][p])["type"] == "f")
    report["classification"] = {
        "unchanged": files(difference["unchanged"]), "metadata_only": files(difference["metadata_only"]),
        "modified": files(difference["modified"]), "added": files(difference["added"]),
        "removed": files(difference["removed"]), "relocated": len(difference["relocated"])}
    report["classification"]["total_files_new"] = manifests[args.new]["stats"]["files"]
    plan = cas.plan_incremental(manifests[args.old], manifests[args.new], difference, recompile.tool_hash(),
                                recompile.CONFIG, store)
    report["plan_before_new_release_processing"] = {"elf_cache_hits": len(plan["hit"]),
                                                    "elf_cache_misses": len(plan["miss"])}
    report["old_release_cold"] = process_release(store, manifests[args.old], old_trees, args.jobs, scratch)
    report["new_release_incremental"] = process_release(store, manifests[args.new], new_trees, args.jobs, scratch)
    report["old_release_repeat_identical_input"] = process_release(store, manifests[args.old], old_trees,
                                                                   args.jobs, scratch)
    for key in ("old_release_cold", "new_release_incremental", "old_release_repeat_identical_input"):
        report[key].pop("output_sha256", None)
    report["equivalence_sample"] = verify_sample(store, manifests[args.new], new_trees, args.sample, scratch)
    report["storage"] = cas.disk_report(store, list(manifests.values()))
    report["storage"]["gc_dry_run_reclaimable_bytes"] = cas.gc_plan(store, recompile.tool_hash())["reclaimable_bytes"]
    shutil.rmtree(scratch, ignore_errors=True)
    try:
        os.unlink(os.path.join(store.root, "active", str(os.getpid())))
    except FileNotFoundError:
        pass
    if args.out:
        cas.atomic_json(args.out, report)
    print(json.dumps(report, indent=1))
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--store", default=os.environ.get("BOOT28_CAS", os.path.expanduser("~/BOOT28-work/cas")))
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("run")
    p.add_argument("--old", required=True)
    p.add_argument("--new", required=True)
    p.add_argument("--tree-old", action="append", required=True, metavar="LABEL=DIR")
    p.add_argument("--tree-new", action="append", required=True, metavar="LABEL=DIR")
    p.add_argument("--jobs", type=int, default=6)
    p.add_argument("--sample", type=int, default=12)
    p.add_argument("--out")
    args = parser.parse_args(argv)
    return run(args)


if __name__ == "__main__":
    sys.exit(main())
