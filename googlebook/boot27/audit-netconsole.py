#!/usr/bin/env python3
"""Correlate GB01 KMS and early-init warnings across netconsole captures."""
import argparse
import collections
import json
import re
from pathlib import Path

RULES = {
    "bridge_clock_failure": r"clock recovery failed",
    "bridge_enable_reported": r"ps4_bridge: enable ok",
    "bridge_link": r"ps4_bridge: dp link",
    "bridge_mode": r"ps4_bridge: mode ",
    "gpu_msi": r"PS4 GPU IRQ:",
    "gpu_recovery_disabled": r"GPU recovery disabled",
    "atomic_failure": r"failed to set atomic cap|atomic.*(?:not supported|unsupported)",
    "headless": r"headless|no usable display pipelines",
    "framebuffer_error": r"(?:addfb2?|framebuffer|page.?flip|egl.*import).*(?:failed|error|invalid)",
    "compat_bind_denied": r"mount none /oem/.*bind.*Permission denied",
    "drm_debug_denied": r"/sys/module/drm/parameters/debug.*Permission denied",
    "gblog_denied": r"mount vfat .*GBLOG.*Permission denied",
    "sharedsecret_missing": r"Could not find android\.hardware\.security\.sharedsecret\.ISharedSecret/",
    "activity_missing": r"Since 'activity' could not be found",
    "bpf_error": r"BpfLoader.*Error",
    "surfaceflinger_start": r"started service 'surfaceflinger' has pid",
    "bootanim_start": r"started service 'bootanim' has pid",
    "boot_complete_observed": r"\bsys\.boot_completed(?:=|:\s*)1\b",
}
def analyze(paths):
    seen = set()
    events = collections.defaultdict(list)
    exits = collections.Counter()
    for path in paths:
        for n, line in enumerate(path.read_text(errors="replace").splitlines(), 1):
            m = re.match(r"^\[\s*(\d+\.\d+)\]\s*(.*)$", line)
            if not m:
                continue
            t, body = float(m[1]), m[2]
            key = (t, body)
            if key in seen:
                continue
            seen.add(key)
            for name, pat in RULES.items():
                if re.search(pat, body, re.I):
                    events[name].append({"time":t,"file":str(path),"line":n,"message":body})
            x = re.search(r"Service '([^']+)' \(pid \d+\) (received SIG\w+|exited with status \d+)", body)
            if x:
                exits[(x[1], x[2])] += 1
    return {"events": {name: sorted(events[name],key=lambda e:e["time"]) for name in RULES},
            "service_exits": [{"service":s,"reason":r,"count":n} for (s,r),n in exits.most_common()],
            "note": "Missing log evidence is not proof of absent errors; do not combine independent boots."}
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("logs", nargs="+", type=Path)
    p.add_argument("--json", action="store_true")
    a=p.parse_args()
    report=analyze(a.logs)
    if a.json:
        print(json.dumps(report,indent=2))
    else:
        for name, rows in report["events"].items():
            print(f"{name}: {len(rows)}")
            for e in rows[:3]:
                print(f'  {e["time"]:.6f}s {e["file"]}:{e["line"]}: {e["message"]}')
        for e in report["service_exits"]:
            print(f'{e["service"]}: {e["reason"]} x{e["count"]}')
        print(report["note"])
if __name__ == "__main__":
    main()
