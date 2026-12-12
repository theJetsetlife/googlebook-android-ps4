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

## Measured: Ruby 16452207 to 17068098

Both official recovery images were extracted (system, vendor, product and system_ext, nested APEX payloads
included in the manifests) and run through `scripts/boot28_ruby_incremental.py` with six jobs.

| | 16452207 | 17068098 |
|---|---|---|
| Files in the manifest | 6,563 | 6,573 |
| Distinct contents | 5,986 | 5,996 |
| x86-64 ELF entries (nested APEX included) | 2,521 | 2,523 |
| Manifest SHA-256 | `8a39f7ff…` | `afe12f4c…` |

File classification, new release against old: 5,771 unchanged, 713 modified, 24 relocated, 65 added,
55 removed, 0 metadata-only.

| Run | Binaries | With sites | Scan hits / misses | Rewrite hits / misses | Scan s | Rewrite s |
|---|---|---|---|---|---|---|
| 16452207, empty cache | 1,850 | 1,015 | 25 / 1,825 | 5 / 1,010 | 103.1 | 224.7 |
| 17068098, incremental | 1,851 | 1,014 | 1,666 / 185 | 931 / 83 | 25.2 | 68.2 |
| 16452207 again, identical input | 1,850 | 1,015 | 1,850 / 0 | 1,015 / 0 | 0.4 | 4.1 |

- Identical input needs zero recompilation; the repeat run spends its time only materialising cached outputs.
- The new release recompiles 83 binaries instead of 1,014: the static recompile step drops from about
  5.5 minutes to about 1.5 minutes.
- A recompiler change invalidates every result: the empty-cache row above was produced right after the
  rewriter changed, although the cache held results from the previous rewriter.
- Cached outputs were checked against a fresh rewrite of a sample of binaries with no store: 0 mismatches.
- Sites: 853,128 in the old release, 855,761 in the new; after rewriting 23,900 and 23,895 are left for the
  kernel emulator (97.2%), and no BMI2 instruction remains.
- Store: 8,230 objects, 13.0 GB physical for 14.1 GB of logical content across both releases (1.02 GB saved);
  a dry-run garbage collection finds 0.66 GB reclaimable (results of the earlier rewriter).

Two files are not recompile targets: `system_ext/etc/vm/trusty_vm/desktop_trusty_signed.elf` and
`desktop_trusty_ext_boot_signed.elf`. They are signed freestanding images for a protected VM (no interpreter,
no dynamic section, no note, no TLS); Linux never runs them as processes, and rewriting them would only break
their signatures. `boot28_static_recompile.is_freestanding_image` identifies them and the reports list them.
A static Android executable such as `snapuserd` keeps its Android ident note and is recompiled.

BoringSSL FIPS modules are not recompile targets either: `system/lib64/libcrypto.so` and
`vendor/lib64/libcrypto.so` define `BORINGSSL_integrity_test` and hash their own code in the power-on self
test. A rewritten byte makes `boringssl_self_test` abort with "FIPS integrity test failed", and init then reboots
the device (`reboot_on_failure`). The PS4 hardware boot of the first G01 image for 17068098 stopped there.
`boot28_static_recompile.has_integrity_self_check` identifies these modules, `rewrite_many` refuses them, and the
ledgers list them as `unmodified_integrity_modules`; the G01 gate fails if one of them appears as rewritten. They
choose their AVX2 and BMI2 code at run time from CPUID, so on Jaguar those paths are not taken. The embedded hash is
never recomputed: a modified module that passes its own integrity test would be a falsified self check.
