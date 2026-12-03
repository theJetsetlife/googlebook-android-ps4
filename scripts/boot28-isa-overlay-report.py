#!/usr/bin/env python3
"""Recompute boot dependency closures after applying an audited ELF overlay."""

from __future__ import annotations

import argparse
import importlib.util
import json
from pathlib import Path


def load_json(path: Path) -> dict:
    return json.loads(path.read_text())


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-report", required=True, type=Path)
    parser.add_argument("--overlay-report", required=True, type=Path)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()

    audit_path = Path(__file__).with_name("boot28-isa-audit.py")
    spec = importlib.util.spec_from_file_location("boot28_isa_audit", audit_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot import dependency resolver from {audit_path}")
    audit = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(audit)

    base = load_json(args.base_report)
    overlay = load_json(args.overlay_report)
    manifest = load_json(args.manifest)
    binaries = base["binaries"]
    changed_paths: set[str] = set()
    changes = []

    for artifact in manifest["artifacts"]:
        image_path = artifact["image_path"]
        if image_path == "/init":
            continue
        candidates = [path for path in binaries if path.endswith(image_path)]
        if len(candidates) != 1:
            raise ValueError(f"expected one base ELF for {image_path}, found {candidates}")
        base_path = candidates[0]
        overlay_matches = [
            (path, record)
            for path, record in overlay["binaries"].items()
            if record.get("sha256") == artifact["sha256"]
        ]
        if len(overlay_matches) != 1:
            raise ValueError(f"expected one overlay ELF for {image_path}, found {len(overlay_matches)}")
        overlay_path, replacement = overlay_matches[0]
        old_record = binaries[base_path]
        replacement = dict(replacement)
        replacement["path"] = base_path
        replacement["component"] = "system"
        binaries[base_path] = replacement
        changed_paths.add(base_path)
        changes.append({
            "image_path": image_path,
            "report_path": base_path,
            "old_sha256": old_record.get("sha256"),
            "new_sha256": replacement.get("sha256"),
            "overlay_source": overlay_path,
        })

    first_stage = next(a for a in manifest["artifacts"] if a["image_path"] == "/init")
    first_matches = [
        (path, record)
        for path, record in overlay["binaries"].items()
        if record.get("sha256") == first_stage["sha256"]
    ]
    if len(first_matches) != 1:
        raise ValueError(f"expected one first-stage init in overlay, found {len(first_matches)}")
    source_path, record = first_matches[0]
    first_stage_record = dict(record)
    first_stage_record["path"] = "/candidate-remediated/ramdisk/init"
    first_stage_record["component"] = "ramdisk"
    first_stage_path = first_stage_record["path"]
    binaries[first_stage_path] = first_stage_record
    changed_paths.add(first_stage_path)

    closure_report = audit.build_dependency_report(binaries, base.get("init_rc_seeds", []))
    affected = {
        seed: closure
        for seed, closure in closure_report["seeds"].items()
        if seed in changed_paths or changed_paths.intersection(closure.get("binaries", []))
    }
    critical_paths = {
        first_stage_path,
        next(change["report_path"] for change in changes if change["image_path"] == "/system/bin/init"),
        next(change["report_path"] for change in changes if change["image_path"] == "/system/bin/secilc"),
    }
    critical = {}
    summaries = {}
    for seed, closure in affected.items():
        unresolved = sum(not edge.get("resolved") for edge in closure.get("edges", []))
        changed_binaries = sorted(changed_paths.intersection(closure.get("binaries", [])))
        summaries[seed] = {
            "priority": closure.get("priority"),
            "reason": closure.get("reason"),
            "binary_count": closure.get("binary_count"),
            "unresolved_edge_count": unresolved,
            "changed_binaries": changed_binaries,
        }
        if seed in critical_paths:
            critical[seed] = {**closure, "unresolved_edge_count": unresolved}

    result = {
        "candidate": manifest.get("candidate_base"),
        "base_report": str(args.base_report),
        "base_schema": base.get("schema"),
        "base_binary_count": base.get("binary_count"),
        "overlay_report": str(args.overlay_report),
        "overlay_binary_count": overlay.get("binary_count"),
        "changed_artifacts": changes,
        "first_stage_init": {
            "sha256": first_stage_record.get("sha256"),
            "path": first_stage_path,
            "needed": first_stage_record.get("needed", []),
            "interpreter": first_stage_record.get("interpreter"),
        },
        "affected_closure_count": len(affected),
        "affected_closure_summaries": summaries,
        "critical_dependency_closures": critical,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n")
    unresolved = sum(value["unresolved_edge_count"] for value in summaries.values())
    critical_unresolved = sum(value["unresolved_edge_count"] for value in critical.values())
    print(f"wrote {args.output}; affected closures={len(summaries)}, critical closures={len(critical)}, "
          f"critical unresolved edges={critical_unresolved}, all affected unresolved edges={unresolved}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
