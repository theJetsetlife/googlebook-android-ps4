"""Jaguar-native code inside the Google APEX packages of the system image.

The donor's Google APEXes carry x86-64 code built for CPUs with BMI2 and AVX2 (the ART runtime alone holds
about eight thousand BMI2 instructions). The PlayStation 4's Jaguar cores have neither, so every such
instruction trapped into the kernel emulator in every Java process. The static recompiler already rewrites the
system partition; this module applies the same rewriter to the native code inside each APEX payload:

1. extract the payload of every Google APEX in system/apex,
2. scan it with boot28_static_recompile.find_targets (modules that check their own integrity, such as the
   FIPS BoringSSL, are left out by the scanner and never rewritten),
3. rewrite every file that holds sites, and
4. return the replacements so the package is repacked once, together with any BoringSSL replacement, and
   signed with its BOOT28 engineering key.

Packages built from source for Jaguar (runtime, adbd) and packages without an EROFS payload are recorded as
skipped with the reason.
"""

import json
import subprocess
import zipfile
from pathlib import Path

import boot28_static_recompile as recompile

FORMAT = "BOOT28-ENG-apex-jaguar-v1"

# Packages left as they are, with the reason recorded in the ledger.
SKIPPED = {
    "com.android.runtime.apex": "built from source for Jaguar by the runtime APEX stage",
    "com.google.android.adbd.apex": "built from source for Jaguar by the adbd APEX stage",
    "com.android.apex.cts.shim.apex": "CTS shim with no native payload",
}


def extract_payload(apex, destination, fsck_erofs):
    """Extract the EROFS payload of `apex` into `destination`; return False when the payload is not EROFS."""
    destination.mkdir(parents=True)
    image = destination.parent / (destination.name + ".img")
    with zipfile.ZipFile(apex) as archive, archive.open("apex_payload.img") as source, \
            open(image, "wb") as target:
        while True:
            block = source.read(1 << 20)
            if not block:
                break
            target.write(block)
    try:
        with open(image, "rb") as stream:
            stream.seek(1024)
            if stream.read(4) != b"\xe2\xe1\xf5\xe0":
                return False
        result = subprocess.run([str(fsck_erofs), "--extract=" + str(destination), str(image)],
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        if result.returncode != 0:
            raise SystemExit("Cannot extract the payload of " + apex.name + ":\n" + result.stdout[-2000:])
        return True
    finally:
        image.unlink()


def plan_package(apex, scratch, fsck_erofs, jobs, cas):
    """Rewrite the native code of one APEX.

    Returns (replacements {payload path: rewritten file}, record). An empty replacement map means the payload
    holds no BMI2 or AVX2 sites."""
    name = apex.name
    if name in SKIPPED:
        return {}, {"apex": "system/apex/" + name, "status": "skipped", "reason": SKIPPED[name]}
    work = scratch / name[: -len(".apex")]
    payload = work / "payload"
    if not extract_payload(apex, payload, fsck_erofs):
        return {}, {"apex": "system/apex/" + name, "status": "skipped", "reason": "payload is not EROFS"}
    found = recompile.find_targets(payload, jobs, cas.scan_dir if cas else None)
    unmodified = recompile.integrity_checked_modules(payload)
    if not found:
        return {}, {"apex": "system/apex/" + name, "status": "no_sites",
                    "unmodified_integrity_modules": sorted(unmodified)}
    rewritten = work / "rewritten"
    rewritten.mkdir()
    items = [(payload / relative,
              rewritten / (recompile.scratch_name(relative) + ".jaguar"),
              rewritten / (recompile.scratch_name(relative) + ".isa-rewrite.json"))
             for relative in sorted(found)]
    reports = recompile.rewrite_many(items, jobs, cas)
    replacements, entries = {}, []
    for (source, output, _), relative in zip(items, sorted(found)):
        report = reports[str(source)]
        if report.get("output_sha256") != recompile.sha256(output):
            raise SystemExit("Rewritten APEX file does not match its report: %s:%s" % (name, relative))
        entry = recompile.ledger_entry(relative, report, "rewritten")
        if entry["remaining_bmi2"]:
            raise SystemExit("Static recompile left BMI2 instructions in %s:%s" % (name, relative))
        replacements[relative] = output
        entries.append(entry)
    record = {
        "apex": "system/apex/" + name,
        "status": "rewritten",
        "ledger": recompile.make_ledger(name, entries, unmodified),
    }
    return replacements, record


def make_ledger(records):
    rewritten = [r for r in records if r["status"] == "rewritten"]
    return {
        "format": FORMAT,
        "packages": records,
        "summary": {
            "packages_rewritten": len(rewritten),
            "files_rewritten": sum(len(r["ledger"]["files"]) for r in rewritten),
            "sites_found": sum(r["ledger"]["summary"]["sites_found"] for r in rewritten),
            "left_for_emulator": sum(r["ledger"]["summary"]["left_for_emulator"] for r in rewritten),
            "remaining_bmi2": sum(r["ledger"]["summary"]["remaining_bmi2"] for r in rewritten),
        },
        "engineering_signed": True,
        "production_release": False,
    }


def write_ledger(path, records):
    path.write_text(json.dumps(make_ledger(records), indent=1, sort_keys=True) + "\n")
    path.chmod(0o644)
