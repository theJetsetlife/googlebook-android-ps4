
import copy
import os
import subprocess
import tempfile
import zipfile
from pathlib import Path

from boot28_eng_provenance import (
    EvidenceError, regular_file, sha256,
)

from boot28_eng_apex_signing import (
    PACKAGES, TOOL_RECORD, manifest_identity,
    verify_signed_apexes,
)

ADB_SOURCE = "system/apex/com.android.adbd.capex"
ADB_DESTINATION = "system/apex/com.google.android.adbd.apex"

LABELS = {
    "runtime_apex": "com.android.runtime",
    ADB_DESTINATION: "com.android.adbd",
}


def require(condition, message):
    if not condition:
        raise EvidenceError(message)


def signed_mode(evidence):
    for name in (TOOL_RECORD, "signed-apex"):
        path = evidence.evidence_dir / name

        if path.exists() or path.is_symlink():
            return True

    return False


def signed_record(evidence, verified, label, source):
    require(label in LABELS, "Unexpected signed APEX label")

    name = LABELS[label]
    record = verified["packages"][name]

    path = regular_file(
        evidence.evidence_dir,
        "signed-apex/" + name + ".apex",
    )

    require(
        Path(source).absolute() == path,
        "Verified signed derivative required: " + label,
    )

    expected_source = (
        "target/product/ps4/" + PACKAGES[name][0]
    )

    require(
        record["source_out_path"] == expected_source,
        "Incorrect original APEX source",
    )

    original = evidence.require_artifact(expected_source)

    require(
        sha256(original) == record["source_sha256"],
        "Original compiled APEX changed",
    )

    require(
        sha256(path) == record["signed_sha256"],
        "Signed APEX changed",
    )

    require(
        record["destination"] == PACKAGES[name][1],
        "Incorrect signed APEX destination",
    )

    return {
        "kind": "signed-apex",
        "source_out_path": expected_source,
        "sha256": record["source_sha256"],
        "signed_sha256": record["signed_sha256"],
        "package": name,
        "destination": record["destination"],
        "signed_provenance_sha256": sha256(
            regular_file(
                evidence.evidence_dir,
                "signed-apex/signed-apex.json",
            )
        ),
    }


def verify_signed_inputs(evidence, inputs):
    verified = verify_signed_apexes(evidence)

    for label, name in LABELS.items():
        source = (
            evidence.evidence_dir
            / "signed-apex"
            / (name + ".apex")
        )

        expected = signed_record(
            evidence, verified, label, source
        )

        require(
            inputs.get(label) == expected,
            "Missing or invalid signed APEX provenance: "
            + label,
        )

    for label in inputs:
        if label.startswith("system/apex/"):
            require(
                label == ADB_DESTINATION,
                "Unexpected additional APEX destination: "
                + label,
            )

    return verified


def readback_directory(image):
    # The system stage can leave its output directory root-owned while the
    # signing stage runs unprivileged, so use the nearest writable parent.
    for candidate in Path(image).parents:
        if os.access(candidate, os.W_OK | os.X_OK):
            return candidate

    return Path(tempfile.gettempdir())


def verify_system_readback(image, verified):
    with tempfile.TemporaryDirectory(
        prefix="boot28-apex-readback-",
        dir=readback_directory(image),
    ) as directory:

        result = subprocess.run(
            [
                "/usr/bin/fsck.erofs",
                "--extract=" + directory,
                "--no-preserve",
                str(image),
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )

        require(
            result.returncode == 0,
            "System EROFS readback failed:\n"
            + result.stdout[-3000:],
        )

        root = Path(directory)
        apexdir = root / "system/apex"

        require(
            apexdir.is_dir(),
            "Missing system APEX directory",
        )

        found = {
            name: []
            for name in PACKAGES
        }

        for path in sorted(apexdir.iterdir()):
            if path.suffix not in (".apex", ".capex"):
                continue

            require(
                path.is_file() and not path.is_symlink(),
                "Unexpected APEX filesystem object",
            )

            with zipfile.ZipFile(path) as package:
                names = package.namelist()

                require(
                    len(names) == len(set(names)),
                    "Duplicate APEX archive entries",
                )

                name, version = manifest_identity(
                    package.read("apex_manifest.pb")
                )

            if name not in found:
                continue

            found[name].append(
                path.relative_to(root).as_posix()
            )

            record = verified["packages"][name]

            require(
                version == record["version"],
                "Deployed APEX version mismatch",
            )

            require(
                sha256(path) == record["signed_sha256"],
                "Deployed signed APEX checksum mismatch",
            )

        for name, (_, destination) in PACKAGES.items():
            require(
                found[name] == [destination],
                "Missing or duplicate deployed APEX: " + name,
            )

        require(
            not (root / ADB_SOURCE).exists(),
            "Native CAPEX incorrectly retained beside Ruby ADB",
        )


def legacy_policy(policy):
    require(
        policy.get("format")
        == "BOOT28-ENG-component-policy-v2",
        "Signed assembly requires component policy v2",
    )

    converted = copy.deepcopy(policy)
    files = converted["system_files"]

    require(
        ADB_SOURCE not in files,
        "CAPEX installation prohibited",
    )

    require(
        files.get(ADB_DESTINATION)
        == {"operation": "replace"},
        "ADB replacement policy required",
    )

    files[ADB_SOURCE] = files.pop(ADB_DESTINATION)

    converted["format"] = "BOOT28-ENG-component-policy-v1"

    return converted


def rewrite_system_command(command, evidence_dir):
    updated = list(command)
    evidence_dir = Path(evidence_dir)

    signed = evidence_dir / "signed-apex"

    require(
        updated.count("--runtime-apex") == 1,
        "Unexpected runtime APEX command",
    )

    index = updated.index("--runtime-apex") + 1

    updated[index] = str(
        signed / "com.android.runtime.apex"
    )

    matches = [
        index
        for index, value in enumerate(updated)
        if value.startswith(ADB_SOURCE + "=")
    ]

    require(
        len(matches) == 1,
        "Unexpected native ADB planner command",
    )

    index = matches[0]

    require(
        index > 0
        and updated[index - 1] == "--replace-file",
        "ADB must be replaced rather than added",
    )

    updated[index] = (
        ADB_DESTINATION + "="
        + str(signed / "com.android.adbd.apex")
    )

    return updated
