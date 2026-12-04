#!/usr/bin/env python3
"""Build and run CPUID/XSTATE/#UD probes through loopback Android ADB.

Run this while ``run-boot28-qemu-probe.py`` is active with an authorized
loopback ADB forward. The generated freestanding binary is generic x86_64 and
has no dynamic dependencies. Forced AVX2, BMI2, and FMA3 instructions are
attempted only when guest CPUID reports each feature disabled.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time


ROOT = Path(__file__).resolve().parents[1]
CPU_SOURCE = ROOT / "scripts/boot28-cpuid-probe.c"
ASM_SOURCE = ROOT / "scripts/boot28-cpuid-probe.S"
REMOTE_PROBE = "/data/local/tmp/b28-probe"
FORCED = {
    "avx2": "--force-avx2",
    "bmi2": "--force-bmi2",
    "fma": "--force-fma3",
}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def call(command: list[str], timeout: int = 30) -> subprocess.CompletedProcess[str]:
    return subprocess.run(command, text=True, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, timeout=timeout, check=False)


def compile_probe(output: Path, compiler: str) -> dict:
    binary = shutil.which(compiler)
    if not binary:
        raise RuntimeError(f"C compiler not found: {compiler}")
    c_object = output / "boot28-cpuid-probe.o"
    asm_object = output / "boot28-cpuid-probe-start.o"
    executable = output / "b28-probe"
    c_flags = [
        binary, "-c", "-O2", "-ffreestanding", "-fno-builtin",
        "-fno-stack-protector", "-fno-pic", "-fno-pie", "-march=x86-64",
        "-mno-avx", "-mno-avx2", "-mno-fma", "-mno-bmi", "-mno-bmi2",
        "-mno-f16c", "-mno-aes", "-mno-pclmul", str(CPU_SOURCE), "-o", str(c_object),
    ]
    asm_flags = [binary, "-c", "-fno-pic", "-fno-pie", str(ASM_SOURCE), "-o", str(asm_object)]
    link_flags = [binary, "-nostdlib", "-static", "-Wl,-e,_start", "-Wl,--build-id=none",
                  str(asm_object), str(c_object), "-o", str(executable)]
    commands = []
    for command in (c_flags, asm_flags, link_flags):
        result = call(command)
        commands.append({"argv": command, "exit_code": result.returncode, "output": result.stdout})
        if result.returncode:
            raise RuntimeError(f"Probe compilation failed: {result.stdout.strip()}")
    program_headers = call(["readelf", "-l", str(executable)])
    undefined = call(["nm", "-u", str(executable)])
    if program_headers.returncode or "INTERP" in program_headers.stdout:
        raise RuntimeError("Probe binary unexpectedly has a dynamic ELF interpreter")
    if undefined.returncode or undefined.stdout.strip():
        raise RuntimeError("Probe binary has unresolved symbols: " + undefined.stdout.strip())
    return {
        "compiler": binary,
        "compiler_version": call([binary, "--version"]).stdout.splitlines()[0],
        "commands": commands,
        "elf_readelf_program_headers": program_headers.stdout,
        "nm_undefined_symbols": undefined.stdout,
        "architecture": "x86_64",
        "dynamic_interpreter": False,
        "dynamic_dependencies": [],
        "sha256": sha256(executable),
        "size_bytes": executable.stat().st_size,
        "path": str(executable),
    }


def adb_command(adb: str, serial: str, *args: str, timeout: int = 20) -> subprocess.CompletedProcess[str]:
    return call([adb, "-s", serial, *args], timeout=timeout)


def last_json_line(text: str) -> dict | None:
    for line in reversed(text.splitlines()):
        line = line.strip()
        if line.startswith("{"):
            try:
                value = json.loads(line)
                if isinstance(value, dict):
                    return value
            except json.JSONDecodeError:
                pass
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--serial", required=True,
                        help="ADB serial must be loopback-only, e.g. 127.0.0.1:5555")
    parser.add_argument("--qmp-snapshot", type=Path, required=True,
                        help="QMP snapshot produced by the matching QEMU run")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--adb", default="adb")
    parser.add_argument("--compiler", default="clang")
    parser.add_argument("--connect-timeout", type=int, default=120)
    args = parser.parse_args()

    if not re.fullmatch(r"127\.0\.0\.1:[0-9]{1,5}", args.serial):
        parser.error("ADB serial must use IPv4 loopback only")
    port = int(args.serial.rsplit(":", 1)[1])
    if not 1 <= port <= 65535:
        parser.error("ADB port is outside the valid range")
    qmp_path = args.qmp_snapshot.resolve(strict=True)
    qmp = json.loads(qmp_path.read_text())
    qmp_model = qmp.get("expanded_cpu_model", {}).get("model", {})
    qmp_props = qmp_model.get("props", {})
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    output.chmod(0o700)
    os.umask(0o077)

    report = {
        "schema_version": 1,
        "profile": "qemu-guest-cpu-and-ud-probe",
        "created_at_unix": time.time(),
        "adb_serial": args.serial,
        "qmp_snapshot": str(qmp_path),
        "qemu_cpu_model_name": qmp_model.get("name"),
        "qemu_model_props": {name: qmp_props.get(name) for name in
                              ("vendor", "family", "model", "stepping", "sse4.1",
                               "sse4.2", "popcnt", "bmi1", "bmi2", "avx", "avx2",
                               "f16c", "aes", "pclmulqdq", "fma", "xsave", "xsaveopt",
                               "xsavec", "xsaves")},
        "physical_ps4_equivalence": False,
        "candidate_modified": False,
        "probe_source_sha256": {
            "c": sha256(CPU_SOURCE),
            "assembly": sha256(ASM_SOURCE),
        },
    }

    probe_build = compile_probe(output, args.compiler)
    report["probe_build"] = probe_build
    adb = shutil.which(args.adb)
    if not adb:
        raise RuntimeError(f"ADB executable not found: {args.adb}")

    connected = None
    deadline = time.monotonic() + args.connect_timeout
    while time.monotonic() < deadline:
        connected = adb_command(adb, args.serial, "get-state", timeout=8)
        if connected.returncode == 0 and "device" in connected.stdout:
            break
        time.sleep(2)
    if connected is None or connected.returncode != 0 or "device" not in connected.stdout:
        raise RuntimeError("Authorized loopback ADB device did not become ready: " +
                           (connected.stdout.strip() if connected else "no response"))

    root_result = adb_command(adb, args.serial, "root", timeout=15)
    ready = adb_command(adb, args.serial, "wait-for-device", timeout=25)
    uid = adb_command(adb, args.serial, "shell", "id", "-u", timeout=10)
    properties = adb_command(adb, args.serial, "shell", "sh", "-c",
                              "printf '%s\\n' \"$(getprop ro.build.type)\" "
                              "\"$(getprop ro.debuggable)\" \"$(getprop sys.boot_completed)\" "
                              "\"$(getenforce)\" \"$(cat /proc/cmdline)\"", timeout=10)
    values = properties.stdout.splitlines()
    report["android"] = {
        "adb_root_command": root_result.stdout.strip(),
        "adb_ready_exit_code": ready.returncode,
        "uid": uid.stdout.strip(),
        "root": uid.returncode == 0 and uid.stdout.strip() == "0",
        "build_type": values[0] if len(values) > 0 else None,
        "debuggable": values[1] if len(values) > 1 else None,
        "boot_completed": values[2] if len(values) > 2 else None,
        "selinux": values[3] if len(values) > 3 else None,
        "cmdline": values[4] if len(values) > 4 else None,
        "jaguar_isa_enabled_by_cmdline": len(values) > 4 and "jaguar_isa=1" in values[4].split(),
    }
    if not report["android"]["root"]:
        raise RuntimeError("ADB is connected, but root access was not established")

    executable = Path(probe_build["path"])
    pushed = adb_command(adb, args.serial, "push", str(executable), REMOTE_PROBE, timeout=60)
    chmod = adb_command(adb, args.serial, "shell", "chmod", "0755", REMOTE_PROBE, timeout=10)
    if pushed.returncode or chmod.returncode:
        raise RuntimeError("Could not install the temporary guest probe: " + pushed.stdout + chmod.stdout)
    inventory_result = adb_command(adb, args.serial, "shell", REMOTE_PROBE, timeout=20)
    inventory = last_json_line(inventory_result.stdout)
    report["inventory_command"] = {
        "exit_code": inventory_result.returncode,
        "output": inventory_result.stdout,
        "parsed_json": inventory,
    }
    if inventory is None or inventory.get("mode") != "inventory":
        raise RuntimeError("Guest CPU probe did not return its inventory JSON")

    feature_names = {"avx2": "avx2", "bmi2": "bmi2", "fma": "fma"}
    forced_results = {}
    for feature, option in FORCED.items():
        if inventory.get("features", {}).get(feature_names[feature]) is not False:
            forced_results[feature] = {
                "status": "skipped_feature_reported_supported",
                "cpuid_feature": inventory.get("features", {}).get(feature_names[feature]),
            }
            continue
        attempt = adb_command(adb, args.serial, "shell", REMOTE_PROBE, option, timeout=20)
        forced_results[feature] = {
            "status": "completed" if attempt.returncode == 0 else "failed_or_signaled",
            "exit_code": attempt.returncode,
            "output": attempt.stdout,
            "parsed_json": last_json_line(attempt.stdout),
            "cpuid_feature": False,
        }
    report["forced_unsupported_instruction_tests"] = forced_results

    dmesg = adb_command(adb, args.serial, "shell", "dmesg", timeout=20)
    kernel_lines = [line for line in dmesg.stdout.splitlines()
                    if "jaguar_isa:" in line and ("comm=b28-probe" in line or "v1 requested" in line)]
    report["kernel_isa_emulator"] = {
        "dmesg_exit_code": dmesg.returncode,
        "matching_dmesg_lines": kernel_lines,
        "probe_process_hits": [line for line in kernel_lines if "comm=b28-probe" in line],
        "hit_kind_map": {"100": "BMI instruction", "101": "vector instruction", "102": "FMA instruction"},
    }
    for feature, row in forced_results.items():
        marker = row.get("parsed_json") or {}
        hits = report["kernel_isa_emulator"]["probe_process_hits"]
        expected_kind = {"avx2": "kind=101", "bmi2": "kind=100", "fma": "kind=102"}[feature]
        row["kernel_hit_logged"] = any(expected_kind in line for line in hits)
        row["classification"] = (
            "kernel_emulator_hit_confirmed" if row["status"] == "completed" and
            marker.get("after") == "executed" and row["kernel_hit_logged"] else
            "completed_without_specific_kernel_hit_log" if row["status"] == "completed" and
            marker.get("after") == "executed" else
            "SIGILL_or_execution_failure" if row["status"] != "completed" else
            "inconclusive")

    report["qmp_guest_consistency"] = {}
    for feature, prop in (("bmi1", "bmi1"), ("bmi2", "bmi2"), ("avx", "avx"),
                          ("avx2", "avx2"), ("f16c", "f16c"), ("aes_ni", "aes"),
                          ("pclmulqdq", "pclmulqdq"), ("fma", "fma"), ("xsave", "xsave")):
        guest_value = inventory.get("features", {}).get(feature)
        qmp_value = qmp_props.get(prop)
        report["qmp_guest_consistency"][feature] = {
            "qmp": qmp_value,
            "guest_cpuid": guest_value,
            "matches": qmp_value == guest_value if qmp_value is not None and guest_value is not None else None,
        }

    report_path = output / "guest-cpu-probe.json"
    report_path.write_text(json.dumps(report, indent=2) + "\n")
    checksum_path = output / "guest-cpu-probe.json.sha256"
    checksum_path.write_text(f"{sha256(report_path)}  {report_path.name}\n")
    print(json.dumps({
        "report": str(report_path),
        "cpu_family": inventory.get("signature", {}).get("family"),
        "features": inventory.get("features"),
        "xcr0": inventory.get("xcr0"),
        "forced_instruction_tests": {name: row.get("classification") for name, row in forced_results.items()},
        "kernel_emulator_hits": report["kernel_isa_emulator"]["probe_process_hits"],
    }, indent=2))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, RuntimeError, subprocess.SubprocessError, json.JSONDecodeError) as error:
        print(f"error: {error}", file=sys.stderr)
        sys.exit(2)
