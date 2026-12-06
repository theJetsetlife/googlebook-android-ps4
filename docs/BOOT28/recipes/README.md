# Candidate recipes

Each JSON file here describes one development candidate completely: every input
by path and SHA-256, the partition changes, and the expected hash of each
produced image. `scripts/build-boot28-candidate.py` turns a recipe into the
candidate and stops at the first input or output that does not match.

```sh
export BOOT28_BUILD_ROOT=/path/to/build/drive        # holds candidates/, inputs/, tools/
export BOOT28_AVB_KEY=/path/to/local/avb-rsa4096.pem # development key, never committed
export BOOT28_ADB_PUBLIC_KEY=~/.android/adbkey.pub   # optional, for the probe step
export BOOT28_APEX_KEY_DIR=/path/to/local/apex-keys  # recipes with an apexes section

# Validate the recipe itself (no private inputs needed; CI runs this).
python3 scripts/build-boot28-candidate.py --check --recipe docs/BOOT28/recipes/candidate024.json

# Show every command after verifying all input hashes.
python3 scripts/build-boot28-candidate.py --recipe docs/BOOT28/recipes/candidate024.json \
    --work "$BOOT28_BUILD_ROOT/candidates/candidate024-rebuild" --dry-run

# Build, then boot it under the strict Jaguar QEMU profile.
python3 scripts/build-boot28-candidate.py --recipe docs/BOOT28/recipes/candidate024.json \
    --work "$BOOT28_BUILD_ROOT/candidates/candidate024-rebuild" \
    --steps system,gbvendor,vbmeta,assemble,probe
```

Steps that must preserve Android ownership and SELinux labels run under
`fakeroot` when the script is not root. The Ruby images come from the private
release bundle named in `ruby_bundle`; their hashes match that bundle's lock file.

## Repacked APEXes

A recipe's `apexes` section replaces files inside uncompressed APEXes, for
example Ruby BoringSSL copies built for a newer CPU baseline.
`scripts/build-boot28-apex-candidate.py` extracts the EROFS payload with its
ownership, modes and SELinux labels, swaps only existing regular files,
rebuilds it with the source UUID, re-adds the AVB hashtree footer with the
source salt and `apex.key` property, and signs the container with `signapk`
(4 KiB alignment). The payload keys and container key are development keys, so
a repacked APEX is never the Google-signed original. The system step installs
it through a `system/apex/<file>` replacement that names `apex:<file>`.

## QEMU-only variants

`candidate024q-virgl.json` (`"qemu_only": true`) swaps the GBVENDOR graphics set
for a Mesa build that adds the Gallium `virgl` driver, so SurfaceFlinger renders
through `virtio-gpu-gl` on the host GPU instead of `softpipe`. It is a
diagnostic for the QEMU environment and must never be installed on a PS4.

## Inputs that are themselves derived

A recipe may start from an earlier candidate's image instead of the original
Ruby partition. `candidate024.json` uses the Candidate 022 system image and the
Candidate 023 disk as bases; how those were made is recorded in their reports.
Replacing these derived bases with a full chain from the Ruby release is open
work.

## Results

| Recipe | Rebuilt | system | GBVENDOR | vbmeta | disk |
| --- | --- | --- | --- | --- | --- |
| `candidate024.json` | 2026-12-06 | reproduced | reproduced | reproduced | reproduced (`269b018b…`) |
