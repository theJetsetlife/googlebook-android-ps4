#!/usr/bin/env python3
"""Read Soong error actions in the selected Ninja target closure without building."""

import argparse
import json
from pathlib import Path
import re
import subprocess


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout", type=Path)
    parser.add_argument("targets", nargs="+")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    checkout = args.checkout.resolve()
    graph = checkout / "out/combined-aosp_cf_x86_64_pc.ninja"
    assert graph.is_file(), graph
    ninja = checkout / "prebuilts/build-tools/linux-x86/bin/ninja"

    # Ninja's commands tool walks the requested target closure, including
    # actions whose outputs already exist. Unlike missing files on disk,
    # Soong Error actions represent unresolved graph dependencies.
    cmd = [str(ninja), "-f", str(graph), "-t", "commands", *args.targets]
    diagnostics = set()
    unexpected_errors = set()
    action_count = 0
    with subprocess.Popen(cmd, cwd=checkout, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, text=True) as process:
        for line in process.stdout:
            action_count += 1
            if "missing dependencies:" in line and "&& false" in line:
                match = re.search(r"module (\S+) missing dependencies: (.*?)['\s]*&& false", line)
                if match:
                    diagnostics.add((match.group(1), match.group(2)))
                else:
                    unexpected_errors.add(line.strip())
        stderr = process.stderr.read()
        code = process.wait()
    if code or action_count == 0:
        raise SystemExit(f"Ninja graph query failed ({code}, {action_count} actions): {stderr}")

    report = {
        "scope": "Selected target closure in generated Ninja graph; no actions executed",
        "checkout": str(checkout),
        "graph": str(graph),
        "targets": args.targets,
        "action_count": action_count,
        "missing_dependency_diagnostics": [
            {"module": module, "dependencies": detail}
            for module, detail in sorted(diagnostics)
        ],
        "unparsed_error_actions": sorted(unexpected_errors),
    }
    args.output.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({"actions": action_count, "missing_diagnostics": len(diagnostics),
                      "unparsed_errors": len(unexpected_errors), "report": str(args.output)}))


if __name__ == "__main__":
    main()
