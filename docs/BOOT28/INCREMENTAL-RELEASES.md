# Incremental Ruby releases

A new Ruby build is processed by what changed in it, not from scratch. Everything is keyed by file content (SHA-256),
so a file that did not change, moved, or appears twice is processed once. The implementation is
[`scripts/boot28_cas.py`](../../scripts/boot28_cas.py) (store, manifests, diff, lifecycle) and
[`scripts/boot28_ruby_incremental.py`](../../scripts/boot28_ruby_incremental.py) (the measured comparison run).
The store holds donor content, so it lives outside Git (default `$BOOT28_CAS`, else a directory beside the checkout).

## What is stored

| Kind | Where | Meaning |
| --- | --- | --- |
| Objects | `objects/ab/<sha256>` | File contents, written once, read-only (0444), never modified in place |
| Manifests | `manifests/<release>.json` | Every path of a release with type, mode, owner, SELinux label, other xattrs, capabilities, symlink target and content hash; nested APEX payloads are listed as `<apex>!/<path>`. Content and metadata are separate, so equal bytes under different labels stay different entries |
| Results | `results/ab/<key>.json` | A cached transform (a static recompile) pointing at an object. The key is the hash of the input content, the tool hash (rewriter, stub generators, driver), the target (arch, CPU, features) and the configuration |
| Scan cache | `scan/` | Per-file BMI2/AVX2 site counts, same key without the configuration |
| Pins, active | `pins/`, `active/` | Releases that must stay reconstructible; builds that are running |

## Rules

- **Classification** is by content: *unchanged*, *metadata only*, *modified*, *added*, *removed*, *relocated* (a
  removed path and an added path with the same content).
- **Invalidation.** A cached result is reused only when input bytes, tool hash, target and configuration all match.
  Changing the rewriter, a stub rule or the target configuration changes the key, so the affected results are
  recomputed even though the upstream binary is the same. An object that has gone missing makes its result a miss.
- **Isolation.** `materialize` gives a build its own file (a copy-on-write clone where the filesystem has reflinks,
  a copy otherwise); a hardlink is only available for explicitly read-only use. Editing an assembled tree cannot reach
  a stored object. `/home` is btrfs (reflinks); `/mnt/boot28` is ext4 (hardlinks and copies only), so the store sits
  beside the build trees.
- **Reconstruction and rollback.** `restore RELEASE DIR` rebuilds a tree from the manifest and the store with the
  recorded modes, owners, labels, xattrs and links. The extracted trees do not have to be kept.
- **Interruption.** Objects and results are written to a temporary name and renamed, so an interrupted run leaves no
  partial entry and a repeated run continues.
- **Lifecycle.** `gc` is a dry run unless `--execute` is given; it only ever removes unreferenced store objects, keeps
  everything referenced by a pinned release or a current result, and refuses while a build is active. Source trees,
  recovery images and candidates are never touched. `report` shows physical use, logical use across releases,
  deduplication savings and free space; extraction and ingest check free space first.
- **Not skipped.** The whole-image link check always runs on the finished trees, whatever the cache says.

## Commands

```bash
python3 scripts/boot28_cas.py manifest RELEASE --tree system=DIR --tree vendor=DIR --ingest
python3 scripts/boot28_cas.py diff OLD NEW
python3 scripts/boot28_cas.py restore RELEASE DESTINATION
python3 scripts/boot28_cas.py pin NAME RELEASE
python3 scripts/boot28_cas.py gc            # dry run; add --execute to remove unreferenced objects
python3 scripts/boot28_cas.py report
python3 scripts/boot28_ruby_incremental.py run --old OLD --new NEW \
    --tree-old system=DIR ... --tree-new system=DIR ... --out report.json
```

The candidate builders take `--cas-root` (or `$BOOT28_CAS`) and then reuse recompile results across builds and releases.
