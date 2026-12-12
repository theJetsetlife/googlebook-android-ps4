#!/usr/bin/env python3
"""Sign an offline BOOT28 vbmeta_a candidate with a local development key.

The private key is generated outside the repository and is never copied into
the output directory. Verification flags remain enabled (flags=0); the
resulting image is development-signed, not production trusted.
"""
import argparse
import hashlib
from importlib.machinery import SourceFileLoader
import importlib.util
import json
import os
from pathlib import Path
import subprocess


PARTITION_SIZE = 4 * 1024 * 1024
CHUNK = 1024 * 1024
REPOSITORY_ROOT = Path(__file__).resolve().parents[1]


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(CHUNK), b""):
            digest.update(block)
    return digest.hexdigest()


def run(args):
    print("+", " ".join(map(str, args)), flush=True)
    subprocess.run(list(map(str, args)), check=True)


def load_avbtool(path):
    # Android installs avbtool as an extensionless Python script; the default
    # spec loader cannot infer a loader from that filename.
    loader = SourceFileLoader("boot28_avbtool", str(path))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module



CHANGED_TYPES = {
    "system": "hashtree",
    "vendor": "hashtree",
    "product": "hashtree",
    "system_ext": "hashtree",
    "init_boot": "hash",
}

RETAINED_PARTITIONS = {
    "boot",
    "vendor_boot",
    "pvmfw",
    "system_dlkm",
    "vendor_dlkm",
}


def descriptor_inventory(module, descriptors):
    result = {}

    for descriptor in descriptors:
        if isinstance(
            descriptor, module.AvbChainPartitionDescriptor
        ):
            raise ValueError(
                "Unsupported chained AVB partition"
            )

        if isinstance(
            descriptor, module.AvbHashtreeDescriptor
        ):
            kind = "hashtree"

        elif isinstance(
            descriptor, module.AvbHashDescriptor
        ):
            kind = "hash"

        else:
            continue

        name = descriptor.partition_name

        if not name or name in result:
            raise ValueError(
                f"Invalid or duplicate AVB descriptor: {name}"
            )

        result[name] = {
            "kind": kind,
            "encoded": bytes(descriptor.encode()),
        }

    return result


def validate_original_inventory(inventory):
    expected = set(CHANGED_TYPES) | RETAINED_PARTITIONS

    if set(inventory) != expected:
        raise ValueError(
            "Original AVB descriptor inventory differs: "
            + str(sorted(set(inventory) ^ expected))
        )

    expected_types = {
        **CHANGED_TYPES,
        **{
            name: (
                "hashtree" if name.endswith("_dlkm") else "hash"
            )
            for name in RETAINED_PARTITIONS
        },
    }

    for name, kind in expected_types.items():
        if inventory[name]["kind"] != kind:
            raise ValueError(
                f"Incorrect original descriptor type: {name}"
            )


def read_descriptor_inventory(module, image_path):
    image = module.ImageHandler(
        str(image_path),
        read_only=True,
    )

    _, header, descriptors, _ = module.Avb()._parse_image(
        image
    )

    return (
        header,
        descriptors,
        descriptor_inventory(module, descriptors),
    )


def expected_final_inventory(
    module, original_inventory, changed_images
):
    validate_original_inventory(original_inventory)

    if set(changed_images) != set(CHANGED_TYPES):
        raise ValueError(
            "Incomplete mandatory changed partition set"
        )

    result = {
        name: record
        for name, record in original_inventory.items()
        if name in RETAINED_PARTITIONS
    }

    for name, path in changed_images.items():
        _, _, inventory = read_descriptor_inventory(
            module, path
        )

        if set(inventory) != {name}:
            raise ValueError(
                f"Unexpected footer descriptor set: {name}"
            )

        if inventory[name]["kind"] != CHANGED_TYPES[name]:
            raise ValueError(
                f"Unexpected footer descriptor type: {name}"
            )

        result[name] = inventory[name]

    return result



def validate_rollback_policy(header, requested):
    if type(requested) is not int:
        raise ValueError("Invalid rollback index type")

    if not 0 <= requested <= (1 << 64) - 1:
        raise ValueError("Rollback index outside uint64 range")

    if header.flags != 0:
        raise ValueError("Unsupported VBMeta verification flags")

    if header.rollback_index_location != 0:
        raise ValueError("Unsupported rollback index location")

    if requested < header.rollback_index:
        raise ValueError(
            "Rollback index regression: "
            f"{requested} < {header.rollback_index}"
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--original-vbmeta", type=Path, required=True)
    parser.add_argument("--system-image", type=Path, required=True)
    parser.add_argument("--vendor-image", type=Path, required=True)
    parser.add_argument("--product-image", type=Path, required=True,
                        help="rebuilt product image with AVB hashtree footer")
    parser.add_argument("--init-boot-image", type=Path, required=True,
                        help="rebuilt init_boot image with its own AVB hash footer")
    parser.add_argument("--system-ext-image", type=Path, required=True)
    parser.add_argument("--avbtool", type=Path, required=True)
    parser.add_argument("--key", type=Path, required=True,
                        help="local 4096-bit RSA private key path; never commit this file")
    parser.add_argument("--generate-key", action="store_true",
                        help="generate a new local development key if --key is absent")
    parser.add_argument("--unchanged-image", action="append", default=[],
                        metavar="PARTITION=PATH",
                        help="unchanged AVB-covered image, repeated for every other descriptor")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--rollback-index", type=int, default=None,
                        help="defaults to the source vbmeta's own rollback index, which may never go back")
    parser.add_argument("--release-string", default="BOOT28-development-v1")
    for option in (
        "--aosp-out",
        "--build-evidence",
        "--system-report",
        "--vendor-report",
        "--product-report",
        "--system-ext-report",
        "--init-boot-report",
    ):
        parser.add_argument(option, type=Path, required=True)

    args = parser.parse_args()

    from boot28_eng_signing import verify_signing_inputs

    signing_provenance = verify_signing_inputs(args)

    for name in ("original_vbmeta", "system_image", "vendor_image", "system_ext_image", "avbtool"):
        path = getattr(args, name).resolve(strict=True)
        if not path.is_file():
            raise SystemExit(f"Expected a regular file: {path}")
        setattr(args, name, path)
    if args.product_image is not None:
        args.product_image = args.product_image.resolve(strict=True)
        if not args.product_image.is_file():
            raise SystemExit(f"Expected a regular product image: {args.product_image}")
    if args.init_boot_image is not None:
        args.init_boot_image = args.init_boot_image.resolve(strict=True)
        if not args.init_boot_image.is_file():
            raise SystemExit(f"Expected a regular init_boot image: {args.init_boot_image}")
    module = load_avbtool(args.avbtool)
    original = module.ImageHandler(str(args.original_vbmeta), read_only=True)
    _, header, descriptors, _ = module.Avb()._parse_image(original)
    if args.rollback_index is None:
        args.rollback_index = header.rollback_index
    validate_rollback_policy(header, args.rollback_index)

    original_inventory = descriptor_inventory(
        module, descriptors
    )

    validate_original_inventory(original_inventory)

    changed_images = {
        "system": args.system_image,
        "vendor": args.vendor_image,
        "product": args.product_image,
        "system_ext": args.system_ext_image,
        "init_boot": args.init_boot_image,
    }

    expected_changed = set(CHANGED_TYPES)

    expected_inventory = expected_final_inventory(
        module,
        original_inventory,
        changed_images,
    )

    def should_replace(descriptor):
        return (
            isinstance(descriptor, (
                module.AvbHashDescriptor,
                module.AvbHashtreeDescriptor,
            ))
            and descriptor.partition_name in expected_changed
        )

    from boot28_eng_avb_properties import (
        collect_signing_snapshots,
        reconcile_properties,
        property_inventory,
        encode_properties,
    )

    original_properties = property_inventory(
        module, descriptors
    )

    snapshots = collect_signing_snapshots(
        args, signing_provenance
    )

    expected_properties, property_origins = reconcile_properties(
        original_properties, snapshots
    )

    required_versions = [
        (
            header.required_libavb_version_major,
            header.required_libavb_version_minor,
        )
    ]

    for partition, path in changed_images.items():
        footer_header, footer_descriptors, _ = (
            read_descriptor_inventory(module, path)
        )

        footer_properties = property_inventory(
            module,
            footer_descriptors,
        )

        if partition == "init_boot":
            expected_internal_properties = {
                key: value
                for key, value in expected_properties.items()
                if key.startswith("com.android.build.init_boot.")
            }

            if footer_properties != expected_internal_properties:
                raise SystemExit(
                    "Internal init_boot footer properties "
                    "differ from authoritative VBMeta properties"
                )

        required_versions.append((
            footer_header.required_libavb_version_major,
            footer_header.required_libavb_version_minor,
        ))

    if any(major != 1 for major, minor in required_versions):
        raise SystemExit("Unsupported required libavb major version")

    required_minor = max(
        minor for major, minor in required_versions
    )

    key = args.key.expanduser().resolve()
    if key.is_relative_to(REPOSITORY_ROOT):
        raise SystemExit("Refusing to use a development private key inside the Git worktree")
    if not key.exists():
        if not args.generate_key:
            raise SystemExit(f"Development key is absent; pass --generate-key: {key}")
        key.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        os.chmod(key.parent, 0o700)
        run(["openssl", "genrsa", "-out", key, "4096"])
        os.chmod(key, 0o600)
    if not key.is_file() or key.stat().st_mode & 0o077:
        raise SystemExit(f"Development private key must be a regular file with mode 0600: {key}")

    unchanged = {}
    for item in args.unchanged_image:
        if "=" not in item:
            raise SystemExit(f"Expected PARTITION=PATH: {item}")
        name, value = item.split("=", 1)
        path = Path(value).resolve(strict=True)
        if not name or not path.is_file() or name in unchanged:
            raise SystemExit(f"Invalid or duplicate unchanged image: {item}")
        unchanged[name] = path

    output = args.output.resolve()
    if output.exists():
        raise SystemExit(f"Refusing to overwrite existing signing output: {output}")
    output.mkdir(parents=True)
    retained = [
        d for d in descriptors
        if not should_replace(d)
    ]
    retained_names = {
        d.partition_name for d in retained
        if isinstance(d, (module.AvbHashDescriptor, module.AvbHashtreeDescriptor))
    }
    required_unchanged = retained_names - expected_changed
    if set(unchanged) != required_unchanged:
        raise SystemExit(
            f"Unchanged image set differs; missing={sorted(required_unchanged - set(unchanged))}, "
            f"extra={sorted(set(unchanged) - required_unchanged)}")


    descriptor_blob = (
        encode_properties(module, expected_properties)
        + b"".join(
            record["encoded"]
            for _, record in sorted(expected_inventory.items())
        )
    )

    carrier_header = module.AvbVBMetaHeader()

    carrier_header.required_libavb_version_major = 1
    carrier_header.required_libavb_version_minor = required_minor

    padded_size = (len(descriptor_blob) + 63) & ~63

    carrier_header.auxiliary_data_block_size = padded_size
    carrier_header.descriptors_offset = 0
    carrier_header.descriptors_size = len(descriptor_blob)
    carrier_header.release_string = "BOOT28 descriptor carrier"

    carrier = output / "descriptor-carrier.vbmeta"

    carrier.write_bytes(
        carrier_header.encode()
        + descriptor_blob
        + bytes(padded_size - len(descriptor_blob))
    )

    public_key = output / "avb-public-key.bin"
    run(["python3", args.avbtool, "extract_public_key", "--key", key,
         "--output", public_key])
    vbmeta = output / "vbmeta-a-development.img"

    command = [
        "python3", args.avbtool,
        "make_vbmeta_image",
        "--output", vbmeta,
        "--key", key,
        "--algorithm", "SHA256_RSA4096",
        "--rollback_index", str(args.rollback_index),
        "--flags", "0",
        "--internal_release_string", args.release_string,
        "--padding_size", "4096",
        "--include_descriptors_from_image", carrier,
    ]
    print("+", " ".join(map(str, command)), flush=True)
    subprocess.run(command, check=True)
    if vbmeta.stat().st_size > PARTITION_SIZE:
        raise SystemExit(f"Development vbmeta exceeds its {PARTITION_SIZE}-byte partition")

    for name, path in unchanged.items():
        link = output / f"{name}.img"
        link.symlink_to(path)
    (output / "system.img").symlink_to(args.system_image)
    (output / "vendor.img").symlink_to(args.vendor_image)
    (output / "system_ext.img").symlink_to(args.system_ext_image)
    if args.product_image is not None:
        (output / "product.img").symlink_to(args.product_image)
    if args.init_boot_image is not None:
        (output / "init_boot.img").symlink_to(args.init_boot_image)
    info = subprocess.check_output(
        ["python3", args.avbtool, "info_image", "--image", str(vbmeta)], text=True)
    verify = subprocess.run(
        ["python3", args.avbtool, "verify_image", "--image", str(vbmeta), "--key", str(key)],
        cwd=output, text=True, capture_output=True)
    if verify.returncode:
        raise SystemExit("Development AVB verification failed:\n" + verify.stdout + verify.stderr)
    if "Flags:                    0" not in info or "Algorithm:                SHA256_RSA4096" not in info:
        raise SystemExit("Generated vbmeta has unexpected flags or signature algorithm")
    result_image = module.ImageHandler(str(vbmeta), read_only=True)
    _, result_header, result_descriptors, _ = module.Avb()._parse_image(result_image)

    validate_rollback_policy(result_header, args.rollback_index)
    if result_header.rollback_index != args.rollback_index:
        raise SystemExit("Signed rollback index differs from requested index")

    final_inventory = descriptor_inventory(
        module, result_descriptors
    )

    if final_inventory != expected_inventory:
        raise SystemExit(
            "Signed VBMeta descriptor contents differ "
            "from the expected changed and retained images"
        )

    final_properties = property_inventory(
        module, result_descriptors
    )

    if final_properties != expected_properties:
        raise SystemExit(
            "Signed VBMeta property inventory differs"
        )

    if (
        result_header.required_libavb_version_major != 1
        or result_header.required_libavb_version_minor
        < required_minor
    ):
        raise SystemExit(
            "Signed VBMeta libavb version requirement regressed"
        )

    final_names = set(final_inventory)

    if verify_signing_inputs(args) != signing_provenance:
        raise SystemExit("ENG signing inputs changed during signing")

    final_snapshots = collect_signing_snapshots(
        args, signing_provenance
    )

    if final_snapshots != snapshots:
        raise SystemExit(
            "Signing property inputs changed during signing"
        )

    report = {
        "format": "BOOT28-development-vbmeta-a",
        "build_variant": "eng",
        "eng_provenance": signing_provenance,
        "signature_algorithm": "SHA256_RSA4096",
        "rollback_index": result_header.rollback_index,
        "original_rollback_index": header.rollback_index,
        "rollback_index_location": result_header.rollback_index_location,
        "rollback_policy_verified": True,
        "flags": result_header.flags,
        "release_string": result_header.release_string,
        "private_key_stored_outside_repository": True,
        "public_key_sha256": sha256(public_key),
        "vbmeta_image": str(vbmeta),
        "vbmeta_image_sha256": sha256(vbmeta),
        "vbmeta_image_size_bytes": vbmeta.stat().st_size,
        "partition_size_bytes": PARTITION_SIZE,
        "retained_original_descriptors": len(retained),
        "replaced_descriptors": sorted(expected_changed),
        "changed_partition_image_sha256": {
            "system": sha256(args.system_image),
            "vendor": sha256(args.vendor_image),
            "system_ext": sha256(args.system_ext_image),
            **({"product": sha256(args.product_image)} if args.product_image is not None else {}),
            **({"init_boot": sha256(args.init_boot_image)} if args.init_boot_image is not None else {}),
        },
        "verified_descriptors": sorted(final_names),
        "descriptor_contents_verified": True,
        "property_descriptor_contents_verified": True,
        "property_descriptor_policy": "single-authoritative-carrier",
        "property_descriptors": {
            key: value.decode("utf-8")
            for key, value in sorted(final_properties.items())
        },
        "property_descriptor_origins": property_origins,
        "required_libavb_version_minor": required_minor,
        "inherited_partition_security_fixes_verified": False,
        "original_vbmeta_sha256": sha256(args.original_vbmeta),
        "retained_partition_image_sha256": {
            name: sha256(path)
            for name, path in sorted(unchanged.items())
        },
        "physical_storage_written": False,
        "avbtool_verify_image": "passed; signature and all referenced data descriptors verified",
        "limitations": [
            "Development signing uses Android userspace AVB validation and is not a hardware-rooted production key",
            "The signed vbmeta has not yet been installed into the independent raw candidate",
            "No physical PS4 storage has been modified",
        ],
    }
    (output / "candidate.json").write_text(json.dumps(report, indent=2) + "\n")
    (output / "verify.log").write_text(verify.stdout + verify.stderr)
    print("Development vbmeta verified:", vbmeta, flush=True)
    print("SHA-256:", report["vbmeta_image_sha256"], flush=True)


if __name__ == "__main__":
    main()
