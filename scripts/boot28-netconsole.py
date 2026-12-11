#!/usr/bin/env python3
"""Build the kernel netconsole boot argument and run the matching UDP listener.

The BOOT28 kernel has NETCONSOLE, NETPOLL and the Marvell Yukon 2 driver built in, so the
argument is the whole kernel-side change. Addresses are inputs; none are stored in the repository.

  boot28-netconsole.py arg  --ps4-ip IP --host-ip IP --host-mac MAC [--dev eth0]
  boot28-netconsole.py listen [--port 6666] [--out FILE]
"""
import argparse
import datetime
import ipaddress
import re
import socket
import sys

MAC_RE = re.compile(r"^[0-9a-fA-F]{2}(:[0-9a-fA-F]{2}){5}$")
DEV_RE = re.compile(r"^[A-Za-z0-9_.-]{1,15}$")


def build_arg(ps4_ip, host_ip, host_mac, dev="eth0", ps4_port=6665, host_port=6666):
    """Return `netconsole=<src-port>@<src-ip>/<dev>,<tgt-port>@<tgt-ip>/<tgt-mac>`."""
    ps4 = ipaddress.IPv4Address(ps4_ip)
    host = ipaddress.IPv4Address(host_ip)
    if ps4 == host:
        raise ValueError("PS4 and host addresses must differ")
    if not MAC_RE.match(host_mac):
        raise ValueError("host MAC must look like aa:bb:cc:dd:ee:ff")
    if not DEV_RE.match(dev):
        raise ValueError("invalid device name")
    for port in (ps4_port, host_port):
        if not 1 <= port <= 65535:
            raise ValueError("port out of range")
    return f"netconsole={ps4_port}@{ps4}/{dev},{host_port}@{host}/{host_mac.lower()}"


BOOT_START_RE = re.compile(rb"\[ *0\.000000\] Linux version")


def mark_boot_starts(data, now, boot_number):
    """Insert a banner before each kernel start in `data`; return (data, boot_number).

    A PS4 that reboots or loops keeps sending to the same file, so the banner is what lets a
    reader tell one boot from the next.
    """
    out = []
    cursor = 0
    for match in BOOT_START_RE.finditer(data):
        line_start = data.rfind(b"\n", 0, match.start()) + 1
        boot_number += 1
        stamp = now.strftime("%Y-%m-%d %H:%M:%S")
        out.append(data[cursor:line_start])
        out.append(f"===== boot {boot_number} began, received {stamp} =====\n".encode())
        cursor = line_start
    out.append(data[cursor:])
    return b"".join(out), boot_number


def listen(port, out):
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind(("0.0.0.0", port))
    sink = open(out, "ab", buffering=0) if out else None
    boot_number = 0
    try:
        while True:
            data, addr = sock.recvfrom(4096)
            data, boot_number = mark_boot_starts(data, datetime.datetime.now(), boot_number)
            if sink:
                sink.write(data)
            sys.stdout.buffer.write(data)
            sys.stdout.buffer.flush()
    except KeyboardInterrupt:
        pass


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("arg")
    a.add_argument("--ps4-ip", required=True)
    a.add_argument("--host-ip", required=True)
    a.add_argument("--host-mac", required=True)
    a.add_argument("--dev", default="eth0")
    l = sub.add_parser("listen")
    l.add_argument("--port", type=int, default=6666)
    l.add_argument("--out")
    args = ap.parse_args(argv)
    if args.cmd == "arg":
        try:
            print(build_arg(args.ps4_ip, args.host_ip, args.host_mac, args.dev))
        except ValueError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
        return 0
    listen(args.port, args.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
