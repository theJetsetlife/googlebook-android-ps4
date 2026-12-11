#!/usr/bin/env python3
"""Build and check the PS4 kernel command line (bootargs.txt) for an ENG boot bundle.

  boot28-ps4-bootargs.py build --vbmeta-digest HEX --vbmeta-size N --build-id ID \
      --netconsole-arg 'netconsole=...' [--base FILE] [--system-erofs IMAGE] --out FILE
  boot28-ps4-bootargs.py check FILE [--system-erofs IMAGE]

The shared arguments live in device/sony/ps4/bootargs.base. Per-build values are inputs, so no
addresses or digests are stored in the repository. `check` fails when a required argument is
missing or duplicated, when the init rc path is not where the system image installs it, or when
logging is configured in a way that loses output.
"""
import argparse
import re
import shutil
import subprocess
import sys
from pathlib import Path

DEFAULT_BASE = Path(__file__).resolve().parents[1] / "device/sony/ps4/bootargs.base"
INIT_RC = "/system/etc/init/hw/init.boot28-ps4.rc"
REQUIRED = (
    "androidboot.init_rc", "androidboot.vbmeta.digest", "androidboot.vbmeta.size",
    "androidboot.vbmeta.hash_alg", "gb01.build", "netconsole", "printk.time", "log_buf_len",
    "printk.devkmsg", "ignore_loglevel", "rdinit",
)
SINGLE = ("androidboot.init_rc", "androidboot.vbmeta.digest", "androidboot.vbmeta.size",
          "gb01.build", "netconsole", "rdinit", "mem", "log_buf_len")
DIGEST_RE = re.compile(r"^[0-9a-f]{64}$")
BUILD_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
NETCONSOLE_RE = re.compile(r"^netconsole=\d+@[0-9.]+/[A-Za-z0-9_.-]+,\d+@[0-9.]+/[0-9a-f:]{17}$")


def read_base(path):
    words = []
    for line in Path(path).read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            words.extend(line.split())
    return words


def key_of(word):
    return word.split("=", 1)[0]


def rc_installed(system_erofs, rc_path):
    tool = shutil.which("dump.erofs")
    if tool is None:
        return None
    result = subprocess.run([tool, "--cat", f"--path={rc_path}", str(system_erofs)],
                            capture_output=True)
    return result.returncode == 0 and bool(result.stdout)


def check_words(words, system_erofs=None):
    problems = []
    keys = [key_of(w) for w in words]
    for key in REQUIRED:
        if key not in keys:
            problems.append(f"missing {key}")
    for key in SINGLE:
        if keys.count(key) > 1:
            problems.append(f"duplicate {key}")
    values = {key_of(w): w.split("=", 1)[1] for w in words if "=" in w}
    if values.get("androidboot.init_rc") != INIT_RC:
        problems.append(f"androidboot.init_rc must be {INIT_RC}")
    if "androidboot.vbmeta.digest" in values and not DIGEST_RE.match(values["androidboot.vbmeta.digest"]):
        problems.append("androidboot.vbmeta.digest is not 64 lowercase hex digits")
    if "androidboot.vbmeta.size" in values and not values["androidboot.vbmeta.size"].isdigit():
        problems.append("androidboot.vbmeta.size is not a number")
    if "netconsole" in values and not NETCONSOLE_RE.match("netconsole=" + values["netconsole"]):
        problems.append("netconsole argument is malformed")
    if values.get("printk.time") != "1":
        problems.append("printk.time must be 1 so log lines carry timestamps")
    if values.get("printk.devkmsg") != "on":
        problems.append("printk.devkmsg must be on so userspace logs are not rate limited")
    if system_erofs is not None:
        found = rc_installed(system_erofs, INIT_RC)
        if found is False:
            problems.append(f"{INIT_RC} is not installed in the system image")
    return problems


def build(args):
    if not DIGEST_RE.match(args.vbmeta_digest):
        raise SystemExit("vbmeta digest must be 64 lowercase hex digits")
    if not str(args.vbmeta_size).isdigit():
        raise SystemExit("vbmeta size must be a number")
    if not BUILD_RE.match(args.build_id):
        raise SystemExit("build id may only contain letters, digits, dot, underscore and dash")
    words = read_base(args.base)
    words = [w for w in words if key_of(w) not in
             ("androidboot.vbmeta.digest", "androidboot.vbmeta.size", "gb01.build", "netconsole")]
    words += [f"androidboot.vbmeta.digest={args.vbmeta_digest}",
              f"androidboot.vbmeta.size={args.vbmeta_size}",
              f"gb01.build={args.build_id}", args.netconsole_arg]
    problems = check_words(words, args.system_erofs)
    if problems:
        raise SystemExit("bootargs rejected: " + "; ".join(problems))
    Path(args.out).write_text(" ".join(words))
    return 0


def check(args):
    words = Path(args.file).read_text().split()
    problems = check_words(words, args.system_erofs)
    for problem in problems:
        print("FAIL:", problem)
    print("bootargs OK" if not problems else f"{len(problems)} problem(s)")
    return 1 if problems else 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("--base", default=DEFAULT_BASE)
    b.add_argument("--vbmeta-digest", required=True)
    b.add_argument("--vbmeta-size", required=True)
    b.add_argument("--build-id", required=True)
    b.add_argument("--netconsole-arg", required=True)
    b.add_argument("--system-erofs", type=Path)
    b.add_argument("--out", required=True)
    c = sub.add_parser("check")
    c.add_argument("file")
    c.add_argument("--system-erofs", type=Path)
    args = parser.parse_args(argv)
    return build(args) if args.cmd == "build" else check(args)


if __name__ == "__main__":
    sys.exit(main())
