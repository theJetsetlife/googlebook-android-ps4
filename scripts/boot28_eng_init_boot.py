"""Verified ENG init_boot ramdisk integration."""

import json
from pathlib import Path

from boot28_eng_provenance import (
    EngEvidence,
    EvidenceError,
    regular_file,
    sha256,
)

from boot28_eng_ramdisk import inventory_ramdisk

from boot28_eng_ramdisk_archive import (
    decode_image,
    parse_cpio,
    verify_archive,
)

PREFIX = "target/product/ps4/"
MARKER = "boot28-debug-enable"

MARKER_CONTENT = b"BOOT28-PS4-ENG-EARLY-DIAGNOSTICS-v1\n"


def require(condition, message):
    if not condition:
        raise EvidenceError(message)


def verify_inputs(args):
    evidence = EngEvidence(
        args.aosp_out,
        args.build_evidence,
    )

    image = evidence.require_artifact(
        PREFIX + "ramdisk.img"
    )

    init = evidence.require_artifact(
        PREFIX + "ramdisk/init"
    )

    marker = evidence.require_artifact(
        PREFIX + "ramdisk/" + MARKER
    )

    require(
        evidence.require_source(args.init_binary) == init,
        "Incorrect ENG first-stage init source",
    )

    require(
        marker.read_bytes() == MARKER_CONTENT,
        "Incorrect ENG debug activation marker",
    )

    inventory_path = regular_file(
        evidence.evidence_dir,
        "ramdisk-inventory.json",
    )

    recorded = json.loads(inventory_path.read_text())

    current = inventory_ramdisk(
        init.parent,
        image,
    )

    current.update(
        verify_archive(
            current,
            image,
            image.parent / "ramdisk_node_list",
        )
    )

    require(
        current == recorded,
        "Compiled ramdisk differs from recorded inventory",
    )

    require(
        recorded["archive_contents_verified"] is True,
        "Unverified ENG ramdisk archive",
    )

    archive = recorded["archive_entries"]

    compiled_files = {}

    for relative in sorted(NATIVE_FILES):
        path = evidence.require_artifact(
            PREFIX + "ramdisk/" + relative
        )

        require(
            archive.get(relative, {}).get("sha256")
            == sha256(path),
            f"Native ramdisk artifact mismatch: {relative}",
        )

        compiled_files[relative] = sha256(path)

    properties = verify_native_boot_properties(
        (init.parent / "system/etc/ramdisk/build.prop").read_bytes()
    )

    require(
        archive["init"]["sha256"] == sha256(init),
        "Packaged first-stage init differs from compilation",
    )

    require(
        archive[MARKER]["kind"] == "file"
        and archive[MARKER]["sha256"] == sha256(marker),
        "Missing packaged ENG debug activation marker",
    )

    policy_path = Path(
        args.ruby_retention_policy
    ).expanduser().absolute()

    require(
        policy_path.is_file()
        and not policy_path.is_symlink(),
        "Missing explicit Ruby retention policy",
    )

    policy = json.loads(policy_path.read_text())

    require(
        policy.get("format")
        == "BOOT28-Ruby-ramdisk-retention-v1",
        "Invalid Ruby retention policy format",
    )

    require(
        policy.get("retained_entries") == {}
        and policy.get("strategy") == "complete-native-eng-ramdisk",
        "Only complete native ENG ramdisk packaging is accepted",
    )

    source_hash = sha256(
        Path(args.source_init_boot)
    )

    require(
        source_hash == policy["source_init_boot_sha256"],
        "Retention policy refers to another Ruby init_boot",
    )

    return {
        "build_variant": "eng",
        "configuration": evidence.configuration,
        "out_dir": str(evidence.out_dir),
        "evidence_dir": str(evidence.evidence_dir),
        "compiled_ramdisk": str(image),
        "compiled_ramdisk_sha256": sha256(image),
        "compiled_init_sha256": sha256(init),
        "compiled_ramdisk_files": compiled_files,
        "compiled_ramdisk_properties": properties,
        "activation_marker_sha256": sha256(marker),
        "ramdisk_inventory_sha256": sha256(inventory_path),
        "artifact_inventory_sha256": sha256(
            regular_file(
                evidence.evidence_dir,
                "artifact-sha256.txt",
            )
        ),
        "source_init_boot_sha256": source_hash,
        "retention_policy_sha256": sha256(policy_path),
        "retained_entries": policy["retained_entries"],
        "compiled_artifact_fallback_allowed": False,
    }


def raw_entries(data):
    # Validate paths, metadata and archive structure first.
    parse_cpio(data)

    records = []
    offset = 0

    while offset + 110 <= len(data):
        start = offset
        header = data[offset:offset + 110]

        fields = [
            int(header[6 + i * 8:14 + i * 8], 16)
            for i in range(13)
        ]

        name_start = offset + 110
        name_end = name_start + fields[11]

        name = data[
            name_start:name_end - 1
        ].decode("utf-8")

        payload_start = (name_end + 3) & ~3
        payload_end = payload_start + fields[6]
        offset = (payload_end + 3) & ~3

        raw = data[start:offset]

        if name == "TRAILER!!!":
            return records, raw

        records.append((name, raw))

    raise EvidenceError("Missing CPIO trailer")


def merge_ramdisks(original, compiled, retention):
    base = parse_cpio(original)
    native = parse_cpio(compiled)

    require(
        base.get("init", {}).get("kind") == "file",
        "Original Ruby init is missing",
    )

    require(
        native.get("init", {}).get("kind") == "file",
        "Compiled ENG init is missing",
    )

    require(
        native.get(MARKER, {}).get("kind") == "file",
        "Compiled ENG marker is missing",
    )

    require(
        native.get("debug_ramdisk", {}).get("kind")
        == "directory",
        "Compiled debug ramdisk mount point is missing",
    )

    inherited = {
        name: record
        for name, record in base.items()
        if name not in native
    }

    require(
        inherited == retention,
        "Ruby-only archive entries differ from retention policy: "
        f"actual={sorted(inherited)}; "
        f"approved={sorted(retention)}",
    )

    # Do not silently replace shared configuration files.
    # Only root init is explicitly authorized to change.
    for name in set(base) & set(native):
        if name == "init":
            continue

        require(
            base[name] == native[name],
            f"Unresolved shared ramdisk entry conflict: {name}",
        )

    native_raw, trailer = raw_entries(compiled)
    ruby_raw, _ = raw_entries(original)

    output = bytearray()

    for name, raw in native_raw:
        output.extend(raw)

    for name, raw in ruby_raw:
        if name in inherited:
            output.extend(raw)

    output.extend(trailer)
    output.extend(b"\0" * (-len(output) % 512))

    final = parse_cpio(bytes(output))

    expected = dict(native)
    expected.update(inherited)

    require(
        final == expected,
        "Merged ramdisk inventory mismatch",
    )

    return bytes(output), {
        "compiled_entries": sorted(native),
        "inherited_ruby_entries": inherited,
        "final_archive_entries": final,
        "historical_debug_overrides_allowed": False,
        "archive_contents_verified": True,
    }


NATIVE_FILES = {
    "init",
    "system/bin/snapuserd_ramdisk",
    "system/bin/toolbox_ramdisk",
    "system/etc/init/snapuserd.rc",
    "system/etc/ramdisk/build.prop",
}


def verify_native_boot_properties(data):
    values = {}

    for line in data.decode("utf-8").splitlines():
        line = line.strip()

        if not line or line.startswith("#") or "=" not in line:
            continue

        key, value = map(str.strip, line.split("=", 1))

        if key not in (
            "ro.bootimage.build.type",
            "ro.build.type",
        ):
            continue

        require(
            key not in values,
            f"Duplicate ramdisk property: {key}",
        )

        values[key] = value

    require(
        values.get("ro.bootimage.build.type") == "eng",
        "Ramdisk build.prop is not ENG",
    )

    require(
        values.get("ro.build.type", "eng") == "eng",
        "Conflicting global ramdisk build type",
    )

    return values


def select_native_ramdisk(original, compiled, retention):
    require(
        retention == {},
        "Ruby ramdisk file retention is prohibited",
    )

    base = parse_cpio(original)
    native = parse_cpio(compiled)

    require(
        NATIVE_FILES <= set(base),
        "Unexpected original generic ramdisk layout",
    )

    allowed = {
        "first_stage_ramdisk",
        "first_stage_ramdisk/debug_ramdisk",
        "first_stage_ramdisk/dev",
        "first_stage_ramdisk/metadata",
        "first_stage_ramdisk/mnt",
        "first_stage_ramdisk/proc",
        "first_stage_ramdisk/second_stage_resources",
        "first_stage_ramdisk/sys",
    }

    missing = set(base) - set(native)

    require(
        missing <= allowed,
        "Unexpected missing entries: " + str(sorted(missing - allowed)),
    )

    for name in missing:
        require(
            base[name] == {
                "uid": 0, "gid": 0,
                "mode": "0o755", "kind": "directory",
            },
            "Unexpected structural directory metadata: " + name,
        )

    device_numbers = {
        "dev/console": (5, 1),
        "dev/kmsg": (1, 11),
        "dev/null": (1, 3),
        "dev/urandom": (1, 9),
    }

    device_differences = {}


    for name in NATIVE_FILES:
        require(
            native[name]["kind"] == "file"
            and native[name]["size"] > 0,
            f"Invalid compiled ramdisk file: {name}",
        )

    for name, original_entry in base.items():
        if name in missing:
            continue

        actual = native[name]

        if name in device_numbers and actual != original_entry:
            major, minor = device_numbers[name]

            expected = {
                "uid": 0, "gid": 0,
                "kind": "character_device",
                "major": major, "minor": minor,
            }

            require(
                original_entry == dict(expected, mode="0o755")
                and actual == dict(expected, mode="0o644"),
                "Unexpected device-node difference: " + name,
            )

            device_differences[name] = {
                "original": original_entry,
                "native_eng": actual,
            }

            continue


        if name in NATIVE_FILES:
            expected_metadata = {
                key: value
                for key, value in original_entry.items()
                if key not in ("size", "sha256")
            }

            actual_metadata = {
                key: value
                for key, value in actual.items()
                if key not in ("size", "sha256")
            }

            require(
                actual_metadata == expected_metadata,
                f"Native file metadata mismatch: {name}",
            )
        else:
            require(
                actual == original_entry,
                f"Native structural entry mismatch: {name}",
            )

    require(
        native.get(MARKER, {}).get("kind") == "file",
        "Missing ENG diagnostic marker",
    )

    require(
        native[MARKER]["sha256"]
        == __import__("hashlib").sha256(MARKER_CONTENT).hexdigest(),
        "Incorrect diagnostic marker contents",
    )

    require(
        native.get("debug_ramdisk", {}).get("kind")
        == "directory",
        "Missing native debug ramdisk mount point",
    )

    output = compiled
    final = native
    structural = {}

    if missing:
        native_raw, trailer = raw_entries(compiled)
        ruby_raw, _ = raw_entries(original)

        structural = {name: base[name] for name in missing}
        additions = []

        for name, raw in ruby_raw:
            if name in missing:
                require(
                    int(raw[54:62], 16) == 0,
                    "Directory contains payload bytes",
                )
                additions.append((name, raw))

        additions.sort(
            key=lambda item: (item[0].count("/"), item[0])
        )

        output = b"".join(raw for _, raw in native_raw + additions)
        output += trailer
        output += bytes(-len(output) % 512)

        final = parse_cpio(output)

        expected = dict(native)
        expected.update(structural)

        require(final == expected, "Merged inventory mismatch")

        final_raw, _ = raw_entries(output)

        require(
            dict(final_raw) == dict(native_raw + additions),
            "Original archive records changed",
        )

    return output, {
        **({"retained_structural_directories": structural} if missing else {}),
        **({"native_device_mode_differences": device_differences}
           if device_differences else {}),

        "strategy": "complete-native-eng-ramdisk",
        "compiled_entries": sorted(native),
        "inherited_ruby_entries": {},
        "final_archive_entries": final,
        "historical_debug_overrides_allowed": False,
        "archive_contents_verified": True,
    }
