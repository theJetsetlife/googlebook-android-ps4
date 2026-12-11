
import sys as _sys
from pathlib import Path as _Path
for _dir in (_Path(__file__).resolve().parents[1] / "scripts", _Path(__file__).resolve().parent):
    if str(_dir) not in _sys.path:
        _sys.path.insert(0, str(_dir))
import json
import tempfile
import unittest
from pathlib import Path

from boot28_eng_efi_packager import (
    HOST_TOOL,
    PRODUCT,
    REQUIRED_VENDOR,
    digest,
    load_policy,
    metadata_mapping,
    stage_metadata,
    stage_vendor,
    verify_host_tool,
)


class SyntheticEvidence:

    def __init__(self, root):
        self.out_dir = root / "out"
        self.evidence_dir = root / "evidence"

        self.out_dir.mkdir()
        self.evidence_dir.mkdir()

        self.hashes = {}

    def add(self, relative, payload):
        path = self.out_dir / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(payload)

        self.hashes[relative] = digest(payload)

        return path

    def require_artifact(self, relative):
        path = self.out_dir / relative

        if relative not in self.hashes:
            raise ValueError("Unrecorded artifact")

        if not path.is_file():
            raise ValueError("Missing artifact")

        if digest(path.read_bytes()) != self.hashes[relative]:
            raise ValueError("Artifact checksum mismatch")


class EfiPackagerTests(unittest.TestCase):

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()

        self.addCleanup(self.temp.cleanup)

        self.root = Path(self.temp.name)
        self.evidence = SyntheticEvidence(self.root)

        self.policy = {
            "format": "BOOT28-ENG-EFI-fs-config-v1",
            "lunch_target": "gb01_ps4-cp2a-eng",
            "host_tool": HOST_TOOL,
            "required_configurations": 12,
            "allow_empty_configuration_files": True,
            "allow_host_configuration_fallback": False,
            "metadata_inputs": metadata_mapping(),
        }

        for source in metadata_mapping().values():
            self.evidence.add(source, b"")

        for name in REQUIRED_VENDOR:
            self.evidence.add(
                PRODUCT + "vendor_ramdisk/" + name,
                b"synthetic native resource",
            )

        self.tool = self.evidence.add(
            HOST_TOOL, b"synthetic host tool"
        )

        self.tool.chmod(0o755)

        self.manifest = (
            self.evidence.evidence_dir
            / "host-tool-sha256.txt"
        )

        self.manifest.write_text(
            digest(self.tool.read_bytes())
            + "  " + HOST_TOOL + "\n"
        )

    def test_complete_metadata(self):
        inventory = stage_metadata(
            self.evidence,
            self.root / "metadata",
            self.policy,
        )

        self.assertEqual(len(inventory), 12)

        for name in inventory:
            path = self.root / "metadata" / name
            self.assertTrue(path.is_file())
            self.assertEqual(path.read_bytes(), b"")

    def test_missing_metadata(self):
        source = next(iter(metadata_mapping().values()))

        (self.evidence.out_dir / source).unlink()

        with self.assertRaises(ValueError):
            stage_metadata(
                self.evidence,
                self.root / "metadata",
                self.policy,
            )

    def test_tampered_metadata(self):
        source = next(iter(metadata_mapping().values()))

        (self.evidence.out_dir / source).write_bytes(b"changed")

        with self.assertRaises(ValueError):
            stage_metadata(
                self.evidence,
                self.root / "metadata",
                self.policy,
            )

    def test_verified_vendor_staging(self):
        inventory = stage_vendor(
            self.evidence,
            self.root / "vendor",
            REQUIRED_VENDOR,
        )

        self.assertEqual(set(inventory), REQUIRED_VENDOR)

    def test_unapproved_vendor_path(self):
        with self.assertRaises(ValueError):
            stage_vendor(
                self.evidence,
                self.root / "vendor",
                REQUIRED_VENDOR | {"system/bin/toybox"},
            )

    def test_verified_host_tool(self):
        self.assertEqual(
            verify_host_tool(self.evidence),
            self.tool,
        )

    def test_tampered_host_tool(self):
        self.tool.write_bytes(b"modified")

        with self.assertRaises(ValueError):
            verify_host_tool(self.evidence)

    def test_host_tool_redirected(self):
        self.tool.unlink()

        other = self.root / "other"
        other.write_bytes(b"synthetic host tool")

        self.tool.symlink_to(other)

        with self.assertRaises(ValueError):
            verify_host_tool(self.evidence)

    def test_valid_policy(self):
        path = self.root / "policy.json"
        path.write_text(json.dumps(self.policy))

        self.assertEqual(load_policy(path), self.policy)

    def test_host_fallback_policy_rejected(self):
        self.policy["allow_host_configuration_fallback"] = True

        path = self.root / "policy.json"
        path.write_text(json.dumps(self.policy))

        with self.assertRaises(ValueError):
            load_policy(path)


if __name__ == "__main__":
    unittest.main()
