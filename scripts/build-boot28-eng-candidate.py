
#!/usr/bin/env python3
__doc__ = "Construct a strict native ENG candidate command plan."

import argparse
import json
import sys
from pathlib import Path

from boot28_eng_vendor_inputs import SOURCE_ALIASES, VENDOR_ARTIFACTS
from boot28_eng_bundle import SYMLINKS


REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "scripts"

PRODUCT = "target/product/ps4"

VENDOR_ISA_REWRITES = (
    "lib64/libcros_ml_core_internal.so",
    "lib64/libcamera_internal.so",
)

SYSTEM_COMPONENTS = (
    "system/bin/apexd",
    "system/apex/com.android.adbd.capex",
    "system/bin/logpersist.start",
    "system/bin/logcatd",
    "system/etc/init/logcatd.rc",
    "system/etc/init/hw/init.boot28-ps4.rc",
    "system/etc/bpf/bpfRingbufProg.bpf",
    "system/etc/bpf/memevents/bpfMemEventsTest.bpf",
    "system/lib64/libcrypto.so",
    "system/lib64/libssl.so",
    "system/lib64/libz.so",
    "system/lib64/libhwui.so",
    "system/bin/vold",
    "system/lib64/libaudioprocessing.so",
    "system/lib64/libaudioutils.so",
    "system/lib64/libblas.so",
    "system/lib64/libFFTEm.so",
    "system/etc/init/timberslide.rc",
    "system/etc/init/udsattestation.rc",
    "system/etc/init/misctrl.rc",
    "system/etc/init/bert_collector.rc",
    "system/bin/fsck.exfat",
    "system/bin/mkfs.exfat",
)

RETAINED = (
    "boot",
    "vendor_boot",
    "pvmfw",
    "system_dlkm",
    "vendor_dlkm",
)

REQUIRED_SOURCE = {
    "boot_a",
    "vendor_boot_a",
    "pvmfw_a",
    "system_dlkm_a",
    "vendor_dlkm_a",
    "system_a",
    "product_a",
    "vendor_a",
    "system_ext_a",
    "init_boot_a",
    "vbmeta_a",
    "GBVENDOR",
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def policy_template():
    return {
        "format": "BOOT28-ENG-component-policy-v1",
        "system_files": {
            name: {"operation": None}
            for name in SYSTEM_COMPONENTS
        },
        "system_symlinks": {
            name: {
                "target": target,
                "uid": None,
                "gid": None,
                "label": None,
            }
            for name, (_, target) in SYMLINKS.items()
        },
        "vendor_files": {
            partition: {
                name: None
                for name in sorted(VENDOR_ARTIFACTS)
            }
            for partition in ("vendor", "GBVENDOR")
        },
    }


def validate_label(label):
    require(
        isinstance(label, str)
        and label.startswith("u:object_r:")
        and label.endswith(":s0")
        and "," not in label,
        "Invalid SELinux label",
    )


def validate_owner(record):
    for field in ("uid", "gid"):
        require(
            type(record.get(field)) is int
            and 0 <= record[field] <= 65535,
            "Invalid ownership metadata: " + field,
        )

    validate_label(record.get("label"))


def validate_policy(policy):
    require(
        policy.get("format") == "BOOT28-ENG-component-policy-v1",
        "Invalid component policy",
    )

    files = policy["system_files"]

    require(
        set(files) == set(SYSTEM_COMPONENTS),
        "Incomplete system component policy",
    )

    for name, record in files.items():
        operation = record.get("operation")

        require(
            operation in ("replace", "add"),
            "Unresolved system operation: " + name,
        )

        if operation == "add":
            validate_owner(record)

            mode = record.get("mode")

            require(
                isinstance(mode, str)
                and len(mode) == 4
                and mode.startswith("0")
                and all(c in "01234567" for c in mode),
                "Invalid system file mode: " + name,
            )

    links = policy["system_symlinks"]

    require(
        set(links) == set(SYMLINKS),
        "Incomplete system symlink policy",
    )

    for name, record in links.items():
        require(
            record.get("target") == SYMLINKS[name][1],
            "Unexpected symlink target: " + name,
        )

        validate_owner(record)

    require(
        set(policy["vendor_files"]) == {"vendor", "GBVENDOR"},
        "Incomplete vendor partition policy",
    )

    for partition, records in policy["vendor_files"].items():
        require(
            set(records) == set(VENDOR_ARTIFACTS),
            "Incomplete graphics policy: " + partition,
        )

        require(
            all(
                value in ("replace", "add")
                for value in records.values()
            ),
            "Unresolved graphics operation: " + partition,
        )

        require(
            "replace" in records.values(),
            "Vendor builder requires at least one replacement",
        )


def make_plan(args, source, policy):
    validate_policy(policy)

    require(
        source.get("format") == "BOOT28-G01-source-inputs-v1",
        "Invalid source input manifest",
    )

    require(
        source.get("physical_storage_written") is False,
        "Unexpected source storage modification",
    )

    require(
        set(source["partitions"]) == REQUIRED_SOURCE,
        "Incomplete source partition manifest",
    )

    out = Path(args.aosp_out)
    aosp = Path(args.aosp_root)
    work = Path(args.output)
    evidence = Path(args.build_evidence)

    def native(relative):
        return str(out / PRODUCT / relative)

    def host(name):
        return str(out / "host/linux-x86/bin" / name)

    def src(name):
        return source["partitions"][name]["path"]

    def w(relative):
        return str(work / relative)

    # Source avbtool remains necessary because the signing
    # and assembly validators import its Python classes.
    avb = str(aosp / "external/avb/avbtool.py")

    boottools = aosp / "system/tools/mkbootimg"

    common = [
        "--aosp-out", str(out),
        "--build-evidence", str(evidence),
    ]

    erofs = [
        "--mkfs-erofs", "/usr/bin/mkfs.erofs",
        "--fsck-erofs", "/usr/bin/fsck.erofs",
    ]

    commands = {}

    def add(name, script, arguments):
        require(name not in commands, "Duplicate recipe stage")

        commands[name] = [
            sys.executable,
            str(SCRIPTS / script),
            *map(str, arguments),
        ]

    add(
        "export",
        "export-boot28-compiled-artifacts.py",
        common + ["--output", w("bundle")],
    )

    add(
        "verify_export",
        "verify-boot28-artifact-bundle.py",
        [w("bundle")],
    )

    system = common + erofs + [
        "--system-partition", src("system_a"),
        "--system-build-prop", native("system/build.prop"),
        "--runtime-apex", native("system/apex/com.android.runtime.apex"),
        "--bootstrap-linker", native("system/bin/bootstrap/linker64"),
        "--bootstrap-lib-dir", native("system/lib64/bootstrap"),
        "--init-binary", native("system/bin/init"),
        "--avbtool", avb,
        "--fec", host("fec"),
        "--output", w("system"),
    ]

    for name, record in sorted(policy["system_files"].items()):
        if record["operation"] == "replace":
            system += [
                "--replace-file",
                name + "=" + native(name),
            ]
        else:
            system += [
                "--add-file",
                name + "=" + ",".join([
                    native(name),
                    str(record["uid"]),
                    str(record["gid"]),
                    record["mode"],
                    record["label"],
                ]),
            ]

    # Ruby's ARM64 translator is built for AVX2/BMI2 hosts; Jaguar has neither, so its BMI2 and AVX2
    # instructions are rewritten to legacy and AVX sequences before the image is built.
    system += ["--jaguar-isa-rewrite", "system/lib64/libndk_translation.so"]
    # The static recompiler then covers every other x86-64 ELF in the tree, so a new donor release is
    # adapted without a hand-picked file list (boot28_static_recompile.py).
    system += ["--jaguar-isa-rewrite-all"]

    for name, record in sorted(policy["system_symlinks"].items()):
        system += [
            "--add-symlink",
            name + "=" + ",".join([
                record["target"],
                str(record["uid"]),
                str(record["gid"]),
                record["label"],
            ]),
        ]

    add("system", "build-runtime-system-candidate.py", system)

    add(
        "product",
        "build-product-partition-candidate.py",
        common + erofs + [
            "--source-product-image", src("product_a"),
            "--product-build-prop", native("system/product/etc/build.prop"),
            "--adb-keys", native("system/product/etc/security/adb_keys"),
            "--avbtool", avb,
            "--fec", host("fec"),
            "--output-dir", w("product"),
        ],
    )

    for partition, source_name, directory in (
        ("vendor", "vendor_a", "vendor"),
        ("GBVENDOR", "GBVENDOR", "gbvendor"),
    ):
        command = common + erofs + [
            "--vendor-build-prop", native("system/vendor/build.prop"),
            "--replacement", "odm/etc/build.prop=" + native("system/vendor/odm/etc/build.prop"),
            "--avbtool", avb,
            "--output", w(directory),
        ]

        if partition == "vendor":
            command += [
                "--source-vendor-image", src(source_name),
                "--fec", host("fec"),
            ]
        else:
            command += [
                "--source-gbvendor-image", src(source_name),
            ]

        for name, operation in sorted(
            policy["vendor_files"][partition].items()
        ):
            flag = (
                "--replacement"
                if operation == "replace"
                else "--addition"
            )

            command += [
                flag,
                name + "=" + native(
                    "system/vendor/" + SOURCE_ALIASES.get(name, name)
                ),
            ]

        # Closed Ruby libraries with no source in the tree: their BMI2 and AVX2 sites are rewritten ahead of
        # time (boot28_ndk_isa_rewrite.py); what the rewrite cannot reach stays with the kernel emulator.
        for relative in VENDOR_ISA_REWRITES:
            command += ["--jaguar-isa-rewrite", relative]
        command += ["--jaguar-isa-rewrite-all"]

        add(
            directory,
            "build-ruby-vendor-candidate.py",
            command,
        )

    add(
        "system_ext",
        "build-system-ext-partition-candidate.py",
        common + erofs + [
            "--source-system-ext-image", src("system_ext_a"),
            "--system-ext-build-prop",
            native("system/system_ext/etc/build.prop"),
            "--avbtool", avb,
            "--fec", host("fec"),
            "--output", w("system_ext"),
        ],
    )

    add(
        "init_boot",
        "build-jaguar-init-boot-candidate.py",
        common + [
            "--source-init-boot", src("init_boot_a"),
            "--init-binary", native("ramdisk/init"),
            "--mkbootimg", boottools / "mkbootimg.py",
            "--unpack-bootimg", boottools / "unpack_bootimg.py",
            "--avbtool", avb,
            "--ruby-retention-policy",
            REPO / "docs/BOOT28/ps4-eng-ramdisk-retention.json",
            "--output-dir", w("init_boot"),
        ],
    )

    add(
        "efi",
        "boot28_eng_efi_packager.py",
        common + ["--output", w("efi")],
    )

    add(
        "verify_efi",
        "verify-boot28-eng-efi.py",
        common + ["--candidate", w("efi")],
    )

    partitions = [
        "--system-image", w("system/system-a-avb.img"),
        "--system-report", w("system/candidate.json"),
        "--product-image", w("product/product.img"),
        "--product-report", w("product/product-candidate.json"),
        "--vendor-image", w("vendor/vendor-a.img"),
        "--vendor-report", w("vendor/vendor-candidate.json"),
        "--system-ext-image", w("system_ext/system_ext.img"),
        "--system-ext-report", w("system_ext/system-ext-candidate.json"),
        "--init-boot-image", w("init_boot/init_boot.img"),
        "--init-boot-report", w("init_boot/candidate.json"),
        "--original-vbmeta", src("vbmeta_a"),
    ]

    retained = []

    for name in RETAINED:
        retained += [
            "--unchanged-image",
            name + "=" + src(name + "_a"),
        ]

    add(
        "vbmeta",
        "build-boot28-dev-vbmeta.py",
        common + partitions + retained + [
            "--avbtool", avb,
            "--key", str(args.avb_key),
            "--output", w("vbmeta"),
        ],
    )

    add(
        "assemble",
        "assemble-boot28-development-image.py",
        common + partitions + retained + [
            "--source-image", source["source_raw"],
            "--gbvendor-erofs-image", w("gbvendor/vendor.erofs"),
            "--gbvendor-report", w("gbvendor/gbvendor-candidate.json"),
            "--vbmeta-image", w("vbmeta/vbmeta-a-development.img"),
            "--vbmeta-report", w("vbmeta/candidate.json"),
            "--avb-key", str(args.avb_key),
            "--avbtool", avb,
            "--lpdump", host("lpdump"),
            "--lpunpack", host("lpunpack"),
            "--output", w("assembled"),
        ],
    )

    return {
        "format": "BOOT28-ENG-command-plan-v1",
        "lunch_target": "gb01_ps4-cp2a-eng",
        "compiled_artifact_fallback_allowed": False,
        "execution_authorized": False,
        "physical_storage_written": False,
        "runtime_verified": False,
        "commands": commands,
    }


def make_signed_plan(args, source, policy):
    from boot28_eng_apex_integration import (
        legacy_policy, rewrite_system_command,
    )

    require(
        Path(args.avb_key).name == "vbmeta.pem",
        "Permanent engineering vbmeta.pem required",
    )

    plan = make_plan(args, source, legacy_policy(policy))

    evidence = Path(args.build_evidence)
    keys = Path(args.avb_key).parent

    prefix = [
        sys.executable,
        str(SCRIPTS / "boot28_eng_apex_signing.py"),
    ]

    common = [
        "--aosp-out", str(args.aosp_out),
        "--build-evidence", str(evidence),
    ]

    commands = {}

    for name, command in plan["commands"].items():
        if name == "system":
            commands["sign_apex"] = (
                prefix + ["sign"] + common
                + ["--keys", str(keys)]
            )

            commands["verify_apex"] = (
                prefix + ["verify"] + common
            )

            # Ruby's Google APEXes carry an x86-64-v3 BoringSSL; the system
            # stage swaps in the source-built pair (boot28_eng_apex_boringssl).
            command = list(command) + [
                "--apex-boringssl", "--apex-key-dir", str(keys),
            ]

            command = rewrite_system_command(
                command, evidence
            )

        commands[name] = command

    plan["commands"] = commands
    plan["format"] = "BOOT28-ENG-command-plan-v2"
    plan["signed_apex_required"] = True

    return plan


def main():
    parser = argparse.ArgumentParser(description=__doc__)

    for option in (
        "--aosp-root",
        "--aosp-out",
        "--build-evidence",
        "--source-inputs",
        "--component-policy",
        "--avb-key",
        "--output",
    ):
        parser.add_argument(option, type=Path, required=True)

    args = parser.parse_args()

    source = json.loads(args.source_inputs.read_text())
    policy = json.loads(args.component_policy.read_text())

    plan = make_signed_plan(args, source, policy)

    print(json.dumps(plan, indent=2))


if __name__ == "__main__":
    main()
