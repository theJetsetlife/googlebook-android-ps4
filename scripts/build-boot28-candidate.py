#!/usr/bin/env python3
"""Rebuild a BOOT28 development candidate from a checked-in recipe.

A recipe (docs/BOOT28/recipes/*.json) names every input by path and SHA-256 and
lists the partition changes that make the candidate. This driver verifies all
inputs first, then runs the existing single-purpose tools in order:

    system    scripts/build-runtime-system-candidate.py
    gbvendor  scripts/build-ruby-vendor-candidate.py
    vbmeta    scripts/build-boot28-dev-vbmeta.py
    assemble  scripts/assemble-boot28-development-image.py
    probe     scripts/run-boot28-qemu-probe.py   (optional, --steps probe)

After each step the produced image is hashed and compared with the recipe's
expected value, so a rebuild either reproduces the recorded candidate byte for
byte or stops at the first divergence.

Recipe paths may use ${BUILD_ROOT} (env BOOT28_BUILD_ROOT), ${RUBY_BUNDLE}
(env BOOT28_RUBY_BUNDLE, default ${BUILD_ROOT}/cleanroom-bundles/<bundle>) and
${REPO} (this checkout). The development AVB private key is taken from env
BOOT28_AVB_KEY and is never copied, printed or written to any output.

Nothing here writes to a block device. Outputs go to a new work directory.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys

REPO = Path(__file__).resolve().parents[1]
STEPS = ("system", "gbvendor", "vbmeta", "assemble", "probe")
DEFAULT_STEPS = ("system", "gbvendor", "vbmeta", "assemble")
UNCHANGED_PARTITIONS = ("boot", "init_boot", "product", "pvmfw", "system_dlkm",
                        "system_ext", "vendor_boot", "vendor_dlkm")


class RecipeError(Exception):
    pass


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(16 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


class HashCache:
    """SHA-256 cache keyed by (path, size, mtime) so large inputs hash once."""

    def __init__(self, path: Path):
        self.path = path
        self.data = json.loads(path.read_text()) if path.exists() else {}

    def get(self, file: Path) -> str:
        stat = file.stat()
        key = f"{file.resolve()}|{stat.st_size}|{stat.st_mtime_ns}"
        if key not in self.data:
            print(f"  hashing {file.name} ({stat.st_size / 2**30:.1f} GiB)", flush=True)
            self.data[key] = sha256_file(file)
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(self.data, indent=1, sort_keys=True) + "\n")
        return self.data[key]


def expand(value: str, variables: dict[str, str]) -> str:
    for name, replacement in variables.items():
        value = value.replace("${" + name + "}", replacement)
    if "${" in value:
        raise RecipeError(f"unresolved variable in {value!r}")
    return value


def load_recipe(path: Path) -> dict:
    recipe = json.loads(path.read_text())
    for key in ("name", "inputs", "system", "gbvendor", "vbmeta", "assemble", "expected"):
        if key not in recipe:
            raise RecipeError(f"recipe is missing '{key}'")
    for name, entry in recipe["inputs"].items():
        if "path" not in entry or "sha256" not in entry:
            raise RecipeError(f"input '{name}' needs both path and sha256")
    for partition in UNCHANGED_PARTITIONS:
        if partition not in recipe["vbmeta"]["unchanged"]:
            raise RecipeError(f"vbmeta.unchanged lacks '{partition}'")
    return recipe


def resolve_ref(ref: str, inputs: dict[str, Path]) -> Path:
    """'input:<name>' names a hashed input; 'repo:<path>' a file in this checkout."""
    kind, _, name = ref.partition(":")
    if kind == "input":
        if name not in inputs:
            raise RecipeError(f"unknown input '{name}'")
        return inputs[name]
    if kind == "repo":
        path = (REPO / name).resolve()
        if REPO not in path.parents or not path.is_file():
            raise RecipeError(f"repository file not found: {name}")
        return path
    raise RecipeError(f"reference must start with input: or repo:, got {ref!r}")


def build_variables(recipe: dict) -> dict[str, str]:
    build_root = os.environ.get("BOOT28_BUILD_ROOT")
    if not build_root:
        raise RecipeError("set BOOT28_BUILD_ROOT to the build drive root")
    bundle = os.environ.get("BOOT28_RUBY_BUNDLE",
                            f"{build_root}/cleanroom-bundles/{recipe.get('ruby_bundle', '')}")
    return {"BUILD_ROOT": build_root, "RUBY_BUNDLE": bundle, "REPO": str(REPO)}


def verify_inputs(recipe: dict, variables: dict[str, str], cache: HashCache) -> dict[str, Path]:
    resolved: dict[str, Path] = {}
    problems = []
    for name, entry in sorted(recipe["inputs"].items()):
        path = Path(expand(entry["path"], variables))
        if not path.is_file():
            problems.append(f"{name}: missing {path}")
            continue
        actual = cache.get(path)
        if actual != entry["sha256"]:
            problems.append(f"{name}: sha256 {actual} != recipe {entry['sha256']}")
            continue
        resolved[name] = path
    if problems:
        raise RecipeError("input verification failed:\n  " + "\n  ".join(problems))
    return resolved


def avb_key() -> Path:
    key = os.environ.get("BOOT28_AVB_KEY")
    if not key or not Path(key).is_file():
        raise RecipeError("set BOOT28_AVB_KEY to the local development AVB private key")
    return Path(key)


def step_commands(step: str, recipe: dict, inputs: dict[str, Path], work: Path,
                  tools: dict[str, str]) -> list[str]:
    py = sys.executable
    scripts = REPO / "scripts"
    if step == "system":
        spec = recipe["system"]
        cmd = [py, str(scripts / "build-runtime-system-candidate.py"),
               "--system-partition", str(resolve_ref(spec["source"], inputs))]
        for target, ref in sorted(spec.get("replace", {}).items()):
            cmd += ["--replace-file", f"{target}={resolve_ref(ref, inputs)}"]
        cmd += ["--output", str(work / "system"), "--avbtool", tools["avbtool"],
                "--fec", str(resolve_ref(recipe["tools"]["fec"], inputs))]
        return fakeroot(cmd)
    if step == "gbvendor":
        spec = recipe["gbvendor"]
        cmd = [py, str(scripts / "build-ruby-vendor-candidate.py"),
               "--source-gbvendor-image", str(resolve_ref(spec["source"], inputs))]
        for target, ref in sorted(spec.get("replace", {}).items()):
            cmd += ["--replacement", f"{target}={resolve_ref(ref, inputs)}"]
        cmd += ["--avbtool", tools["avbtool"], "--fsck-erofs", tools["fsck.erofs"],
                "--mkfs-erofs", tools["mkfs.erofs"], "--output", str(work / "gbvendor")]
        return fakeroot(cmd)
    if step == "vbmeta":
        spec = recipe["vbmeta"]
        cmd = [py, str(scripts / "build-boot28-dev-vbmeta.py"),
               "--original-vbmeta", str(resolve_ref(spec["original"], inputs)),
               "--system-image", str(work / "system/system-a-avb.img"),
               "--vendor-image", str(resolve_ref(spec["vendor"], inputs))]
        for partition, ref in sorted(spec["unchanged"].items()):
            cmd += ["--unchanged-image", f"{partition}={resolve_ref(ref, inputs)}"]
        cmd += ["--avbtool", tools["avbtool"], "--key", str(avb_key()),
                "--output", str(work / "vbmeta")]
        return cmd
    if step == "assemble":
        spec = recipe["assemble"]
        cmd = [py, str(scripts / "assemble-boot28-development-image.py"),
               "--source-image", str(resolve_ref(spec["source_image"], inputs)),
               "--system-image", str(work / "system/system-a-avb.img"),
               "--vendor-image", str(resolve_ref(recipe["vbmeta"]["vendor"], inputs)),
               "--gbvendor-erofs-image", str(work / "gbvendor/vendor.erofs"),
               "--vbmeta-image", str(work / "vbmeta/vbmeta-a-development.img")]
        for partition, ref in sorted(recipe["vbmeta"]["unchanged"].items()):
            cmd += ["--unchanged-image", f"{partition}={resolve_ref(ref, inputs)}"]
        cmd += ["--avb-key", str(avb_key()), "--avbtool", tools["avbtool"],
                "--lpdump", tools["lpdump"], "--lpunpack", tools["lpunpack"],
                "--output", str(work / "assembled")]
        return cmd
    if step == "probe":
        spec = recipe.get("probe")
        if not spec:
            raise RecipeError("recipe has no probe section")
        qemu_dir = resolve_ref(spec["qemu_binary"], inputs).parent
        cmd = [py, str(scripts / "run-boot28-qemu-probe.py"),
               "--candidate", str(work / "assembled"),
               "--kernel", str(resolve_ref(spec["kernel"], inputs)),
               "--initramfs", str(resolve_ref(spec["initramfs"], inputs)),
               "--bootargs", str(resolve_ref(spec["bootargs"], inputs)),
               "--avbtool", tools["avbtool"], "--profile", spec.get("profile", "strict-jaguar-tcg"),
               "--timeout", str(spec.get("timeout_s", 1800)),
               "--qemu-binary", str(resolve_ref(spec["qemu_binary"], inputs)),
               "--qemu-module-dir", str(qemu_dir), "--output", str(work / "probe")]
        cmd += spec.get("flags", [])
        if spec.get("adb_public_key_env"):
            key = os.environ.get(spec["adb_public_key_env"])
            if key:
                cmd += ["--adb-public-key", key]
        return cmd
    raise RecipeError(f"unknown step {step}")


def fakeroot(cmd: list[str]) -> list[str]:
    if os.geteuid() == 0:
        return cmd
    if not shutil.which("fakeroot"):
        raise RecipeError("metadata-preserving steps need root or fakeroot")
    return ["fakeroot"] + cmd + ["--allow-fakeroot"]


def check_recipe(recipe: dict) -> None:
    """Every reference resolves: input: names exist, repo: files are tracked here."""
    refs = [recipe["system"]["source"], recipe["gbvendor"]["source"],
            recipe["vbmeta"]["original"], recipe["vbmeta"]["vendor"],
            recipe["assemble"]["source_image"], recipe["tools"]["fec"]]
    refs += list(recipe["system"].get("replace", {}).values())
    refs += list(recipe["gbvendor"].get("replace", {}).values())
    refs += list(recipe["vbmeta"]["unchanged"].values())
    probe = recipe.get("probe") or {}
    refs += [probe[k] for k in ("qemu_binary", "kernel", "initramfs", "bootargs") if k in probe]
    placeholders = {name: Path("/") for name in recipe["inputs"]}
    for ref in refs:
        resolve_ref(ref, placeholders)
    for name, entry in recipe["inputs"].items():
        digest = entry["sha256"]
        if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
            raise RecipeError(f"input '{name}' has a malformed sha256")
        if not entry["path"].startswith(("${BUILD_ROOT}/", "${RUBY_BUNDLE}/", "${REPO}/")):
            raise RecipeError(f"input '{name}' path must start with a recipe variable")
    for step in STEP_OUTPUT:
        if step not in recipe["expected"]:
            raise RecipeError(f"expected hash for step '{step}' is missing")


STEP_OUTPUT = {
    "system": "system/system-a-avb.img",
    "gbvendor": "gbvendor/vendor.erofs",
    "vbmeta": "vbmeta/vbmeta-a-development.img",
    "assemble": "assembled/BOOT28-development.raw",
}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--recipe", type=Path, required=True)
    parser.add_argument("--check", action="store_true",
                        help="validate recipe structure and repository references only "
                             "(no private inputs needed; used by CI)")
    parser.add_argument("--work", type=Path,
                        help="new output directory; existing step outputs are not overwritten")
    parser.add_argument("--steps", default=",".join(DEFAULT_STEPS),
                        help=f"comma-separated subset of {','.join(STEPS)}")
    parser.add_argument("--dry-run", action="store_true",
                        help="verify inputs and print commands without running them")
    parser.add_argument("--skip-input-verification", action="store_true",
                        help="resolve paths without hashing; dry runs only")
    args = parser.parse_args()

    if args.check:
        try:
            check_recipe(load_recipe(args.recipe))
        except (RecipeError, KeyError) as error:
            print(f"error: {args.recipe}: {error}", file=sys.stderr)
            return 1
        print(f"{args.recipe}: recipe is well formed")
        return 0
    if args.work is None:
        parser.error("--work is required unless --check is given")

    steps = [s for s in args.steps.split(",") if s]
    unknown = [s for s in steps if s not in STEPS]
    if unknown:
        parser.error(f"unknown steps: {unknown}")
    if args.skip_input_verification and not args.dry_run:
        parser.error("--skip-input-verification is only allowed with --dry-run")

    try:
        recipe = load_recipe(args.recipe)
        variables = build_variables(recipe)
        tools = {name: shutil.which(name) or name for name in
                 ("avbtool", "fsck.erofs", "mkfs.erofs", "lpdump", "lpunpack")}
        cache = HashCache(args.work / ".input-hashes.json")
        if args.skip_input_verification:
            inputs = {n: Path(expand(e["path"], variables)) for n, e in recipe["inputs"].items()}
        else:
            print(f"Verifying {len(recipe['inputs'])} inputs for {recipe['name']}", flush=True)
            inputs = verify_inputs(recipe, variables, cache)

        results: dict[str, dict] = {}
        for step in steps:
            cmd = step_commands(step, recipe, inputs, args.work, tools)
            printable = " ".join(shlex.quote(part) for part in cmd)
            print(f"\n== {step}\n{printable}", flush=True)
            if args.dry_run:
                continue
            output_dir = args.work / STEP_OUTPUT.get(step, step).split("/")[0]
            if output_dir.exists():
                raise RecipeError(f"{output_dir} exists; use a new --work directory")
            args.work.mkdir(parents=True, exist_ok=True)
            log = args.work / f"{step}.log"
            with log.open("w") as handle:
                code = subprocess.run(cmd, stdout=handle, stderr=subprocess.STDOUT,
                                      cwd=REPO).returncode
            if code != 0:
                raise RecipeError(f"step {step} exited {code}; see {log}")
            if step in STEP_OUTPUT:
                produced = sha256_file(args.work / STEP_OUTPUT[step])
                expected = recipe["expected"].get(step)
                results[step] = {"sha256": produced, "expected": expected,
                                 "reproduced": produced == expected if expected else None}
                status = ("reproduced" if produced == expected else
                          "DIVERGED" if expected else "no expectation recorded")
                print(f"   {STEP_OUTPUT[step]} {produced} ({status})", flush=True)
                if expected and produced != expected:
                    raise RecipeError(f"{step} output diverged from the recipe: "
                                      f"{produced} != {expected}")
        if not args.dry_run:
            (args.work / "recipe-result.json").write_text(json.dumps(
                {"recipe": recipe["name"], "steps": results}, indent=2) + "\n")
    except RecipeError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
