#!/usr/bin/env python3
"""Run a disposable BOOT28 disk candidate under pinned QEMU CPU profiles.

The strict profile models the Jaguar ISA in TCG using one published Aeolia
PS4 CPU identity/feature sample and AMD/LLVM feature tables. It does not model
the complete Aeolia/Belize/Baikal/Pro PS4 machine. The fast-kvm profile is
host-CPU accelerated and is never counted as Jaguar compatibility evidence.
The jaguar-cpuid-kvm profile runs under KVM with the strict profile's CPUID, so
software that selects code paths from CPUID takes the Jaguar paths; KVM does
not trap instructions the CPUID hides, so it is functional evidence at usable
speed, never Jaguar ISA evidence.
"""

import argparse
import base64
import binascii
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import signal
import socket
import struct
import subprocess
import threading
import time


QEMU_VERSION_PIN = "11.1.3"
STRICT_CPU = (
    "qemu64,vendor=AuthenticAMD,family=22,model=17,stepping=3,"
    "model-id=AMD Jaguar Family 16h Aeolia CPUID sample,"
    "+sse3,+ssse3,+sse4.1,+sse4.2,+popcnt,+sse4a,+abm,+bmi1,+movbe,"
    "+avx,+f16c,+xsave,+aes,+pclmulqdq,+xsaveopt,+3dnowprefetch,+monitor,"
    "-avx2,-bmi2,-fma,-fma4,-xop,-tbm,-adx,-rdseed,"
    "-rdrand,-vaes,-gfni,-vpclmulqdq,-avx512f,-avx512vl,-sha-ni,"
    "-fsgsbase,-invpcid,-xgetbv1,-clflushopt,-smap,-smep,"
    "-xsavec,-xsaves,-fxsr-opt,-osvw,-topoext,-misalignsse,"
    "-l3-cache,-svm,-hypervisor,-kvm,-tcg-cpuid,"
    "-vmware-cpuid-freq"
)
SMP_TOPOLOGY = "cpus=8,sockets=1,dies=1,clusters=1,modules=2,cores=4,threads=1"
CPU_FLAG_REPORT = {
    "classification": "QEMU profile based on one published Aeolia PS4 CPUID dump, cross-checked against AMD Jaguar and LLVM btver2 feature tables",
    "sources": [
        {
            "description": "Aeolia PS4 / DG1000FGF84HT Linux /proc/cpuinfo CPUID flags",
            "local_reference": "$HOME/Downloads/Console Hacking 2015_ Penguins on Aeolia.html",
            "sha256": "a13882d8992c6860006aa708bdb44e3f48408a3d07257515471e79e92b1313d0",
            "scope": "one physical console; not proof for all PS4 CPU revisions",
        },
        {
            "description": "AMD Ryzen Processor Software Optimization, GDC 2024, Jaguar feature matrix, page 19",
            "local_reference": "$HOME/Downloads/GDC2024_AMD_Ryzen_Processor_Software_Optimization.pdf",
            "sha256": "756832a7711afed7aa0d55b265be546b8ffc221c3ed71a895a50b6913d9c567c",
        },
        {
            "description": "InstLatx64 index lists AMD Jaguar for Sony PS4 as CPUID family/model signature 00710FXX",
            "url": "https://github.com/InstLatx64/InstLatx64/blob/master/index.htm",
            "scope": "identity corroboration; entry has no linked detailed PS4 dump",
        },
        {
            "description": "OpenCV x86 feature detection; checks OSXSAVE and XCR0 before accepting AVX",
            "local_reference": "$HOME/Downloads/system.cpp source code [opencv_modules_core_src_system.cpp] - Codebrowser.html",
            "sha256": "ae87a17fc868aef9acfe28fc6d13617fa568cbc50a6f07bae578254515a5ef4b",
            "relevant_source_lines": "462-522",
        },
        {
            "description": "LLVM X86TargetParser FeaturesBTVER2 definition supplied in project session",
            "target": "btver2",
        },
    ],
    "enabled_by_profile": [
        "x86-64", "sse", "sse2", "sse3", "ssse3", "sse4.1", "sse4.2",
        "popcnt", "sse4a", "abm", "cx16", "bmi1", "movbe", "avx",
        "f16c", "xsave", "aes", "pclmulqdq", "xsaveopt", "3dnowprefetch",
        "monitor",
        "crc32"
    ],
    "disabled_by_profile": [
        "avx2", "bmi2", "fma", "fma4", "xop", "tbm", "adx", "rdseed",
        "rdrand", "vaes", "gfni", "vpclmulqdq", "avx512f",
        "avx512vl", "sha-ni", "fsgsbase", "invpcid", "xgetbv1",
        "clflushopt", "smap", "smep", "svm", "l3-cache", "xsavec",
        "xsaves", "hypervisor", "kvm", "tcg-cpuid", "vmware-cpuid-freq"
    ],
    "not_established_by_available_evidence": [
        "full CPUID leaf values", "xcr0", "physical address width",
        "per-sku topology", "firmware CPUID overrides"
    ],
    "present_on_reference_but_not_exposed_by_qemu_tcg": [
        "fxsr-opt", "osvw", "topoext", "misalignsse"
    ],
}


def sha256_file(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def sha256_file_cached(path):
    """Reuse a prior candidate digest only while its inode and change times match."""
    resolved = path.resolve(strict=True)
    stat = resolved.stat()
    identity = {
        "device": stat.st_dev,
        "inode": stat.st_ino,
        "size": stat.st_size,
        "mtime_ns": stat.st_mtime_ns,
        "ctime_ns": stat.st_ctime_ns,
    }
    cache_root = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache"))
    cache_path = cache_root / "boot28" / "qemu-candidate-sha256-cache.json"
    try:
        cache = json.loads(cache_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        cache = {}
    if not isinstance(cache, dict):
        cache = {}
    key = str(resolved)
    entry = cache.get(key, {})
    if not isinstance(entry, dict):
        entry = {}
    digest = entry.get("sha256")
    if (entry.get("identity") == identity and isinstance(digest, str)
            and re.fullmatch(r"[0-9a-f]{64}", digest)):
        return digest, "stat-validated-cache"

    digest = sha256_file(resolved)
    after = resolved.stat()
    if (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns) != (
            stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns):
        raise RuntimeError("Candidate changed while computing its digest")
    cache[key] = {"identity": identity, "sha256": digest}
    try:
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        temporary = cache_path.with_suffix(cache_path.suffix + ".tmp")
        temporary.write_text(json.dumps(cache, indent=2) + "\n", encoding="utf-8")
        temporary.chmod(0o600)
        temporary.replace(cache_path)
    except OSError:
        return digest, "computed-cache-write-unavailable"
    return digest, "computed-and-cached"


def handle_shutdown_signal(signum, _frame):
    raise InterruptedError(f"QEMU probe interrupted by {signal.Signals(signum).name}")


def qemu_version(binary):
    text = subprocess.check_output([binary, "--version"], text=True)
    match = re.search(r"version ([0-9]+\.[0-9]+\.[0-9]+)", text)
    if not match:
        raise RuntimeError(f"Cannot parse QEMU version from: {text.strip()}")
    return match.group(1), text.splitlines()[0]


def read_adb_key(path):
    lines = [line.strip() for line in path.read_text(encoding="ascii").splitlines()
             if line.strip()]
    if not lines:
        raise ValueError("ADB public-key file is empty")
    if len(lines) != 1:
        raise ValueError("ADB public-key file must contain exactly one key")
    fields = lines[0].split()
    # Android adbkey.pub uses Android's RSAPublicKey encoding. OpenSSH's
    # ssh-rsa payload is a different format and cannot authorize adbd.
    payload = fields[0]
    if payload.startswith("ssh-") or not re.fullmatch(r"[A-Za-z0-9+/=]+", payload):
        raise ValueError("expected an Android adbkey.pub base64 payload")
    try:
        decoded = base64.b64decode(payload, validate=True)
    except (binascii.Error, ValueError) as error:
        raise ValueError("ADB public-key payload is not valid base64") from error
    # Match AOSP's Android RSAPublicKey format and adbd's RSA-2048 decoder.
    if len(decoded) != 524 or struct.unpack_from("<I", decoded)[0] != 64:
        raise ValueError("ADB public-key payload is not a 2048-bit Android RSA key")
    if struct.unpack_from("<I", decoded, 520)[0] not in (3, 65537):
        raise ValueError("ADB public-key payload has an unsupported RSA exponent")
    return payload


def adb_client_environment(private_key):
    """Select the local private key paired with the public key staged in the guest."""
    environment = os.environ.copy()
    environment["ADB_VENDOR_KEYS"] = str(private_key)
    return environment


def collect_qmp_snapshot(sock_path, process, profile):
    deadline = time.monotonic() + 20
    last_error = None
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError("QEMU exited before its QMP socket became available")
        try:
            sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            sock.settimeout(5)
            sock.connect(str(sock_path))
            reader = sock.makefile("rb")
            greeting = json.loads(reader.readline())
            sock.sendall(b'{"execute":"qmp_capabilities","id":"caps"}\r\n')
            while json.loads(reader.readline()).get("id") != "caps":
                pass
            def execute(message_id, command, arguments=None):
                payload = {"execute": command, "id": message_id}
                if arguments is not None:
                    payload["arguments"] = arguments
                sock.sendall((json.dumps(payload) + "\r\n").encode())
                while True:
                    response = json.loads(reader.readline())
                    if response.get("id") == message_id:
                        if "error" in response:
                            return {"error": response["error"]}
                        return response.get("return")
            cpu_model = "host" if profile == "fast-kvm" else "qemu64"
            expanded_model = {"name": cpu_model}
            if profile in ("strict-jaguar-tcg", "jaguar-cpuid-kvm"):
                expanded_model["props"] = {
                    "vendor": "AuthenticAMD", "family": 22, "model": 17, "stepping": 3,
                    "model-id": "AMD Jaguar Family 16h Aeolia CPUID sample",
                    "sse3": True, "ssse3": True, "sse4.1": True, "sse4.2": True,
                    "popcnt": True, "sse4a": True, "abm": True, "bmi1": True,
                    "movbe": True,
                    "rdrand": False, "bmi2": False,
                    "fma": False, "fma4": False,
                    "xop": False, "tbm": False, "l3-cache": False,
                    "svm": False, "aes": True, "pclmulqdq": True, "avx2": False,
                    "avx": True, "f16c": True, "xsave": True, "xsaveopt": True,
                    "xsavec": False, "xsaves": False, "rdseed": False,
                    "adx": False, "vaes": False, "gfni": False,
                    "vpclmulqdq": False, "avx512f": False, "avx512vl": False,
                    "sha-ni": False, "fxsr-opt": False, "osvw": False,
                    "topoext": False, "misalignsse": False,
                    "3dnowprefetch": True, "monitor": True,
                    "fsgsbase": False, "invpcid": False, "xgetbv1": False,
                    "clflushopt": False, "smap": False, "smep": False,
                    "hypervisor": False, "kvm": False, "tcg-cpuid": False,
                    "vmware-cpuid-freq": False,
                }
            snapshot = {
                "greeting": greeting,
                "status": execute("status", "query-status"),
                "cpus": execute("cpus", "query-cpus-fast"),
                "expanded_cpu_model": execute(
                    "cpu-model", "query-cpu-model-expansion",
                    {"type": "full", "model": expanded_model}),
            }
            sock.close()
            return snapshot
        except (OSError, ValueError, RuntimeError) as error:
            last_error = str(error)
            time.sleep(0.1)
    raise RuntimeError(f"Could not collect QMP CPU/runtime report: {last_error}")


def grow_userdata_in_overlay(overlay, raw, extra_gib, workdir):
    """Give Android a larger /data in this run's disposable overlay only.

    Ruby ships userdata blank and formats it on first boot at the partition's
    size; a Googlebook install grows it to fill the disk. Here the overlay is
    enlarged and userdata (partition 1, same type, GUID and name) is moved to
    the new space at the end. The old 4 GiB range is left unpartitioned and the
    candidate image is not modified.
    """
    sector = 512
    base = raw.stat().st_size
    new_size = (base + extra_gib * (1 << 30) + (1 << 20) - 1) // (1 << 20) * (1 << 20)
    edit = workdir / "gpt-edit.img"
    with raw.open("rb") as source, edit.open("wb") as target:
        # Primary GPT plus the original backup GPT at its original offset, so
        # the table is valid before sgdisk -e relocates the backup.
        target.write(source.read(34 * sector))
        source.seek(base - 33 * sector)
        target.seek(base - 33 * sector)
        target.write(source.read(33 * sector))
        target.truncate(new_size)
    info = subprocess.check_output(["sgdisk", "-i", "1", str(edit)], text=True)
    def field(name):
        return re.search(rf"^{name}:\s+(\S+)", info, re.MULTILINE).group(1)
    type_guid, unique_guid = field("Partition GUID code"), field("Partition unique GUID")
    if "'userdata'" not in info:
        raise RuntimeError("partition 1 is not userdata; refusing to move it")
    start = (base // sector + 2047) // 2048 * 2048
    subprocess.run(["sgdisk", "-e", "-d", "1", "-n", f"1:{start}:0", "-t", f"1:{type_guid}",
                    "-u", f"1:{unique_guid}", "-c", "1:userdata", str(edit)],
                   check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    verify = subprocess.run(["sgdisk", "-v", str(edit)], capture_output=True, text=True)
    # sgdisk -v can exit 0 while reporting a damaged table; require a clean verdict.
    if verify.returncode != 0 or "No problems found" not in verify.stdout:
        raise RuntimeError("edited GPT does not verify:\n" + verify.stdout + verify.stderr)
    layout = subprocess.check_output(["sgdisk", "-i", "1", str(edit)], text=True)
    with edit.open("rb") as gpt:
        primary = gpt.read(34 * sector)
        gpt.seek(new_size - 33 * sector)
        backup = gpt.read(33 * sector)
    (workdir / "gpt-primary.bin").write_bytes(primary)
    (workdir / "gpt-backup.bin").write_bytes(backup)
    subprocess.run(["qemu-img", "resize", "-f", "qcow2", str(overlay), str(new_size)],
                   check=True, stdout=subprocess.DEVNULL)
    subprocess.run(["qemu-io", "-f", "qcow2",
                    "-c", f"write -s {workdir / 'gpt-primary.bin'} 0 {len(primary)}",
                    "-c", f"write -s {workdir / 'gpt-backup.bin'} {new_size - len(backup)} {len(backup)}",
                    str(overlay)], check=True, stdout=subprocess.DEVNULL)
    edit.unlink()
    return {"disk_bytes": new_size, "userdata_first_sector": start,
            "userdata_partition": layout.strip().splitlines()}


UART_LOGCAT = "/data/local/tmp/boot28-logcat.txt"


def start_uart_logcat(serial_path, fifo, stop_event):
    """Start logcat through Ruby's UART shell once zygote has started.

    /data is mounted by then; the file is collected from the overlay after
    QEMU exits, so no guest networking is needed.
    """
    while not stop_event.wait(5):
        try:
            text = serial_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if "starting service 'zygote'" in text:
            with open(fifo, "w") as shell:
                shell.write(f"\n nohup logcat -b all -v threadtime -f {UART_LOGCAT} "
                            "-r 16384 -n 8 >/dev/null 2>&1 &\n")
            return


def collect_uart_logcat(overlay, raw, userdata_layout, output):
    """Copy the logcat files out of userdata in the disposable overlay."""
    if userdata_layout:
        first = userdata_layout["userdata_first_sector"]
        sectors = (userdata_layout["disk_bytes"] // 512) - 34 - first
    else:
        info = subprocess.check_output(["sgdisk", "-i", "1", str(raw)], text=True)
        first = int(re.search(r"First sector: (\d+)", info).group(1))
        last = int(re.search(r"Last sector: (\d+)", info).group(1))
        sectors = last - first + 1
    image = output / "userdata-extract.img"
    collected = []
    try:
        # The raw driver's offset/size window lets convert skip unallocated
        # clusters and write a sparse file instead of 16+ GiB of zeros.
        spec = (f"driver=raw,offset={first * 512},size={sectors * 512},"
                f"file.driver=qcow2,file.file.filename={overlay}")
        subprocess.run(["qemu-img", "convert", "--image-opts", spec, "-O", "raw",
                        str(image)], check=True, stdout=subprocess.DEVNULL)
        # The guest is killed without unmounting: replay the journal on the copy.
        subprocess.run(["e2fsck", "-fy", str(image)], stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL)
        listing = subprocess.run(["debugfs", "-R", "ls -p /local/tmp", str(image)],
                                 capture_output=True, text=True).stdout
        for name in re.findall(r"/(boot28-logcat\.txt(?:\.\d+)?)/", listing):
            target = output / name
            subprocess.run(["debugfs", "-R", f"dump /local/tmp/{name} {target}", str(image)],
                           check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            collected.append(name)
    finally:
        image.unlink(missing_ok=True)
    return sorted(collected, reverse=True)


def adb_monitor(binary, serial, private_key, stop_event, output_dir):
    status_path = output_dir / "adb-status.json"
    log_path = output_dir / "adb-monitor.log"
    observations_path = output_dir / "android-observations.jsonl"
    result = {"enabled": True, "serial": serial, "authorized": False,
              "root": False, "boot_completed": False, "observations": 0}
    adb_env = adb_client_environment(private_key)
    log = log_path.open("w")
    logcat = None
    seen_tombstones = set()

    def adb(*args, timeout=8):
        return subprocess.run([binary, "-s", serial, *args], text=True,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              timeout=timeout, check=False, env=adb_env)

    try:
        while not stop_event.is_set():
            try:
                connect = subprocess.run([binary, "connect", serial], text=True,
                                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                         timeout=8, check=False, env=adb_env)
                print(connect.stdout.strip(), file=log, flush=True)
                state = adb("get-state", timeout=5)
                if state.returncode == 0 and state.stdout.strip() == "device":
                    result["authorized"] = True
                    root = adb("root", timeout=8)
                    print(root.stdout.strip(), file=log, flush=True)
                    time.sleep(2)
                    adb("wait-for-device", timeout=10)
                    uid = adb("shell", "id", "-u", timeout=8)
                    result["root"] = uid.returncode == 0 and uid.stdout.strip() == "0"
                    if result["root"]:
                        logcat_path = output_dir / "logcat-all.txt"
                        logcat = subprocess.Popen(
                            [binary, "-s", serial, "logcat", "-b", "all", "-v", "threadtime"],
                            stdout=logcat_path.open("a"), stderr=log,
                            stdin=subprocess.DEVNULL)
                    last_tombstone_poll = 0
                    while not stop_event.wait(5):
                        props = adb("shell",
                                    "printf '%s\\n' \"$(getprop sys.boot_completed)\" "
                                    "\"$(getprop ro.build.type)\" \"$(getprop ro.debuggable)\" "
                                    "\"$(getenforce)\" \"$(getprop init.svc.zygote)\" "
                                    "\"$(getprop init.svc.surfaceflinger)\"", timeout=8)
                        values = props.stdout.splitlines() if props.returncode == 0 else []
                        observation = {
                            "timestamp": time.time(),
                            "sys.boot_completed": values[0] if len(values) > 0 else None,
                            "ro.build.type": values[1] if len(values) > 1 else None,
                            "ro.debuggable": values[2] if len(values) > 2 else None,
                            "selinux": values[3] if len(values) > 3 else None,
                            "zygote": values[4] if len(values) > 4 else None,
                            "surfaceflinger": values[5] if len(values) > 5 else None,
                        }
                        result["boot_completed"] = observation["sys.boot_completed"] == "1"
                        result["observations"] += 1
                        with observations_path.open("a") as observations:
                            observations.write(json.dumps(observation) + "\n")
                        if result["root"] and time.monotonic() - last_tombstone_poll > 30:
                            last_tombstone_poll = time.monotonic()
                            listing = adb("shell", "ls", "-1", "/data/tombstones", timeout=8)
                            names = set(listing.stdout.splitlines()) if listing.returncode == 0 else set()
                            new_names = names - seen_tombstones
                            if new_names:
                                tomb_dir = output_dir / "tombstones"
                                tomb_dir.mkdir(exist_ok=True)
                                for name in sorted(new_names):
                                    if not re.fullmatch(r"tombstone_[0-9]+", name):
                                        continue
                                    target = tomb_dir / name
                                    pull = adb("pull", f"/data/tombstones/{name}", str(target), timeout=30)
                                    print(pull.stdout.strip(), file=log, flush=True)
                                seen_tombstones.update(new_names)
                        status_path.write_text(json.dumps(result, indent=2) + "\n")
                    break
                print(state.stdout.strip(), file=log, flush=True)
            except (OSError, subprocess.TimeoutExpired) as error:
                print(f"ADB observation retry: {error}", file=log, flush=True)
            stop_event.wait(5)
    finally:
        if logcat is not None and logcat.poll() is None:
            logcat.terminate()
            try:
                logcat.wait(timeout=3)
            except subprocess.TimeoutExpired:
                logcat.kill()
        status_path.write_text(json.dumps(result, indent=2) + "\n")
        log.close()


def observe_apex_bootstrap(serial_text):
    """Read the latest bootstrap service attempt, independently of the main apexd."""
    attempt = serial_text.rsplit("init: ... started service 'apexd-bootstrap' has pid ", 1)[-1]
    scanned = re.search(r"apexd-bootstrap: Successfully scanned (\d+) preinstalled APEXes", attempt)
    activated = re.search(r"apexd-bootstrap: Activated (\d+) packages\.", attempt)
    terminal = re.search(
        r"init: Service 'apexd-bootstrap' \(pid \d+\) "
        r"(?:exited with status (\d+)|received (SIG[A-Z0-9]+))\b", attempt)
    return {
        "preinstalled_scanned": int(scanned[1]) if scanned else None,
        "packages_activated": int(activated[1]) if activated else None,
        "exit_status": int(terminal[1]) if terminal and terminal[1] else None,
        "signal": terminal[2] if terminal else None,
        "failure_reboot_requested": "init: Got shutdown_command 'reboot,bootloader,bootstrap-apexd-failed'" in attempt,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", type=Path, required=True)
    parser.add_argument("--kernel", type=Path, required=True)
    parser.add_argument("--initramfs", type=Path, required=True)
    parser.add_argument("--bootargs", type=Path, required=True)
    parser.add_argument("--avbtool", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--timeout", type=int, default=180)
    parser.add_argument("--profile", choices=("strict-jaguar-tcg", "jaguar-cpuid-kvm", "fast-kvm"),
                        default="strict-jaguar-tcg")
    parser.add_argument("--qemu-binary", default="qemu-system-x86_64")
    parser.add_argument("--qemu-module-dir", type=Path,
                        help="QEMU module directory (also sets QEMU_MODULE_DIR for the process)")
    parser.add_argument("--allow-qemu-version-mismatch", action="store_true",
                        help="run outside the audited QEMU 11.1.3 profile pin")
    parser.add_argument("--gdb-port", type=int,
                        help="pause the guest and expose the GDB stub on 127.0.0.1")
    parser.add_argument("--adb-public-key", type=Path,
                        help="Android adbkey.pub already staged in the guest; selects its matching local private key and enables loopback-only forwarding")
    parser.add_argument("--adb-host-port", type=int, default=5555)
    parser.add_argument("--adb-guest-port", type=int, default=5555)
    parser.add_argument("--adb-vsock-cid", type=int,
                        help="attach vhost-vsock-pci with this guest CID and reach adbd at "
                             "vsock:<cid>:<guest port>; independent of guest IP networking "
                             "(needs CONFIG_VIRTIO_VSOCKETS in the guest kernel)")
    parser.add_argument("--grow-userdata-gib", type=int, default=0,
                        help="QEMU only: enlarge this run's overlay by N GiB and move the blank "
                             "userdata partition there, as an install would (candidate unchanged)")
    parser.add_argument("--hw-timeout-multiplier", type=int, default=0,
                        help="QEMU only: pass androidboot.hw_timeout_multiplier=N, which a "
                             "QEMU candidate's vendor init copies to ro.hw_timeout_multiplier "
                             "to scale Android watchdog and hardware timeouts under TCG")
    parser.add_argument("--init-rc",
                        help="QEMU only: boot with androidboot.init_rc=PATH, a guest path to an rc "
                             "file that imports the normal boot rc (for example a QEMU candidate's "
                             "/vendor/etc/init/init.boot28-qemu.rc)")
    parser.add_argument("--uart-logcat", action="store_true",
                        help="start logcat through the UART shell into the guest's /data and "
                             "collect it from the overlay after the run (implies --serial-input-fifo)")
    parser.add_argument("--serial-input-fifo", action="store_true",
                        help="create serial-in.fifo in the output directory and feed it to the "
                             "guest serial console; text written there reaches the UART "
                             "(for example Ruby's apgetty shell); output still goes to serial.log")
    parser.add_argument("--virtio-rng", action="store_true",
                        help="supply host kernel entropy to a guest built with CONFIG_HW_RANDOM_VIRTIO")
    parser.add_argument("--virtio-gpu", action="store_true",
                        help="attach a 2D Virtio GPU for independent Android DRM diagnostics")
    parser.add_argument("--virtio-gpu-gl", action="store_true",
                        help="attach VirGL and render through the host GPU; not Liverpool validation")
    parser.add_argument("--display", choices=("none", "gtk", "egl-headless"), default="none")
    parser.add_argument("--pointer", choices=("usb-tablet", "ps2-mouse"), default="usb-tablet",
                        help="pointer device for display input; Android classes QEMU's USB tablet as a "
                             "rotary encoder (absolute axes, no touch bit), so ps2-mouse omits it and "
                             "QEMU sends display pointer events to the relative PS/2 mouse instead")
    parser.add_argument("--vnc-socket", action="store_true",
                        help="serve the display on a VNC UNIX socket (vnc.sock) in the output directory; "
                             "with egl-headless this is the only way to read the VirGL scanout, because "
                             "QMP screendump has no surface while the guest scans out a GL texture")
    args = parser.parse_args()
    signal.signal(signal.SIGTERM, handle_shutdown_signal)
    signal.signal(signal.SIGINT, handle_shutdown_signal)

    if args.timeout <= 0:
        parser.error("--timeout must be positive")
    if args.gdb_port is not None and not 1 <= args.gdb_port <= 65535:
        parser.error("--gdb-port must be between 1 and 65535")
    for port in (args.adb_host_port, args.adb_guest_port):
        if not 1 <= port <= 65535:
            parser.error("ADB ports must be between 1 and 65535")
    if args.uart_logcat:
        args.serial_input_fifo = True
    if args.virtio_gpu and args.virtio_gpu_gl:
        parser.error("choose at most one of --virtio-gpu and --virtio-gpu-gl")
    if args.virtio_gpu_gl and args.display == "none":
        # VirGL needs a GL-capable display backend; egl-headless renders on the
        # host GPU's render node without a window or $DISPLAY.
        args.display = "egl-headless"
    if args.virtio_gpu_gl and args.display not in ("gtk", "egl-headless"):
        parser.error("--virtio-gpu-gl requires --display gtk or egl-headless")
    if args.display == "egl-headless" and not args.virtio_gpu_gl:
        parser.error("--display egl-headless is only useful with --virtio-gpu-gl")

    binary = shutil.which(args.qemu_binary)
    if not binary:
        parser.error(f"QEMU executable not found: {args.qemu_binary}")
    try:
        installed_version, version_line = qemu_version(binary)
    except (OSError, subprocess.CalledProcessError, RuntimeError) as error:
        parser.error(str(error))
    if installed_version != QEMU_VERSION_PIN and not args.allow_qemu_version_mismatch:
        parser.error(f"QEMU {QEMU_VERSION_PIN} is the audited pin; found {installed_version}. "
                     "Use --allow-qemu-version-mismatch only for exploratory runs.")

    raw = (args.candidate / "BOOT28-development.raw").resolve(strict=True)
    vbmeta = (args.candidate / "partitions/vbmeta_a.img").resolve(strict=True)
    for path in (raw, vbmeta, args.kernel, args.initramfs, args.bootargs, args.avbtool):
        if not path.is_file():
            parser.error(f"Expected regular file: {path}")
    adb_private_key = None
    if args.adb_public_key:
        try:
            public_key_path = args.adb_public_key.resolve(strict=True)
            read_adb_key(public_key_path)
            if public_key_path.suffix != ".pub":
                raise ValueError("ADB public-key path must end in .pub to locate its private-key pair")
            adb_private_key = public_key_path.with_suffix("")
            private_stat = adb_private_key.stat()
            if not adb_private_key.is_file():
                raise ValueError("matching ADB private key is missing beside the .pub file")
            if private_stat.st_mode & 0o077:
                raise ValueError("matching ADB private key must not be accessible by group or other users")
        except (OSError, ValueError) as error:
            parser.error(f"Invalid --adb-public-key: {error}")
    if args.gdb_port is not None:
        with socket.socket() as check:
            try:
                check.bind(("127.0.0.1", args.gdb_port))
            except OSError as error:
                parser.error(f"Cannot reserve loopback GDB port {args.gdb_port}: {error}")

    with vbmeta.open("rb") as stream:
        header = stream.read(256)
    if len(header) != 256 or header[:4] != b"AVB0":
        parser.error("Invalid vbmeta header")
    auth_size, aux_size = struct.unpack_from(">QQ", header, 12)
    vbmeta_size = 256 + auth_size + aux_size
    if vbmeta_size > vbmeta.stat().st_size:
        parser.error("Truncated vbmeta structure")
    digest = subprocess.check_output([
        "python3", str(args.avbtool), "calculate_vbmeta_digest",
        "--image", str(vbmeta), "--hash_algorithm", "sha256"], text=True).strip()
    if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
        parser.error("Unexpected vbmeta digest output")

    replacements = {"androidboot.vbmeta.size": str(vbmeta_size),
                    "androidboot.vbmeta.hash_alg": "sha256",
                    "androidboot.vbmeta.digest": digest}
    words = [word for word in args.bootargs.read_text().split()
             if word.split("=", 1)[0] not in replacements
             and not word.startswith("netconsole=")
             and not word.startswith("androidboot.qemu.adb.pubkey=")]
    words.extend(f"{key}={value}" for key, value in replacements.items())
    if args.init_rc:
        if not args.init_rc.startswith("/") or any(c.isspace() for c in args.init_rc):
            parser.error("--init-rc must be an absolute guest path without spaces")
        words = [w for w in words if not w.startswith("androidboot.init_rc=")]
        words.append(f"androidboot.init_rc={args.init_rc}")
    if args.hw_timeout_multiplier:
        if args.hw_timeout_multiplier < 1:
            parser.error("--hw-timeout-multiplier must be at least 1")
        words = [w for w in words if not w.startswith("androidboot.hw_timeout_multiplier=")]
        words.append(f"androidboot.hw_timeout_multiplier={args.hw_timeout_multiplier}")
    if "console=ttyS0,115200" not in words:
        words.append("console=ttyS0,115200")
    if args.adb_public_key and args.adb_vsock_cid is None:
        # QEMU user networking only: configure eth0 in the kernel before Android
        # starts, so adbd's TCP listener is reachable through the host forward
        # even while system_server (which owns Ethernet setup) is not running.
        words = [w for w in words if not w.startswith("ip=")]
        words.append("ip=10.0.2.15::10.0.2.2:255.255.255.0::eth0:off")
    command_line = " ".join(words)
    if len(command_line.encode()) > 2047:
        parser.error("Boot arguments exceed BOOT28 kernel command-line limit")

    output = args.output.resolve()
    # sockaddr_un.sun_path holds 108 bytes including the terminating NUL.
    if len(os.fsencode(output / "qmp.sock")) > 107:
        parser.error(f"Output path is too long for the QMP UNIX socket: {output}")
    if args.vnc_socket and not (args.virtio_gpu or args.virtio_gpu_gl):
        parser.error("--vnc-socket needs a display device (--virtio-gpu or --virtio-gpu-gl)")
    output.mkdir(parents=True, exist_ok=False)
    output.chmod(0o700)
    os.umask(0o077)
    (output / "bootargs.txt").write_text(command_line + "\n")
    overlay = output / "scratch.qcow2"
    subprocess.run(["qemu-img", "create", "-f", "qcow2", "-F", "raw",
                    "-b", str(raw), str(overlay)], check=True)
    backing_chain = json.loads(subprocess.check_output(
        ["qemu-img", "info", "--backing-chain", "--output=json", str(overlay)],
        text=True))
    overlay_info = backing_chain[0] if backing_chain else {}
    backing_file = overlay_info.get("backing-filename")
    if (overlay_info.get("format") != "qcow2"
            or overlay_info.get("backing-filename-format") != "raw"
            or not backing_file
            or Path(backing_file).resolve(strict=True) != raw
            or len(backing_chain) < 2
            or backing_chain[-1].get("format") != "raw"
            or Path(backing_chain[-1].get("filename", "")).resolve(strict=True) != raw):
        parser.error("Disposable QCOW2 overlay does not resolve to the requested raw candidate")
    userdata_layout = None
    if args.grow_userdata_gib:
        if not 1 <= args.grow_userdata_gib <= 512:
            parser.error("--grow-userdata-gib must be between 1 and 512")
        userdata_layout = grow_userdata_in_overlay(overlay, raw, args.grow_userdata_gib, output)
    machine = "pc-q35-11.1"
    accelerator = "tcg,thread=multi" if args.profile == "strict-jaguar-tcg" else "kvm"
    cpu = "host" if args.profile == "fast-kvm" else STRICT_CPU
    qmp_socket = output / "qmp.sock"
    command = [binary, "-machine", machine, "-accel", accelerator,
               "-cpu", cpu, "-m", "8192", "-smp", SMP_TOPOLOGY,
               "-display", (f"{args.display},gl=on" if args.display == "gtk" and args.virtio_gpu_gl
                           else args.display),
               "-monitor", "none", "-serial", "stdio", "-no-reboot",
               "-nodefaults", "-device", "ich9-ahci,id=sata",
               "-drive", f"if=none,id=bootdisk,file={overlay},format=qcow2,cache=none",
               "-device", "ide-hd,drive=bootdisk,bus=sata.0,bootindex=1",
               "-device", "qemu-xhci,id=usb", "-device", "usb-kbd,bus=usb.0"]
    if args.pointer == "usb-tablet":
        command.extend(["-device", "usb-tablet,bus=usb.0"])
    if args.adb_public_key:
        command.extend(["-netdev", f"user,id=net0,restrict=on,hostfwd=tcp:127.0.0.1:{args.adb_host_port}-:{args.adb_guest_port}",
                        "-device", "virtio-net-pci,netdev=net0"])
    if args.adb_vsock_cid is not None:
        command.extend(["-device", f"vhost-vsock-pci,guest-cid={args.adb_vsock_cid}"])
    if args.virtio_rng:
        command.extend(["-object", "rng-random,id=entropy0,filename=/dev/urandom",
                        "-device", "virtio-rng-pci,rng=entropy0"])
    if args.virtio_gpu:
        command.extend(["-device", "virtio-gpu-pci"])
    if args.virtio_gpu_gl:
        command.extend(["-device", "virtio-gpu-gl-pci"])
    if args.gdb_port is not None:
        command.extend(["-S", "-gdb", f"tcp:127.0.0.1:{args.gdb_port}"])
    if args.vnc_socket:
        # The VNC server loads the en-us keymap from a data directory. A QEMU
        # run from its build tree may have no generated keymaps (the bundle
        # link dangles when the build lacks xkbcommon), while the source
        # tree's pc-bios directory ships them next to the same firmware.
        build_dir = Path(binary).resolve().parent
        for data_dir in (build_dir / "qemu-bundle/usr/local/share/qemu", build_dir.parent / "pc-bios"):
            if (data_dir / "keymaps/en-us").is_file():
                command.extend(["-L", str(data_dir)])
                break
        command.extend(["-vnc", f"unix:{output / 'vnc.sock'}"])
    command.extend(["-qmp", f"unix:{qmp_socket},server=on,wait=off",
                    "-kernel", str(args.kernel.resolve()),
                    "-initrd", str(args.initramfs.resolve()),
                    "-append", command_line])

    if args.profile == "strict-jaguar-tcg":
        profile_details = {
            "qemu_cpu_model": "qemu64 TCG template with explicit Aeolia Jaguar CPUID allowlist",
            "cpu_model_identity": "family 22/model 17/stepping 3 from one published Aeolia PS4 CPUID dump",
            "cpu_family_decimal": 22,
            "cpu_model_decimal": 17,
            "cpu_stepping": 3,
            "cpu_model_and_stepping_are_physical_evidence": True,
            "cpu_profile_limitations": "QEMU TCG warns and suppresses fxsr-opt, osvw, topoext, and misalignsse even when requested; these are recorded as physical reference features but are not claimed as emulated.",
            "accelerator": "TCG multi-threaded",
            "topology": {"sockets": 1, "dies": 1, "clusters": 1, "modules": 2,
                         "cores_per_module": 4, "threads_per_core": 1, "vcpus": 8},
            "memory_mib": 8192,
            "feature_expectations": CPU_FLAG_REPORT,
            "unimplemented_ps4_sku_device_models": True,
        }
    elif args.profile == "jaguar-cpuid-kvm":
        profile_details = {
            "qemu_cpu_model": "qemu64 template with the strict profile's Aeolia Jaguar CPUID allowlist",
            "accelerator": "KVM",
            "host_cpu_is_not_jaguar": True,
            "jaguar_isa_enforced": False,
            "cpu_profile_limitations": "Guest CPUID matches the strict profile, but KVM executes instructions the CPUID hides instead of faulting; features the host cannot provide are dropped by QEMU with a warning.",
            "topology": {"sockets": 1, "dies": 1, "clusters": 1, "modules": 2,
                         "cores_per_module": 4, "threads_per_core": 1, "vcpus": 8},
            "memory_mib": 8192,
            "unimplemented_ps4_sku_device_models": True,
        }
    else:
        profile_details = {
            "qemu_cpu_model": "host",
            "accelerator": "KVM",
            "host_cpu_is_not_jaguar": True,
            "topology": {"sockets": 1, "dies": 1, "clusters": 1, "modules": 2,
                         "cores_per_module": 4, "threads_per_core": 1, "vcpus": 8},
            "memory_mib": 8192,
            "unimplemented_ps4_sku_device_models": True,
        }
    report = {
        "profile": args.profile,
        "profile_details": profile_details,
        "qemu_version": installed_version,
        "qemu_version_line": version_line,
        "qemu_version_pin": QEMU_VERSION_PIN,
        "qemu_version_pin_override": args.allow_qemu_version_mismatch,
        "qemu_module_dir": str(args.qemu_module_dir.resolve()) if args.qemu_module_dir else
                           os.environ.get("QEMU_MODULE_DIR", "/usr/lib/qemu"),
        "machine_type": machine,
        "command": command,
        "vbmeta_digest": digest,
        "vbmeta_size": vbmeta_size,
        "disk_overlay": {
            "path": str(overlay),
            "format": overlay_info.get("format"),
            "backing_image": str(raw),
            "backing_format": overlay_info.get("backing-filename-format"),
            "backing_chain_verified": True,
            "candidate_backing_is_read_only_by_qcow2_semantics": True,
        },
        "raw_backing_opened_read_only_by_qemu": True,
        "physical_storage_written": False,
        "boot_acceptance_established": False,
        "adb_forwarding": (f"127.0.0.1:{args.adb_host_port} -> guest:{args.adb_guest_port}"
                           if args.adb_public_key else None),
        "adb_public_key_supplied": bool(args.adb_public_key),
        "adb_public_key_injected_as_kernel_argument": False,
        "adb_vendor_private_key_selected": bool(adb_private_key),
        "adb_public_key_authorized": None,  # Requires guest authentication evidence.
        "gdb_stub": f"127.0.0.1:{args.gdb_port}" if args.gdb_port is not None else None,
        "graphics_backend": ("virglrenderer via host GPU (not PS4 Liverpool)" if args.virtio_gpu_gl
                             else "Virtio 2D (not PS4 Liverpool)" if args.virtio_gpu
                             else "none"),
        "host_gpu": None,
    }
    for label, path in [("kernel", args.kernel), ("initramfs", args.initramfs),
                        ("candidate", raw), ("vbmeta", vbmeta)]:
        if label == "candidate":
            report[f"{label}_sha256"], report["candidate_hash_source"] = \
                sha256_file_cached(path)
        else:
            report[f"{label}_sha256"] = sha256_file(path)
    if userdata_layout:
        report["qemu_userdata_overlay"] = userdata_layout
    try:
        report["host_gpu"] = subprocess.check_output(
            ["glxinfo", "-B"], text=True, stderr=subprocess.DEVNULL, timeout=5)
        match = re.search(r"OpenGL renderer string:\s*(.+)", report["host_gpu"])
        report["host_gpu"] = match.group(1).strip() if match else "renderer not reported"
    except (OSError, subprocess.SubprocessError):
        report["host_gpu"] = "not detected"
    (output / "invocation.json").write_text(json.dumps(report, indent=2) + "\n")

    adb_serial = (f"vsock:{args.adb_vsock_cid}:{args.adb_guest_port}"
                  if args.adb_vsock_cid is not None else f"127.0.0.1:{args.adb_host_port}")
    adb_stop = threading.Event()
    adb_thread = None
    if args.adb_public_key:
        adb = shutil.which("adb")
        if adb:
            adb_thread = threading.Thread(target=adb_monitor,
                                          args=(adb, adb_serial, adb_private_key,
                                                adb_stop, output),
                                          daemon=True)
            adb_thread.start()
        else:
            (output / "adb-status.json").write_text(
                json.dumps({"enabled": True, "error": "adb executable not found"}, indent=2) + "\n")

    serial_path = output / "serial.log"
    qemu = None
    try:
        with serial_path.open("x") as serial_log:
            env = os.environ.copy()
            if args.qemu_module_dir:
                env["QEMU_MODULE_DIR"] = str(args.qemu_module_dir.resolve(strict=True))
            serial_input = subprocess.DEVNULL
            if args.serial_input_fifo:
                fifo = output / "serial-in.fifo"
                os.mkfifo(fifo, 0o600)
                # Opened read-write so QEMU never sees end-of-file between writers.
                serial_input = os.open(fifo, os.O_RDWR)
                report["serial_input_fifo"] = str(fifo)
                if args.uart_logcat:
                    threading.Thread(target=start_uart_logcat,
                                     args=(serial_path, fifo, adb_stop), daemon=True).start()
            qemu = subprocess.Popen(command, stdin=serial_input, stdout=serial_log,
                                    env=env,
                                    stderr=subprocess.STDOUT)
            (output / "qmp-snapshot.json").write_text(
                json.dumps(collect_qmp_snapshot(qmp_socket, qemu, args.profile), indent=2) + "\n")
            timed_out = False
            try:
                qemu.wait(timeout=args.timeout)
            except subprocess.TimeoutExpired:
                timed_out = True
                qemu.terminate()
                try:
                    qemu.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    qemu.kill()
                    qemu.wait()
        report["qemu_exit_code"] = qemu.returncode
        report["timed_out"] = timed_out
    except Exception as error:
        if isinstance(error, InterruptedError):
            report["interrupted"] = str(error)
        else:
            report["launch_error"] = str(error)
    finally:
        # Let cleanup finish even if the operator repeats Ctrl-C or SIGTERM.
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        signal.signal(signal.SIGINT, signal.SIG_IGN)
        if qemu is not None and qemu.poll() is None:
            qemu.terminate()
            try:
                qemu.wait(timeout=5)
            except subprocess.TimeoutExpired:
                qemu.kill()
                qemu.wait()
        adb_stop.set()
        if adb_thread:
            adb_thread.join(timeout=15)

    status = output / "adb-status.json"
    if status.exists():
        try:
            report["adb_observation"] = json.loads(status.read_text())
        except (OSError, json.JSONDecodeError):
            report["adb_observation"] = {"error": "could not parse adb-status.json"}
    if args.uart_logcat:
        try:
            report["uart_logcat_files"] = collect_uart_logcat(overlay, raw, userdata_layout, output)
        except (OSError, subprocess.SubprocessError, AttributeError) as error:
            report["uart_logcat_error"] = str(error)
    serial_text = (serial_path.read_text(encoding="utf-8", errors="replace")
                   if serial_path.exists() else "")
    serial_observations = {
        "kernel_reached_probe_userspace": "Run /gb01-probe/entry-j7 as init process" in serial_text,
        "android_init_first_stage_started": "init: init first stage started!" in serial_text,
        "system_mounted": bool(re.search(r"target=/system,type=erofs\)=0", serial_text)),
        "vendor_mounted": bool(re.search(r"target=/vendor,type=erofs\)=0", serial_text)),
        "product_mounted": bool(re.search(r"target=/product,type=erofs\)=0", serial_text)),
        "apexd_bootstrap": observe_apex_bootstrap(serial_text),
        "jaguar_isa_unhandled_instruction": "jaguar_isa: unhandled" in serial_text,
        "init_sigill": bool(re.search(r"(?:traps: init\[1\].*invalid opcode|Fatal signal 4.*tid 1 \(init\))", serial_text)),
        "kernel_panic": "Kernel panic - not syncing:" in serial_text,
        "surfaceflinger_log_marker": "SurfaceFlinger" in serial_text,
        "ruby_desktop_log_marker": "Ruby" in serial_text,
    }
    report["serial_observations"] = serial_observations
    if report.get("adb_observation", {}).get("boot_completed"):
        report["run_interpretation"] = "android_boot_completed"
    elif report.get("interrupted"):
        report["run_interpretation"] = "runner_interrupted_and_guest_stopped"
    elif serial_observations["kernel_panic"] and serial_observations["init_sigill"]:
        report["run_interpretation"] = "pid1_sigill_kernel_panic"
    elif report.get("timed_out"):
        report["run_interpretation"] = "qemu_timeout_without_boot_acceptance"
    elif report.get("launch_error"):
        report["run_interpretation"] = "qemu_launch_error"
    else:
        report["run_interpretation"] = "qemu_exited_without_android_boot_acceptance"
    report["qmp_socket_collected"] = (output / "qmp-snapshot.json").is_file()
    (output / "result.json").write_text(json.dumps(report, indent=2) + "\n")
    print(f"QEMU observation finished; inspect {serial_path}. "
          "No Android boot success or PS4 hardware equivalence inferred.")


if __name__ == "__main__":
    main()
