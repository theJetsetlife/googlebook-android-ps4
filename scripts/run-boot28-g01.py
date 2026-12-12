
import argparse
import hashlib
import json
import os
import re
import runpy
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

from boot28_eng_provenance import EngEvidence, sha256
from boot28_eng_apex_signing import archive_path, verify_signed_apexes
from boot28_eng_build_inventory import verify_all_host_tools

REPO = Path(__file__).resolve().parents[1]
ROOT = Path("/mnt/boot28/cleanroom/android17-full")
OUT = Path("/mnt/boot28/eng-out")
# The Ruby source partitions; BOOT28_G01_SOURCE_INPUTS selects another release's manifest (for example the
# one written by scripts/boot28-g01-source-inputs.py for a newer Ruby build).
SOURCE = Path(os.environ.get("BOOT28_G01_SOURCE_INPUTS", "/mnt/boot28/g01-source-inputs/source-inputs.json"))
KEYS = Path.home() / ".local/share/boot28-signing/engineering-v1"
LOCK = REPO / "docs/BOOT28/source-inputs.sha256"
EXPLICIT_SOURCE_INPUTS = {
    # This fstab is copied directly into the generated vendor ramdisk, but its
    # name does not have one of the source suffixes handled by the inventory
    # below.
    "device/sony/ps4/fstab/fstab.android-desktop",
}
POLICY = REPO / "docs/BOOT28/eng-component-policy.json"


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def run(command, cwd=REPO, capture=False):
    result = subprocess.run(
        list(map(str, command)),
        cwd=cwd,
        check=True,
        stdout=subprocess.PIPE if capture else None,
        text=True,
    )

    return result.stdout if capture else None


def canonical_file(path):
    path = Path(path).expanduser().absolute()

    require(
        path.is_file()
        and not path.is_symlink()
        and path.resolve() == path,
        "Invalid regular file: " + str(path),
    )

    return path


def verify_sources():
    manifest = json.loads(SOURCE.read_text())
    raw = canonical_file(manifest["source_raw"])

    require(
        raw.stat().st_size == manifest["source_size"],
        "Original raw image size changed",
    )

    for name, record in sorted(manifest["partitions"].items()):
        path = canonical_file(record["path"])

        require(
            path.stat().st_size == record["size"],
            "Source partition size changed: " + name,
        )

        require(
            sha256(path) == record["sha256"],
            "Source partition hash changed: " + name,
        )

    print("PASS: All twelve source partition hashes", flush=True)

    return manifest


def verify_product():
    original = REPO / "device/sony/ps4"
    staged = ROOT / "device/sony/ps4"

    for name in (
        "AndroidProducts.mk",
        "BoardConfig.mk",
        "device.mk",
        "gb01_ps4.mk",
        "ramdisk/boot28-debug-enable",
    ):
        canonical_file(staged / name)
        canonical_file(original / name)

    records = {}

    for path in sorted(staged.rglob("*")):
        require(
            not path.is_symlink(),
            "Unexpected staged product symlink: " + str(path),
        )

        if path.is_dir():
            continue

        relative = path.relative_to(staged).as_posix()

        if relative == "adb_keys":
            expected = canonical_file(
                Path.home() / ".android/adbkey.pub"
            )

            require(
                path.read_bytes().strip()
                == expected.read_bytes().strip(),
                "Staged ADB public key mismatch",
            )
        else:
            expected = canonical_file(original / relative)

            require(
                sha256(path) == sha256(expected),
                "Staged product source mismatch: " + relative,
            )

        records[relative] = sha256(path)

    print("PASS: Staged PS4 product files:", len(records))

    return records


def verify_parity(directory):
    resolved = directory / "resolved-manifest.xml"
    status = directory / "repo-status.txt"

    run(
        ["repo", "manifest", "-r", "-o", resolved],
        cwd=ROOT,
    )

    status.write_text(
        run(["repo", "status"], cwd=ROOT, capture=True)
    )

    run([
        sys.executable,
        REPO / "scripts/report-boot28-source-parity.py",
        "--aosp-root", ROOT,
        "--resolved-manifest", resolved,
        "--repo-status", status,
        "--output", directory / "source-parity.json",
    ])

    print("PASS: Exact cleanroom source parity")


def verify_mesa():
    # The PS4 GPU driver libraries are pinned binaries staged outside the device tree.
    run([
        sys.executable,
        REPO / "scripts/stage-boot28-mesa-prebuilts.py",
        "check", "--aosp", ROOT,
    ])


def lock_contents():
    paths = set()

    for line in LOCK.read_text().splitlines():
        if not line.strip():
            continue

        match = re.fullmatch(
            r"[0-9a-f]{64} [ *](.+)", line
        )

        require(
            match is not None,
            "Malformed existing source lock",
        )

        paths.add(match.group(1))

    inventory = run([
        "git", "ls-files",
        "--cached", "--others", "--exclude-standard",
        "--", "scripts", "tests", "patches/aosp17",
        "device/sony/ps4",
        "mesa/26.3.1",
    ], capture=True)

    for name in inventory.splitlines():
        path = Path(name)

        if path.suffix in (
            ".py", ".sh", ".patch", ".mk", ".bp",
            ".c", ".cpp", ".h", ".rc", ".json",
            ".xml", ".conf", ".txt",
        ) or name.endswith("boot28-debug-enable"):
            paths.add(name)

    paths.update(EXPLICIT_SOURCE_INPUTS)

    docs = REPO / "docs/BOOT28"

    for pattern in ("ps4-eng-*.json", "eng-*.json"):
        for path in docs.glob(pattern):
            paths.add(path.relative_to(REPO).as_posix())

    result = []

    for relative in sorted(paths):
        path = Path(relative)

        require(
            not path.is_absolute()
            and ".." not in path.parts
            and path.as_posix() == relative,
            "Unsafe source lock path",
        )

        require(
            REPO / path != LOCK,
            "Recursive source lock prohibited",
        )

        full = canonical_file(REPO / path)

        result.append(
            sha256(full) + "  " + relative
        )

    return "\n".join(result) + "\n"


def mass_regression(directory):
    command = (
        "import unittest,sys\n"
        "sys.path.insert(0,\"scripts\")\n"
        "s=unittest.defaultTestLoader.discover(\"tests\")\n"
        "r=unittest.TextTestRunner(verbosity=2).run(s)\n"
        "print(\"TOTAL:\",r.testsRun)\n"
        "print(\"FAILED:\",len(r.failures))\n"
        "print(\"ERRORS:\",len(r.errors))\n"
        "print(\"SKIPPED:\",len(r.skipped))\n"
        "raise SystemExit(0 if r.wasSuccessful() and not r.skipped else 1)"
    )

    log = directory / "regression.log"

    with log.open("w") as stream:
        result = subprocess.run(
            [sys.executable, "-B", "-c", command],
            cwd=REPO,
            stdout=stream,
            stderr=subprocess.STDOUT,
        )

    print("\n".join(log.read_text().splitlines()[-8:]))

    require(
        result.returncode == 0,
        "Mass regression failed: " + str(log),
    )


def make_plan(source, evidence, output):
    planner = runpy.run_path(
        str(REPO / "scripts/build-boot28-eng-candidate.py")
    )

    args = SimpleNamespace(
        aosp_root=ROOT,
        aosp_out=OUT,
        build_evidence=evidence,
        avb_key=KEYS / "vbmeta.pem",
        output=output,
    )

    return planner["make_signed_plan"](
        args, source, json.loads(POLICY.read_text())
    )


def check_plan(plan):
    commands = plan["commands"]

    require(
        plan["signed_apex_required"] is True
        and len(commands) == 14,
        "Fourteen-stage signed plan required",
    )

    order = list(commands)

    require(
        order.index("sign_apex")
        < order.index("verify_apex")
        < order.index("system")
        < order.index("vbmeta")
        < order.index("assemble"),
        "Unsafe recipe ordering",
    )

    for name, command in commands.items():
        canonical_file(command[1])

        help_text = run(
            command[:2] + ["--help"],
            capture=True,
        )

        options = set(re.findall(
            r"--[a-z][a-z0-9-]*", help_text
        ))

        requested = {
            value.split("=", 1)[0]
            for value in command[2:]
            if value.startswith("--")
        }

        require(
            requested <= options,
            name + ": unsupported CLI options: "
            + str(sorted(requested - options)),
        )

    print("PASS: Fourteen-stage CLI option validation")


def prepare_privileged_plan(plan):
    privileged_stages = [
        name
        for name in ("system", "product", "vendor", "gbvendor", "system_ext")
        if name in plan["commands"]
    ] if os.geteuid() != 0 else []

    wrapper_command = []
    wrapper_name = None
    privilege_note = None

    if privileged_stages:
        sudo = shutil.which("sudo")
        sudo_result = (
            subprocess.run(
                [sudo, "-n", "id", "-u"],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            if sudo is not None
            else None
        )

        if (
            sudo_result is not None
            and sudo_result.returncode == 0
            and sudo_result.stdout.strip() == "0"
        ):
            wrapper_command = [sudo, "-n"]
            wrapper_name = "sudo -n"
        else:
            fakeroot = shutil.which("fakeroot")
            require(
                fakeroot is not None,
                "EROFS metadata stages require usable sudo or fakeroot",
            )
            wrapper_command = [fakeroot]
            wrapper_name = "fakeroot"
            if sudo_result is None:
                privilege_note = "sudo is unavailable; fakeroot metadata emulation selected"
            else:
                reason = sudo_result.stderr.strip().splitlines()
                privilege_note = (
                    "sudo -n probe failed: "
                    + (reason[0] if reason else "nonzero exit status")
                    + "; fakeroot metadata emulation selected"
                )

    plan["privileged_stages"] = privileged_stages
    plan["privilege_wrapper"] = wrapper_name
    plan["privilege_command"] = wrapper_command
    if privilege_note is not None:
        plan["privilege_note"] = privilege_note

    return wrapper_command, set(privileged_stages)


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument("--seal", action="store_true")
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--jobs", type=int, default=6)

    args = parser.parse_args()

    require(
        args.jobs > 0,
        "Invalid build job count",
    )

    require(
        os.path.ismount("/mnt/boot28"),
        "BOOT28 filesystem is not mounted",
    )

    require(
        (ROOT / "out").resolve() == OUT.resolve(),
        "Incorrect cleanroom OUT_DIR",
    )

    require(
        shutil.disk_usage(OUT).free >= 80 * 1024**3,
        "Insufficient minimum workspace capacity",
    )

    run(["git", "diff", "--check"])

    runs = Path("/mnt/boot28/g01-runs")
    runs.mkdir(exist_ok=True)

    directory = Path(tempfile.mkdtemp(
        prefix="G01-",
        dir=runs,
    ))

    print("G01 execution record:", directory, flush=True)

    candidate_work = (
        REPO / "work" / "g01-runs" / directory.name
    ).resolve()

    require(
        candidate_work.is_relative_to(REPO.resolve()),
        "G01 candidate workspace must remain inside the repository",
    )

    require(
        not candidate_work.exists(),
        "G01 candidate workspace already exists",
    )

    (directory / "repository-status.txt").write_text(
        run(["git", "status", "--short"], capture=True)
    )

    source = verify_sources()
    product = verify_product()
    verify_mesa()

    verify_parity(directory)

    mass_regression(directory)

    prospective = lock_contents()

    (directory / "proposed-source-inputs.sha256").write_text(
        prospective
    )

    print("Source lock entries:", len(prospective.splitlines()))

    plan = make_plan(
        source,
        OUT / "boot28-build-evidence/plan-check",
        candidate_work / "plan-check",
    )

    prepare_privileged_plan(plan)
    check_plan(plan)

    if args.seal:
        previous = LOCK.read_bytes()

        (directory / "previous-source-inputs.sha256").write_bytes(
            previous
        )

        temporary = LOCK.with_suffix(".sha256.new")

        with temporary.open("x") as stream:
            stream.write(prospective)

        os.replace(temporary, LOCK)

        print("PASS: Source checksum lock sealed")

    if not args.execute:
        print("PASS: G01 final preflight")
        print("Compilation performed: NO")
        return

    require(
        LOCK.read_text() == prospective,
        "Source lock differs from verified inputs",
    )

    run(["sha256sum", "--check", "--quiet", LOCK])

    lock_hash = sha256(LOCK)

    evidence_root = (
        OUT / "boot28-build-evidence/ps4-jaguar-isa-consumers"
    )

    before = set(evidence_root.glob("*"))

    print("===== NATIVE ENG COMPILATION =====", flush=True)

    run([
        REPO / "scripts/build-boot28-ps4-isa-consumers.sh",
        ROOT, OUT, args.jobs,
    ])

    created = set(evidence_root.glob("*")) - before

    require(
        len(created) == 1,
        "Cannot uniquely identify new build evidence",
    )

    evidence_dir = created.pop()

    evidence = EngEvidence(OUT, evidence_dir)

    verify_all_host_tools(evidence)
    archive_path(evidence)

    print("PASS: Native build evidence and signing archive")

    require(
        sha256(LOCK) == lock_hash,
        "Source lock changed during compilation",
    )

    run(["sha256sum", "--check", "--quiet", LOCK])

    require(
        verify_product() == product,
        "Staged product changed during compilation",
    )

    verify_mesa()

    verify_sources()

    plan = make_plan(
        source, evidence_dir, candidate_work / "candidate"
    )

    privilege_command, privileged_stages = prepare_privileged_plan(plan)
    check_plan(plan)

    (directory / "execution-plan.json").write_text(
        json.dumps(plan, indent=2) + "\n"
    )

    completed = []

    for name, command in plan["commands"].items():
        require(
            sha256(LOCK) == lock_hash,
            "Source lock changed before stage: " + name,
        )

        run(["sha256sum", "--check", "--quiet", LOCK])

        if name in ("system", "vbmeta", "assemble"):
            archive_path(evidence)
            verify_signed_apexes(evidence)

        print("===== STAGE:", name, "=====", flush=True)

        log = directory / (name + ".log")
        stage_command = command

        if name in privileged_stages:
            stage_command = [*privilege_command, *command]

        with log.open("w") as stream:
            stream.write(
                "stage_executor="
                + (plan["privilege_wrapper"] if name in privileged_stages else "user")
                + "\n"
            )
            stream.flush()

            result = subprocess.run(
                stage_command,
                cwd=REPO,
                stdout=stream,
                stderr=subprocess.STDOUT,
            )

        if result.returncode:
            print("\n".join(
                log.read_text(errors="replace").splitlines()[-35:]
            ))

            raise RuntimeError(
                "Assembly stage failed: " + name
                + "; log: " + str(log)
            )

        completed.append(name)

        print("PASS: Stage", name, flush=True)

    link_root = candidate_work / "candidate"
    print("===== GATE: image link check =====", flush=True)
    link_log = directory / "image-link-check.log"
    link_command = [
        *privilege_command,
        sys.executable, "-I", str(REPO / "scripts/boot28_image_link_check.py"),
        "--root", "system=" + str(link_root / "system/tree/system"),
        "--root", "system_ext=" + str(link_root / "system_ext/tree"),
        "--root", "vendor=" + str(link_root / "gbvendor/tree"),
        "--apex-dir", str(link_root / "system/tree/system/apex"),
        "--work-dir", str(directory / "apex-libs"),
        "--baseline", str(REPO / "docs/BOOT28/image-link-baseline.json"),
        "--out", str(directory / "image-link-check.json"),
        "--fail-on-unresolved",
    ]
    with link_log.open("w") as stream:
        link_result = subprocess.run(link_command, cwd=REPO, stdout=stream, stderr=subprocess.STDOUT)
    print("\n".join(link_log.read_text(errors="replace").splitlines()[-25:]))
    require(
        link_result.returncode == 0,
        "Assembled image has unresolved dynamic symbols: " + str(link_log),
    )
    print("PASS: Image link check", flush=True)

    print("===== GATE: static recompile ledger =====", flush=True)
    sys.path.insert(0, str(REPO / "scripts"))
    import boot28_static_recompile as recompile
    ledgers = []
    for partition in ("system", "vendor", "gbvendor"):
        path = link_root / partition / "jaguar-isa" / "static-recompile-ledger.json"
        require(path.is_file(), "Static recompile ledger missing for " + partition + ": " + str(path))
        ledger = json.loads(path.read_text())
        ledger["partition"] = partition
        ledgers.append(ledger)
    merged = recompile.merge_ledgers(ledgers)
    (directory / "static-recompile-ledger.json").write_text(
        json.dumps(merged, indent=1, sort_keys=True) + "\n")
    baseline_file = REPO / "docs/BOOT28/static-recompile-baseline.json"
    baseline = json.loads(baseline_file.read_text()) if baseline_file.is_file() else None
    problems = recompile.check_ledger(merged, baseline)
    totals = merged["summary"]
    print("static recompile: files=%d sites=%d stub=%d inplace=%d residual=%d bmi2_left=%d baseline=%s" % (
        totals["files_scanned_with_sites"], totals["sites_found"], totals["rewritten_by_stub"],
        totals["rewritten_in_place"], totals["left_for_emulator"], totals["remaining_bmi2"],
        "yes" if baseline is not None else "none (first run: ledger only)"), flush=True)
    require(not problems, "Static recompile gate failed:\n  " + "\n  ".join(problems[:20]))
    print("PASS: Static recompile ledger", flush=True)

    summary = {
        "format": "BOOT28-G01-execution-v1",
        "build_evidence": str(evidence_dir),
        "source_lock_sha256": lock_hash,
        "completed_stages": completed,
        "image_link_check": "passed",
        "static_recompile": totals,
        "staged_product": product,
        "physical_storage_written": False,
        "runtime_verified": False,
        "deployment_authorized": False,
        "privilege_wrapper": plan["privilege_wrapper"],
        "privilege_command": privilege_command,
        "privilege_note": plan.get("privilege_note"),
        "privileged_stages": sorted(privileged_stages),
    }

    (directory / "execution-summary.json").write_text(
        json.dumps(summary, indent=2) + "\n"
    )

    print("PASS: All fourteen assembly stages completed")
    print("G01_PIPELINE_COMPLETED=YES")
    print("G02_DEPLOYMENT_AUTHORIZED=NO")
    print("Final record:", directory)


if __name__ == "__main__":
    main()
