"""Strict BOOT28 PS4 ENG compilation provenance validation."""

import hashlib
import re
from pathlib import Path


REQUIRED_CONFIGURATION = {
    "TARGET_PRODUCT": "gb01_ps4",
    "TARGET_RELEASE": "cp2a",
    "TARGET_BUILD_VARIANT": "eng",
    "TARGET_ARCH": "x86_64",
    "TARGET_ARCH_VARIANT": "jaguar",
    "TARGET_CPU_VARIANT": "generic",
}

LUNCH_TARGET = "gb01_ps4-cp2a-eng"


class EvidenceError(ValueError):
    pass


def sha256(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def parse_properties(text):
    result = {}

    for line in text.splitlines():
        if "=" not in line:
            continue

        key, value = line.split("=", 1)

        if key in result:
            raise EvidenceError(f"Duplicate evidence property: {key}")

        result[key] = value

    return result


def safe_relative(value):
    path = Path(value)

    if (
        path.is_absolute()
        or ".." in path.parts
        or not path.parts
        or path.as_posix() != value
    ):
        raise EvidenceError(f"Unsafe artifact path: {value}")

    return path


def regular_file(root, relative):
    path = root / safe_relative(relative)

    if path.is_symlink() or not path.is_file():
        raise EvidenceError(f"Missing regular file: {path}")

    if path.resolve(strict=True) != path:
        raise EvidenceError(f"Redirected file rejected: {path}")

    return path


class EngEvidence:
    def __init__(self, out_dir, evidence_dir):
        self.out_dir = Path(out_dir).expanduser().resolve(strict=True)
        self.evidence_dir = Path(evidence_dir).expanduser().resolve(strict=True)

        expected_root = self.out_dir / "boot28-build-evidence"

        if not self.evidence_dir.is_relative_to(expected_root):
            raise EvidenceError(
                "Build evidence must belong to the selected OUT_DIR"
            )

        required = (
            "product-build-configuration.txt",
            "build-environment.txt",
            "build-summary.txt",
            "artifact-sha256.txt",
            "resolved-manifest.xml",
            "source-parity.json",
            "source-input-check.txt",
            "build.log",
        )

        for name in required:
            path = regular_file(self.evidence_dir, name)

            if path.stat().st_size == 0:
                raise EvidenceError(f"Empty evidence file: {name}")

        self.configuration = parse_properties(
            self.read("product-build-configuration.txt")
        )

        for key, expected in REQUIRED_CONFIGURATION.items():
            actual = self.configuration.get(key)

            if actual != expected:
                raise EvidenceError(
                    f"{key}: expected {expected!r}, got {actual!r}"
                )

        environment = parse_properties(
            self.read("build-environment.txt").split(
                "--- host ---", 1
            )[0]
        )

        if environment.get("out_dir") != str(self.out_dir):
            raise EvidenceError("Recorded OUT_DIR mismatch")

        manifest = self.evidence_dir / "resolved-manifest.xml"

        if environment.get("resolved_manifest_sha256") != sha256(manifest):
            raise EvidenceError("Resolved source manifest hash mismatch")

        summary = parse_properties(
            self.read("build-summary.txt").split(
                "ninja_summary:", 1
            )[0]
        )

        if summary.get("build_status") != "0":
            raise EvidenceError("Successful compilation evidence required")

        hash_file = self.evidence_dir / "artifact-sha256.txt"

        if summary.get("artifact_sha256") != str(hash_file):
            raise EvidenceError("Artifact inventory reference mismatch")

        self.artifacts = {}

        for line in hash_file.read_text().splitlines():
            match = re.fullmatch(
                r"([0-9a-f]{64}) [ *](.+)", line
            )

            if not match:
                raise EvidenceError("Malformed artifact hash inventory")

            digest, relative = match.groups()
            safe_relative(relative)

            if not relative.startswith("target/product/ps4/"):
                raise EvidenceError(
                    f"Non-PS4 artifact rejected: {relative}"
                )

            if relative in self.artifacts:
                raise EvidenceError(
                    f"Duplicate artifact record: {relative}"
                )

            self.artifacts[relative] = digest

        if not self.artifacts:
            raise EvidenceError("Empty artifact inventory")

        from boot28_eng_k04 import validate_native_artifacts
        try:
            validate_native_artifacts(self)
        except (ValueError, OSError, KeyError) as exc:
            raise EvidenceError(str(exc)) from exc

    def read(self, name):
        return regular_file(
            self.evidence_dir, name
        ).read_text(encoding="utf-8")

    def require_artifact(self, relative):
        relative = str(relative)
        safe_relative(relative)

        expected = self.artifacts.get(relative)

        if expected is None:
            raise EvidenceError(
                f"Artifact has no ENG build evidence: {relative}"
            )

        path = regular_file(self.out_dir, relative)
        actual = sha256(path)

        if actual != expected:
            raise EvidenceError(
                f"ENG artifact checksum mismatch: {relative}"
            )

        return path

    def require_source(self, source):
        source = Path(source).expanduser().absolute()

        if not source.is_relative_to(self.out_dir):
            raise EvidenceError(
                f"Artifact is outside the verified ENG OUT_DIR: {source}"
            )

        relative = source.relative_to(self.out_dir).as_posix()
        return self.require_artifact(relative)


