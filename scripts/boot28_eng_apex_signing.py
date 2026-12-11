
import argparse
import hashlib
import json
import os
import re
import shutil
import stat
import struct
import subprocess
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

from boot28_eng_provenance import (
    EngEvidence, EvidenceError, regular_file, sha256,
)

POLICY = (
    Path(__file__).resolve().parents[1]
    / "docs/BOOT28/eng-apex-signing-policy.json"
)

ARCHIVE = (
    "soong/.intermediates/build/make/tools/"
    "otatools_package/otatools-package/"
    "linux_glibc_x86_64/gen/otatools.zip"
)

TOOL_RECORD = "signing-toolchain-sha256.txt"

PACKAGES = {
    "com.android.runtime": (
        "system/apex/com.android.runtime.apex",
        "system/apex/com.android.runtime.apex",
    ),
    "com.android.adbd": (
        "system/apex/com.android.adbd.capex",
        "system/apex/com.google.android.adbd.apex",
    ),
}

PREFIX = "target/product/ps4/"

REQUIRED_TOOLS = (
    "sign_apex",
    "avbtool",
    "deapexer",
    "apexer",
    "apksigner",
)

FOOTER = struct.Struct(">4sIIQQQ28s")


def require(condition, message):
    if not condition:
        raise EvidenceError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def run(command, env=None):
    result = subprocess.run(
        list(map(str, command)),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        check=False,
    )

    if result.returncode:
        raise EvidenceError(
            "Signing tool failed: " + str(command[0])
            + "\n" + result.stdout[-6000:]
        )

    return result.stdout


def archive_path(evidence):
    record = regular_file(
        evidence.evidence_dir, TOOL_RECORD
    ).read_text().splitlines()

    require(
        len(record) == 1,
        "Invalid signing toolchain inventory",
    )

    match = re.fullmatch(
        r"([0-9a-f]{64}) [ *](.+)", record[0]
    )

    require(match is not None, "Malformed signing inventory")

    checksum, relative = match.groups()

    require(relative == ARCHIVE, "Unexpected signing archive")

    archive = regular_file(evidence.out_dir, relative)

    require(
        archive.stat().st_size > 0
        and sha256(archive) == checksum,
        "Signing archive checksum mismatch",
    )

    return archive


def safe_member(name):
    path = PurePosixPath(name)

    require(
        bool(name)
        and not path.is_absolute()
        and ".." not in path.parts
        and chr(92) not in name
        and path.as_posix() == name.rstrip("/")
        and path.as_posix() != ".",
        "Unsafe archive member: " + name,
    )

    return path


def unpack_tools(archive, destination):
    destination.mkdir()

    seen = set()

    with zipfile.ZipFile(archive) as package:
        for info in package.infolist():
            relative = safe_member(info.filename)

            require(
                relative not in seen,
                "Duplicate tool archive member",
            )

            seen.add(relative)

            mode = info.external_attr >> 16
            kind = stat.S_IFMT(mode)

            require(
                kind in (0, stat.S_IFREG, stat.S_IFDIR),
                "Unsupported tool archive object",
            )

            target = destination / relative

            if info.is_dir():
                require(
                    kind in (0, stat.S_IFDIR),
                    "Invalid archive directory type",
                )
                target.mkdir(parents=True, exist_ok=True)
                continue

            require(
                kind in (0, stat.S_IFREG),
                "Invalid archive file type",
            )

            target.parent.mkdir(parents=True, exist_ok=True)

            with package.open(info) as source:
                with target.open("xb") as output:
                    shutil.copyfileobj(source, output)

            target.chmod(
                0o755 if mode & 0o111 else 0o644
            )

    for name in REQUIRED_TOOLS:
        executable = regular_file(
            destination, "bin/" + name
        )

        require(
            os.access(executable, os.X_OK),
            "Native signing executable unavailable: " + name,
        )

    regular_file(destination, "framework/signapk.jar")

    return destination / "bin"


def read_varint(data, offset):
    value = 0

    for shift in range(0, 70, 7):
        require(
            offset < len(data),
            "Truncated APEX manifest varint",
        )

        byte = data[offset]
        offset += 1
        value |= (byte & 127) << shift

        if not byte & 128:
            return value, offset

    raise EvidenceError("Invalid APEX manifest varint")


def manifest_identity(data):
    offset = 0
    name = None
    version = None

    while offset < len(data):
        tag, offset = read_varint(data, offset)

        field = tag >> 3
        wire = tag & 7

        require(field != 0, "Invalid protobuf field")

        if wire == 0:
            value, offset = read_varint(data, offset)

            if field == 2:
                require(version is None, "Duplicate APEX version")
                version = value

        elif wire == 2:
            length, offset = read_varint(data, offset)
            end = offset + length

            require(end <= len(data), "Truncated APEX manifest")

            if field == 1:
                require(name is None, "Duplicate APEX identity")
                name = data[offset:end].decode("utf-8")

            offset = end

        elif wire == 1:
            offset += 8

        elif wire == 5:
            offset += 4

        else:
            raise EvidenceError("Unsupported manifest wire type")

        require(offset <= len(data), "Truncated manifest field")

    require(
        name is not None and version is not None,
        "Missing APEX identity or version",
    )

    return name, version


def payload_content(data):
    require(
        len(data) >= FOOTER.size,
        "Truncated APEX payload",
    )

    magic, major, minor, size, offset, length, reserved = (
        FOOTER.unpack(data[-FOOTER.size:])
    )

    require(
        magic == b"AVBf"
        and major == 1
        and 0 < size <= offset
        and length > 0
        and offset + length <= len(data) - FOOTER.size,
        "Invalid APEX AVB footer",
    )

    return data[:size]


def apex_parts(path):
    with zipfile.ZipFile(path) as package:
        names = package.namelist()

        require(
            len(names) == len(set(names)),
            "Duplicate APEX ZIP entries",
        )

        require(
            "original_apex" not in names,
            "Expected uncompressed APEX",
        )

        manifest = package.read("apex_manifest.pb")
        public = package.read("apex_pubkey")
        payload = package.read("apex_payload.img")

    name, version = manifest_identity(manifest)

    return {
        "name": name,
        "version": version,
        "manifest": manifest,
        "public": public,
        "payload": payload,
        "content_sha256": digest(payload_content(payload)),
    }


def check_content(original, signed, name):
    require(
        original["name"] == name
        and signed["name"] == name,
        "Incorrect APEX package identity",
    )

    require(
        original["manifest"] == signed["manifest"],
        "APEX manifest changed during signing",
    )

    require(
        original["content_sha256"] == signed["content_sha256"],
        "APEX filesystem content changed during signing",
    )


def native_apex(evidence, name, scratch, tools, env):
    relative, destination = PACKAGES[name]

    source = evidence.require_artifact(PREFIX + relative)

    if source.suffix == ".apex":
        return source, source

    output = scratch / (name + ".native.apex")

    run([
        tools / "deapexer",
        "decompress",
        "--input", source,
        "--output", output,
    ], env)

    require(
        output.is_file() and not output.is_symlink(),
        "Native APEX decompression failed",
    )

    with zipfile.ZipFile(source) as compressed:
        require(
            len(compressed.namelist())
            == len(set(compressed.namelist())),
            "Duplicate compressed APEX entries",
        )

        inner = apex_parts(output)

        require(
            compressed.read("apex_pubkey") == inner["public"],
            "Compressed APEX key mismatch",
        )

        outer_identity = manifest_identity(
            compressed.read("apex_manifest.pb")
        )

        require(
            outer_identity == (inner["name"], inner["version"]),
            "Compressed APEX identity mismatch",
        )

    return source, output


def check_signed(
    evidence, name, directory, scratch,
    tools, env, policy, original_path=None,
):
    source, original = native_apex(
        evidence, name, scratch, tools, env
    )

    signed_path = regular_file(directory, name + ".apex")
    public_pem = regular_file(directory, name + ".public.pem")

    before = apex_parts(original)
    after = apex_parts(signed_path)

    check_content(before, after, name)

    expected = policy["identities"][name]

    require(
        digest(after["public"])
        == expected["public_key_sha256"],
        "Incorrect engineering payload public key",
    )

    extracted = scratch / (name + ".verified.avbpubkey")

    run([
        tools / "avbtool", "extract_public_key",
        "--key", public_pem,
        "--output", extracted,
    ], env)

    require(
        extracted.read_bytes() == after["public"],
        "Public PEM and embedded AVB key differ",
    )

    payload = scratch / (name + ".payload.img")
    payload.write_bytes(after["payload"])

    run([
        tools / "avbtool", "verify_image",
        "--image", payload,
        "--key", public_pem,
    ], env)

    info = run([
        tools / "avbtool", "info_image",
        "--image", payload,
    ], env)

    require(
        re.search(
            r"(?m)^\s*Algorithm:\s*SHA256_RSA4096\s*$",
            info,
        ) is not None,
        "Unexpected APEX payload signing algorithm",
    )

    certificates = run([
        tools / "apksigner",
        "verify", "--print-certs", signed_path,
    ], env)

    fingerprints = re.findall(
        '(?m)^(?:Signer #[0-9]+|V[0-9]+(?:\\.[0-9]+)? Signer(?: #[0-9]+)?):?[ \\t]+certificate SHA-256 digest:[ \\t]*([0-9a-fA-F]{64})[ \\t]*\\r?$',
        certificates,
    )

    require(
        [item.lower() for item in fingerprints]
        == [expected["container_certificate_sha256"]],
        "Incorrect APEX container signing certificate",
    )

    return {
        "package": name,
        "version": after["version"],
        "source_out_path": PREFIX + PACKAGES[name][0],
        "source_sha256": sha256(source),
        "signed_file": signed_path.name,
        "signed_sha256": sha256(signed_path),
        "public_pem_sha256": sha256(public_pem),
        "destination": PACKAGES[name][1],
        "payload_content_sha256": after["content_sha256"],
        "payload_public_key_sha256": digest(after["public"]),
        "container_certificate_sha256": fingerprints[0].lower(),
        "payload_signature_verified": True,
        "container_signature_verified": True,
    }


def execute(evidence, directory, keys=None):
    policy = json.loads(POLICY.read_text())

    require(
        policy["format"] == "BOOT28-ENG-APEX-signing-policy-v1",
        "Invalid engineering APEX policy",
    )

    archive = archive_path(evidence)

    initial_hash = sha256(archive)

    with tempfile.TemporaryDirectory(
        prefix="boot28-apex-tools-",
        dir=directory.parent,
    ) as temporary:
        scratch = Path(temporary)
        tools = unpack_tools(archive, scratch / "tools")

        env = os.environ.copy()
        env["PATH"] = str(tools) + ":/usr/bin:/bin"
        env.pop("PYTHONPATH", None)

        records = {}

        for name in PACKAGES:
            package_scratch = scratch / name
            package_scratch.mkdir()

            if keys is not None:
                signing_scratch = package_scratch / "sign"
                signing_scratch.mkdir()

                source, original = native_apex(
                    evidence, name, signing_scratch,
                    tools, env,
                )

                private = regular_file(
                    keys, name + ".pem"
                )

                container_private = regular_file(
                    keys, name + ".container.pk8"
                )

                for secret in (private, container_private):
                    require(
                        not secret.stat().st_mode & 0o077,
                        "Unsafe engineering key permissions",
                    )

                regular_file(
                    keys, name + ".container.x509.pem"
                )

                public = directory / (name + ".public.pem")

                public.write_text(run([
                    "/usr/bin/openssl", "pkey",
                    "-in", private, "-pubout",
                ]))

                run([
                    tools / "sign_apex",
                    "--avbtool", tools / "avbtool",
                    "--payload_key", private,
                    "--container_key", keys / (name + ".container"),
                    original, directory / (name + ".apex"),
                ], env)

            verification = package_scratch / "verify"
            verification.mkdir()

            records[name] = check_signed(
                evidence, name, directory,
                verification, tools, env, policy,
            )

            print(
                "PASS: Both signatures and source content:",
                name,
                flush=True,
            )

        require(
            sha256(archive) == initial_hash,
            "Signing toolchain changed during execution",
        )

    return {
        "format": "BOOT28-ENG-signed-apex-v1",
        "build_variant": "eng",
        "evidence_dir": str(evidence.evidence_dir),
        "artifact_inventory_sha256": sha256(
            evidence.evidence_dir / "artifact-sha256.txt"
        ),
        "toolchain_sha256": initial_hash,
        "policy_sha256": sha256(POLICY),
        "packages": records,
        "compiled_artifacts_modified": False,
        "runtime_verified": False,
    }


def verify_signed_apexes(evidence):
    directory = evidence.evidence_dir / "signed-apex"

    recorded = json.loads(
        regular_file(directory, "signed-apex.json").read_text()
    )

    actual = execute(evidence, directory)

    require(
        recorded == actual,
        "Signed APEX provenance mismatch",
    )

    return actual


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument("operation", choices=["sign", "verify"])
    parser.add_argument("--aosp-out", type=Path, required=True)
    parser.add_argument("--build-evidence", type=Path, required=True)
    parser.add_argument("--keys", type=Path)

    args = parser.parse_args()

    evidence = EngEvidence(
        args.aosp_out, args.build_evidence
    )

    destination = evidence.evidence_dir / "signed-apex"

    if args.operation == "verify":
        require(
            args.keys is None,
            "Verification does not require private keys",
        )

        verify_signed_apexes(evidence)
        print("PASS: Independent signed APEX verification")
        return

    require(args.keys is not None, "Signing keys required")

    keys = args.keys.resolve(strict=True)

    require(
        keys.is_dir() and not keys.stat().st_mode & 0o077,
        "Unsafe signing directory",
    )

    require(
        not destination.exists() and not destination.is_symlink(),
        "Existing signed APEX output preserved",
    )

    temporary = Path(tempfile.mkdtemp(
        prefix=".signed-apex-",
        dir=evidence.evidence_dir,
    ))

    try:
        record = execute(evidence, temporary, keys)

        (temporary / "signed-apex.json").write_text(
            json.dumps(record, indent=2) + "\n"
        )

        require(
            not destination.exists()
            and not destination.is_symlink(),
            "Concurrent signing output appeared",
        )

        temporary.rename(destination)

    finally:
        if temporary.exists():
            shutil.rmtree(temporary)

    print("PASS: Native ENG signed APEX derivatives")
    print("Output:", destination)


if __name__ == "__main__":
    main()
