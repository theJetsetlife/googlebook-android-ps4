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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--original-vbmeta", type=Path, required=True)
    parser.add_argument("--system-image", type=Path, required=True)
    parser.add_argument("--vendor-image", type=Path, required=True)
    parser.add_argument("--product-image", type=Path,
                        help="rebuilt product image with AVB hashtree footer")
    parser.add_argument("--init-boot-image", type=Path,
                        help="rebuilt init_boot image with its own AVB hash footer")
    parser.add_argument("--avbtool", type=Path, required=True)
    parser.add_argument("--key", type=Path, required=True,
                        help="local 4096-bit RSA private key path; never commit this file")
    parser.add_argument("--generate-key", action="store_true",
                        help="generate a new local development key if --key is absent")
    parser.add_argument("--unchanged-image", action="append", default=[],
                        metavar="PARTITION=PATH",
                        help="unchanged AVB-covered image, repeated for every other descriptor")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--rollback-index", type=int, default=1340)
    parser.add_argument("--release-string", default="BOOT28-development-v1")
    args = parser.parse_args()

    for name in ("original_vbmeta", "system_image", "vendor_image", "avbtool"):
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
    module = load_avbtool(args.avbtool)
    original = module.ImageHandler(str(args.original_vbmeta), read_only=True)
    _, header, descriptors, _ = module.Avb()._parse_image(original)
    old_partition_descriptors = [
        d for d in descriptors
        if isinstance(d, (module.AvbHashDescriptor, module.AvbHashtreeDescriptor))
    ]
    changed_hashtrees = {"system", "vendor"}
    if args.product_image is not None:
        changed_hashtrees.add("product")

    def should_replace(descriptor):
        if isinstance(descriptor, module.AvbHashtreeDescriptor):
            return descriptor.partition_name in changed_hashtrees
        return (args.init_boot_image is not None and
                isinstance(descriptor, module.AvbHashDescriptor) and
                descriptor.partition_name == "init_boot")

    changed_descriptors = [d for d in old_partition_descriptors if should_replace(d)]
    expected_changed = {"system", "vendor"} | ({"product"} if args.product_image else set()) | \
        ({"init_boot"} if args.init_boot_image else set())
    if {d.partition_name for d in changed_descriptors} != expected_changed:
        raise SystemExit(f"Original vbmeta does not contain the expected descriptors to replace: {expected_changed}")
    if args.init_boot_image is not None and sum(
            isinstance(d, module.AvbHashDescriptor) and d.partition_name == "init_boot"
            for d in changed_descriptors) != 1:
        raise SystemExit("Original vbmeta must contain exactly one init_boot hash descriptor")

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

    descriptor_blob = b"".join(bytes(d.encode()) for d in retained)
    carrier_header = module.AvbVBMetaHeader()
    carrier_header.auxiliary_data_block_size = len(descriptor_blob)
    carrier_header.descriptors_offset = 0
    carrier_header.descriptors_size = len(descriptor_blob)
    carrier_header.release_string = "BOOT28 unsigned descriptor carrier"
    carrier = output / "descriptor-carrier.vbmeta"
    carrier.write_bytes(carrier_header.encode() + descriptor_blob)

    public_key = output / "avb-public-key.bin"
    run(["python3", args.avbtool, "extract_public_key", "--key", key,
         "--output", public_key])
    vbmeta = output / "vbmeta-a-development.img"
    command = ["python3", args.avbtool, "make_vbmeta_image", "--output", vbmeta,
               "--key", key, "--algorithm", "SHA256_RSA4096",
               "--rollback_index", str(args.rollback_index), "--flags", "0",
               "--internal_release_string", args.release_string,
               "--padding_size", "4096",
               "--include_descriptors_from_image", carrier,
               "--include_descriptors_from_image", args.system_image,
               "--include_descriptors_from_image", args.vendor_image]
    if args.init_boot_image is not None:
        command += ["--include_descriptors_from_image", args.init_boot_image]
    if args.product_image is not None:
        command += ["--include_descriptors_from_image", args.product_image]
    print("+", " ".join(map(str, command)), flush=True)
    subprocess.run(command, check=True)
    if vbmeta.stat().st_size > PARTITION_SIZE:
        raise SystemExit(f"Development vbmeta exceeds its {PARTITION_SIZE}-byte partition")

    for name, path in unchanged.items():
        link = output / f"{name}.img"
        link.symlink_to(path)
    (output / "system.img").symlink_to(args.system_image)
    (output / "vendor.img").symlink_to(args.vendor_image)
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
    final_names = {
        d.partition_name for d in result_descriptors
        if isinstance(d, (module.AvbHashDescriptor, module.AvbHashtreeDescriptor))
    }
    if final_names != retained_names | expected_changed:
        raise SystemExit(f"Final descriptor set differs: {sorted(final_names)}")

    report = {
        "format": "BOOT28-development-vbmeta-a",
        "signature_algorithm": "SHA256_RSA4096",
        "rollback_index": result_header.rollback_index,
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
            **({"product": sha256(args.product_image)} if args.product_image is not None else {}),
            **({"init_boot": sha256(args.init_boot_image)} if args.init_boot_image is not None else {}),
        },
        "verified_descriptors": sorted(final_names),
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
