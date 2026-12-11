#!/usr/bin/env python3
"""Inventory every init service and VINTF HAL in unpacked Android partition trees.

For each `service` block in the .rc files it records the executable, class, user, flags that decide
how a failure propagates (oneshot, disabled, critical, reboot_on_failure, updatable), the AIDL/HIDL
interface it publishes, and the shared libraries the executable needs. Each service is then tagged
with the platform dependency it implies for the PlayStation 4 (Jaguar CPU, Aeolia/Belize/Baikal
southbridge, GCN GPU), so the integration work can be ordered by how badly a failure hurts boot.

usage: boot28-service-inventory.py --root NAME=DIR [--root NAME=DIR ...] --json-out FILE --md-out FILE
"""
import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from xml.etree import ElementTree

# Ordered rules: first match wins. (tag, regex over "name path needed-libs interface")
CLASSIFIERS = (
    ("chromeos-ec", r"cros_ec|ec-executor|ec_battery|timberslide|ish\b|cros_ish|cros_fp|ec-battery"),
    ("camera", r"camera|cros_ml|libcros_ml"),
    ("chromeos-platform", r"misctrl|bert_collector|futility|gbb|chromeos|cros_|suspend_notification|google\.desktop|desktop\.power"),
    ("graphics", r"hwc|composer|gralloc|allocator|surfaceflinger|drm|mapper|egl|vulkan|angle"),
    ("audio", r"audio|alsa|tinyalsa|dras"),
    ("bluetooth", r"bluetooth|bt_|btservice|\.bt\b"),
    ("wifi-net", r"wifi|wpa|hostapd|netd|dhcp|ot-daemon|tether|netutils"),
    ("power-thermal", r"health|charger|thermal|power|suspend|battery|fan|thermalservice"),
    ("sensors-input", r"sensor|input|uhid|keyboard|gesture|touch|hid"),
    ("storage", r"vold|fsck|mkfs|storaged|fuse|exfat|f2fs|ext4|dm-"),
    ("security-keys", r"keymint|keystore|gatekeeper|weaver|tpm|confirmationui|identity|secretkeeper|authgraph|rkp"),
    ("usb", r"usb|adb|mtp"),
    ("tracing-debug", r"traced|perfetto|logd|logcat|tombstone|debuggerd|statsd|dumpstate"),
)

OPTION_FLAGS = ("oneshot", "disabled", "critical", "console", "updatable", "sigstop", "enter_namespace")


def parse_rc(text):
    """Yield service dicts from one .rc file."""
    services, current = [], None
    triggers = []
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].rstrip()
        if not line.strip():
            continue
        indented = raw[:1] in (" ", "\t")
        words = line.split()
        if not indented:
            current = None
            if words[0] == "service" and len(words) >= 3:
                current = {"name": words[1], "path": words[2], "args": words[3:], "flags": [],
                           "options": {}}
                services.append(current)
            elif words[0] == "on":
                current = {"_trigger": " ".join(words[1:])}
            continue
        if current is None:
            continue
        if "_trigger" in current:
            if words[0] in ("start", "stop", "restart") and len(words) > 1:
                triggers.append({"action": words[0], "service": words[1], "on": current["_trigger"]})
            if words[0] == "setprop" and words[1:2] == ["ctl.start"] and len(words) > 2:
                triggers.append({"action": "start", "service": words[2], "on": current["_trigger"]})
            continue
        key, value = words[0], " ".join(words[1:])
        if key in OPTION_FLAGS:
            current["flags"].append(key)
        elif key == "reboot_on_failure":
            current["flags"].append("reboot_on_failure")
            current["options"][key] = value
        elif key in ("class", "user", "group", "interface", "seclabel", "capabilities", "file",
                     "ioprio", "task_profiles", "socket", "oom_score_adjust", "priority"):
            current["options"].setdefault(key, [])
            current["options"][key].append(value)
    return services, triggers


def needed_libs(path):
    tool = shutil.which("readelf") or shutil.which("llvm-readelf")
    if not tool or not path.is_file() or path.is_symlink():
        return []
    try:
        out = subprocess.run([tool, "-d", str(path)], capture_output=True, text=True,
                             timeout=30).stdout
    except (OSError, subprocess.TimeoutExpired):
        return []
    return re.findall(r"\(NEEDED\)\s+Shared library: \[([^\]]+)\]", out)


def vintf_hals(root):
    hals = []
    for manifest in list(root.glob("etc/vintf/manifest*.xml")) + list(root.glob("etc/vintf/manifest/*.xml")):
        try:
            tree = ElementTree.parse(manifest)
        except (ElementTree.ParseError, OSError):
            continue
        for hal in tree.getroot().findall("hal"):
            name = hal.findtext("name")
            fqs = [f"{i.findtext('name')}/{i.findtext('instance')}"
                   for iface in hal.findall("interface") for i in [iface]
                   ] + [f"{hal.findtext('name')}/{inst.text}" for inst in hal.iter("fqname")]
            hals.append({"name": name, "format": hal.get("format"), "manifest": str(manifest.name),
                         "instances": sorted(set(fqs))})
    return hals


def classify(record):
    blob = " ".join([record["name"], record["path"], " ".join(record["needed"]),
                     " ".join(record["options"].get("interface", []))]).lower()
    for tag, pattern in CLASSIFIERS:
        if re.search(pattern, blob):
            return tag
    return "unclassified"


def failure_impact(record):
    flags = set(record["flags"])
    klass = " ".join(record["options"].get("class", []))
    if "critical" in flags or "reboot_on_failure" in flags:
        return "boot-fatal"
    if "oneshot" in flags or "disabled" in flags:
        return "one-shot"
    if "core" in klass.split():
        return "restart-loop-core"
    return "restart-loop"


def attach_started_by(services, triggers):
    started_by = {}
    for trigger in triggers:
        started_by.setdefault(trigger["service"], []).append(
            f"{trigger['action']} on {trigger['on']}")
    for service in services:
        service["started_by"] = started_by.get(service["name"], [])


def scan_root(name, root):
    services, triggers = [], []
    seen = set()
    for rc in sorted(root.rglob("*.rc")):
        if "/etc/init" not in rc.as_posix():
            continue
        try:
            parsed, trig = parse_rc(rc.read_text(errors="replace"))
        except OSError:
            continue
        triggers += [dict(t, file=rc.name, partition=name) for t in trig]
        for svc in parsed:
            key = (svc["name"], svc["path"])
            if key in seen:
                continue
            seen.add(key)
            svc["rc"] = rc.name
            svc["partition"] = name
            exe = root / svc["path"].lstrip("/")
            # service paths are device paths; map /system, /vendor onto the tree being scanned
            if not exe.exists():
                parts = svc["path"].lstrip("/").split("/", 1)
                exe = root / (parts[1] if len(parts) > 1 else parts[0])
            svc["exists"] = exe.is_file()
            svc["needed"] = needed_libs(exe)
            svc["tag"] = classify(svc)
            svc["failure_impact"] = failure_impact(svc)
            services.append(svc)
    return services, triggers, vintf_hals(root)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", action="append", required=True, metavar="NAME=DIR")
    parser.add_argument("--json-out", type=Path, required=True)
    parser.add_argument("--md-out", type=Path, required=True)
    args = parser.parse_args()

    all_services, all_triggers, all_hals = [], [], []
    for item in args.root:
        name, _, directory = item.partition("=")
        base = Path(directory)
        if not base.is_dir():
            sys.exit("not a directory: " + directory)
        services, triggers, hals = scan_root(name, base)
        all_services += services
        all_triggers += triggers
        all_hals += [dict(h, partition=name) for h in hals]

    attach_started_by(all_services, all_triggers)

    args.json_out.write_text(json.dumps(
        {"services": all_services, "hals": all_hals, "triggers": all_triggers}, indent=1, sort_keys=True))

    by_tag = {}
    for svc in all_services:
        by_tag.setdefault(svc["tag"], []).append(svc)
    lines = ["# Service inventory", "",
             f"{len(all_services)} init services, {len(all_hals)} VINTF HAL entries.", "",
             "| Tag | Services | Boot-fatal | Core restart loop | Missing executable |",
             "| --- | ---: | ---: | ---: | ---: |"]
    for tag in sorted(by_tag, key=lambda t: -len(by_tag[t])):
        group = by_tag[tag]
        lines.append("| %s | %d | %d | %d | %d |" % (
            tag, len(group),
            sum(s["failure_impact"] == "boot-fatal" for s in group),
            sum(s["failure_impact"] == "restart-loop-core" for s in group),
            sum(not s["exists"] for s in group)))
    for tag in sorted(by_tag, key=lambda t: -len(by_tag[t])):
        lines += ["", f"## {tag}", "", "| Service | Partition | Executable | Class | Flags | Impact | Started by |",
                  "| --- | --- | --- | --- | --- | --- | --- |"]
        for s in sorted(by_tag[tag], key=lambda s: s["name"]):
            lines.append("| %s | %s | `%s`%s | %s | %s | %s | %s |" % (
                s["name"], s["partition"], s["path"], "" if s["exists"] else " (absent)",
                ",".join(s["options"].get("class", [])) or "-", ",".join(s["flags"]) or "-",
                s["failure_impact"], "; ".join(s["started_by"][:2]) or "-"))
    args.md_out.write_text("\n".join(lines) + "\n")
    print("services=%d hals=%d tags=%d" % (len(all_services), len(all_hals), len(by_tag)))


if __name__ == "__main__":
    main()
