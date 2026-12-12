"""Give the Google APEXes in the system image a BoringSSL that runs natively on Jaguar.

Ruby's mainline APEXes bundle a BoringSSL built for an x86-64-v3 baseline with SHA, ADX and BMI2 enabled at
compile time: SHA-256 calls the SHA-NI routine directly, with no CPUID test. On the PS4 every hash in a
process that loads one of these copies (Conscrypt in system_server and every app, Wi-Fi, Bluetooth, ...)
traps into the kernel instruction emulator. The library verifies a hash of its own code when it loads (a
FIPS module), so it cannot be rewritten in place either.

The source-built libcrypto.so and libssl.so from this AOSP tree select their SHA, ADX and BMI2 paths at
run time from CPUID, so on Jaguar they take the SSSE3/AVX paths, and their own integrity hash is intact.
This module replaces only those two files inside each listed APEX, keeps every other payload file and its
metadata, and re-signs the package with engineering keys (scripts/build-boot28-apex-candidate.py).

An APEX is listed only when every BoringSSL symbol its other payload files import is exported by the
source-built pair; tests and the image link check enforce that. Tethering is not listed: its payload
imports 14 symbols of a newer BoringSSL API (EVP_PKEY_eq, CRYPTO_BUFFER_dup_ref, bssl:: internals).
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent

# APEX file under system/apex -> payload files replaced with the source-built copies.
PACKAGES = {
    "com.google.android.conscrypt.apex": ("lib64/libcrypto.so", "lib64/libssl.so"),
    "com.google.android.wifi.apex": ("lib64/libcrypto.so", "lib64/libssl.so"),
    "com.google.android.configinfrastructure.apex": ("lib64/libcrypto.so", "lib64/libssl.so"),
    "com.google.android.bt.apex": ("lib64/libcrypto.so",),
    "com.google.android.ondevicepersonalization.apex": ("lib64/libcrypto.so",),
}

EXCLUDED = {
    "com.google.android.tethering.apex":
        "payload imports BoringSSL symbols the source-built pair does not export",
}

SOURCES = {
    "lib64/libcrypto.so": "system/lib64/libcrypto.so",
    "lib64/libssl.so": "system/lib64/libssl.so",
}


def key_name(apex_file):
    """The engineering key name of an APEX that BOOT28 repacks (one key pair per package)."""
    if (not apex_file.startswith(("com.google.android.", "com.android.")) or not apex_file.endswith(".apex")
            or "/" in apex_file):
        raise ValueError("Not an Android APEX package name: " + apex_file)
    return apex_file[: -len(".apex")]


def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def public_identity(keys, name):
    avbpubkey = keys / (name + ".avbpubkey")
    certificate = keys / (name + ".container.x509.pem")
    der = subprocess.run(["/usr/bin/openssl", "x509", "-in", str(certificate), "-outform", "DER"],
                         check=True, stdout=subprocess.PIPE).stdout
    return {
        "public_key_sha256": sha256(avbpubkey),
        "container_certificate_sha256": hashlib.sha256(der).hexdigest(),
    }


def check_keys(keys, name):
    for suffix in (".pem", ".container.pk8"):
        secret = keys / (name + suffix)
        if not secret.is_file() or secret.is_symlink():
            raise SystemExit("Missing engineering APEX key: " + secret.name)
        if secret.stat().st_mode & 0o077:
            raise SystemExit("Unsafe engineering key permissions: " + secret.name)
    for suffix in (".avbpubkey", ".container.x509.pem"):
        public = keys / (name + suffix)
        if not public.is_file() or public.is_symlink():
            raise SystemExit("Missing engineering APEX public key: " + public.name)


def repack(apex, sources, keys, tools, avbtool, fsck_erofs, mkfs_erofs, scratch):
    """Repack one APEX with its source-built BoringSSL pair and return (output path, record)."""
    replacements = {path: sources[path] for path in PACKAGES[apex.name]}
    return repack_files(apex, replacements, keys, tools, avbtool, fsck_erofs, mkfs_erofs, scratch)


def repack_files(apex, replacements, keys, tools, avbtool, fsck_erofs, mkfs_erofs, scratch):
    """Repack one APEX with {payload path: replacement file} in a scratch directory.

    Returns (output path, record). The package is signed with its BOOT28 engineering key pair."""
    if not replacements:
        raise SystemExit("APEX repack without replacements: " + apex.name)
    name = key_name(apex.name)
    check_keys(keys, name)
    work = scratch / name
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    source = work / "source.apex"
    shutil.copyfile(apex, source)
    command = [sys.executable, "-I", str(SCRIPT_DIR / "build-boot28-apex-candidate.py"),
               "--apex", str(source)]
    for payload_path in sorted(replacements):
        command += ["--replacement", payload_path + "=" + str(replacements[payload_path])]
    command += [
        "--payload-key", str(keys / (name + ".pem")),
        "--container-key", str(keys / (name + ".container")),
        "--signapk-jar", str(tools / "framework/signapk.jar"),
        "--signapk-lib-dir", str(tools / "lib64"),
        "--avbtool", str(avbtool),
        "--fsck-erofs", str(fsck_erofs),
        "--mkfs-erofs", str(mkfs_erofs),
        "--output", str(work / "out"),
    ]
    result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if result.returncode != 0:
        raise SystemExit("APEX repack failed for " + apex.name + ":\n" + result.stdout[-4000:])
    output = work / "out" / "source.apex"
    if not output.is_file() or output.is_symlink():
        raise SystemExit("APEX repack produced no package: " + apex.name)
    record = {
        "apex": "system/apex/" + apex.name,
        "source_sha256": sha256(source),
        "output_sha256": sha256(output),
        "replaced": {path: sha256(replacements[path]) for path in sorted(replacements)},
        "engineering_key": public_identity(keys, name),
        "tool_report_sha256": sha256(work / "out" / "apex-candidate.json"),
    }
    return output, record


def unpack_signing_tools(archive, destination):
    from boot28_eng_apex_signing import unpack_tools
    unpack_tools(archive, destination)
    for relative in ("framework/signapk.jar", "lib64/libconscrypt_openjdk_jni.so"):
        path = destination / relative
        if not path.is_file() or path.is_symlink():
            raise SystemExit("Signing toolchain lacks " + relative)
    return destination


def make_ledger(records):
    return {
        "format": "BOOT28-ENG-apex-boringssl-v1",
        "packages": records,
        "excluded": EXCLUDED,
        "engineering_signed": True,
        "production_release": False,
    }


def write_ledger(path, records):
    path.write_text(json.dumps(make_ledger(records), indent=1, sort_keys=True) + "\n")
    os.chmod(path, 0o644)


def temporary_directory(parent):
    return tempfile.TemporaryDirectory(prefix="boot28-apex-boringssl-", dir=parent)
