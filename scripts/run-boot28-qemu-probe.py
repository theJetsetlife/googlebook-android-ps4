#!/usr/bin/env python3
"""Run a disposable BOOT28 disk candidate under pinned QEMU CPU profiles.

The strict profile models the documented Jaguar-family ISA conservatively in
TCG.  It is a synthetic family-16 test CPU, not an Aeolia/Belize/Baikal/Pro
hardware dump.  The KVM profile is host-CPU accelerated and is never counted as
Jaguar compatibility evidence.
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
import socket
import struct
import subprocess
import threading
import time


QEMU_VERSION_PIN = "11.1.3"
STRICT_CPU = (
    "Opteron_G5,vendor=AuthenticAMD,family=22,model=0,stepping=1,"
    "model-id=AMD Jaguar Family 16h synthetic profile,"
    "+bmi1,-bmi2,-fma,-fma4,-xop,-tbm,-l3-cache,-misalignsse,-svm,"
    "-aes,-pclmulqdq,-avx2,-rdrand,-rdseed,-movbe,-adx,-vaes,-gfni,"
    "-vpclmulqdq,-avx512f,-avx512vl,-sha-ni,+avx,+f16c,+xsave,"
    "-xsaveopt,-xsavec,-xsaves"
)
SMP_TOPOLOGY = "cpus=8,sockets=1,dies=1,clusters=1,modules=2,cores=4,threads=1"
CPU_FLAG_REPORT = {
    "enabled_by_profile": [
        "sse4.1", "sse4.2", "popcnt", "sse4a", "abm", "bmi1", "avx", "f16c", "xsave"
    ],
    "disabled_by_profile": [
        "avx2", "bmi2", "fma", "fma4", "xop", "tbm", "adx", "rdrand", "rdseed",
        "movbe", "vaes", "gfni", "vpclmulqdq", "avx512f", "avx512vl", "sha-ni",
        "misalignsse", "svm", "l3-cache", "xsaveopt", "xsavec", "xsaves", "aes",
        "pclmulqdq"
    ],
    "unknown_on_physical_ps4_pending_cpuid_dump": [
        "model", "stepping", "aes", "pclmulqdq", "xcr0", "per-sku topology"
    ],
}


def sha256_file(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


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
            cpu_model = "host" if profile == "fast-kvm" else "Opteron_G5"
            expanded_model = {"name": cpu_model}
            if profile == "strict-jaguar-tcg":
                expanded_model["props"] = {
                    "vendor": "AuthenticAMD", "family": 22, "model": 0, "stepping": 1,
                    "bmi1": True, "bmi2": False, "fma": False, "fma4": False,
                    "xop": False, "tbm": False, "l3-cache": False, "misalignsse": False,
                    "svm": False, "aes": False, "pclmulqdq": False, "avx2": False,
                    "avx": True, "f16c": True, "xsave": True, "xsaveopt": False,
                    "xsavec": False, "xsaves": False,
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


def adb_monitor(binary, host_port, private_key, stop_event, output_dir):
    status_path = output_dir / "adb-status.json"
    log_path = output_dir / "adb-monitor.log"
    observations_path = output_dir / "android-observations.jsonl"
    serial = f"127.0.0.1:{host_port}"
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", type=Path, required=True)
    parser.add_argument("--kernel", type=Path, required=True)
    parser.add_argument("--initramfs", type=Path, required=True)
    parser.add_argument("--bootargs", type=Path, required=True)
    parser.add_argument("--avbtool", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--timeout", type=int, default=180)
    parser.add_argument("--profile", choices=("strict-jaguar-tcg", "fast-kvm"),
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
    parser.add_argument("--virtio-gpu", action="store_true",
                        help="attach a 2D Virtio GPU for independent Android DRM diagnostics")
    parser.add_argument("--virtio-gpu-gl", action="store_true",
                        help="attach VirGL and render through the host GPU; not Liverpool validation")
    parser.add_argument("--display", choices=("none", "gtk"), default="none")
    args = parser.parse_args()

    if args.timeout <= 0:
        parser.error("--timeout must be positive")
    if args.gdb_port is not None and not 1 <= args.gdb_port <= 65535:
        parser.error("--gdb-port must be between 1 and 65535")
    for port in (args.adb_host_port, args.adb_guest_port):
        if not 1 <= port <= 65535:
            parser.error("ADB ports must be between 1 and 65535")
    if args.virtio_gpu and args.virtio_gpu_gl:
        parser.error("choose at most one of --virtio-gpu and --virtio-gpu-gl")
    if args.virtio_gpu_gl and args.display == "none":
        if not os.environ.get("DISPLAY"):
            parser.error("VirGL requires an available GTK display backed by the host GPU")
        args.display = "gtk"
    if args.virtio_gpu_gl and args.display != "gtk":
        parser.error("--virtio-gpu-gl currently requires --display gtk")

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
    if "console=ttyS0,115200" not in words:
        words.append("console=ttyS0,115200")
    command_line = " ".join(words)
    if len(command_line.encode()) > 2047:
        parser.error("Boot arguments exceed BOOT28 kernel command-line limit")

    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    output.chmod(0o700)
    os.umask(0o077)
    (output / "bootargs.txt").write_text(command_line + "\n")
    overlay = output / "scratch.qcow2"
    subprocess.run(["qemu-img", "create", "-f", "qcow2", "-F", "raw",
                    "-b", str(raw), str(overlay)], check=True)
    machine = "pc-q35-11.1"
    accelerator = "tcg,thread=multi" if args.profile == "strict-jaguar-tcg" else "kvm"
    cpu = STRICT_CPU if args.profile == "strict-jaguar-tcg" else "host"
    qmp_socket = output / "qmp.sock"
    command = [binary, "-machine", machine, "-accel", accelerator,
               "-cpu", cpu, "-m", "8192", "-smp", SMP_TOPOLOGY,
               "-display", "gtk,gl=on" if args.virtio_gpu_gl else args.display,
               "-monitor", "none", "-serial", "stdio", "-no-reboot",
               "-nodefaults", "-device", "ich9-ahci,id=sata",
               "-drive", f"if=none,id=bootdisk,file={overlay},format=qcow2,cache=none",
               "-device", "ide-hd,drive=bootdisk,bus=sata.0,bootindex=1",
               "-device", "qemu-xhci,id=usb", "-device", "usb-kbd,bus=usb.0",
               "-device", "usb-tablet,bus=usb.0"]
    if args.adb_public_key:
        command.extend(["-netdev", f"user,id=net0,restrict=on,hostfwd=tcp:127.0.0.1:{args.adb_host_port}-:{args.adb_guest_port}",
                        "-device", "virtio-net-pci,netdev=net0"])
    if args.virtio_gpu:
        command.extend(["-device", "virtio-gpu-pci"])
    if args.virtio_gpu_gl:
        command.extend(["-device", "virtio-gpu-gl-pci"])
    if args.gdb_port is not None:
        command.extend(["-S", "-gdb", f"tcp:127.0.0.1:{args.gdb_port}"])
    command.extend(["-qmp", f"unix:{qmp_socket},server=on,wait=off",
                    "-kernel", str(args.kernel.resolve()),
                    "-initrd", str(args.initramfs.resolve()),
                    "-append", command_line])

    if args.profile == "strict-jaguar-tcg":
        profile_details = {
            "qemu_cpu_model": "Opteron_G5 with explicit Jaguar-family overrides",
            "cpu_model_identity": "synthetic family 22/model 0/stepping 1; not a verified SKU dump",
            "cpu_family_decimal": 22,
            "cpu_model_and_stepping_are_physical_evidence": False,
            "accelerator": "TCG multi-threaded",
            "topology": {"sockets": 1, "dies": 1, "clusters": 1, "modules": 2,
                         "cores_per_module": 4, "threads_per_core": 1, "vcpus": 8},
            "memory_mib": 8192,
            "feature_expectations": CPU_FLAG_REPORT,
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
        report[f"{label}_sha256"] = sha256_file(path)
    try:
        report["host_gpu"] = subprocess.check_output(
            ["glxinfo", "-B"], text=True, stderr=subprocess.DEVNULL, timeout=5)
        match = re.search(r"OpenGL renderer string:\s*(.+)", report["host_gpu"])
        report["host_gpu"] = match.group(1).strip() if match else "renderer not reported"
    except (OSError, subprocess.SubprocessError):
        report["host_gpu"] = "not detected"
    (output / "invocation.json").write_text(json.dumps(report, indent=2) + "\n")

    adb_stop = threading.Event()
    adb_thread = None
    if args.adb_public_key:
        adb = shutil.which("adb")
        if adb:
            adb_thread = threading.Thread(target=adb_monitor,
                                          args=(adb, args.adb_host_port, adb_private_key,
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
            qemu = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=serial_log,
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
        report["launch_error"] = str(error)
        if qemu is not None and qemu.poll() is None:
            qemu.terminate()
            try:
                qemu.wait(timeout=5)
            except subprocess.TimeoutExpired:
                qemu.kill()
                qemu.wait()
    finally:
        adb_stop.set()
        if adb_thread:
            adb_thread.join(timeout=15)

    status = output / "adb-status.json"
    if status.exists():
        try:
            report["adb_observation"] = json.loads(status.read_text())
        except (OSError, json.JSONDecodeError):
            report["adb_observation"] = {"error": "could not parse adb-status.json"}
    report["qmp_socket_collected"] = (output / "qmp-snapshot.json").is_file()
    (output / "result.json").write_text(json.dumps(report, indent=2) + "\n")
    print(f"QEMU observation finished; inspect {serial_path}. "
          "No Android boot success or PS4 hardware equivalence inferred.")


if __name__ == "__main__":
    main()
