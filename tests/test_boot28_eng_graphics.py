"""Strict ENG graphics staging regression tests."""

import sys as _sys
from pathlib import Path as _Path
for _dir in (_Path(__file__).resolve().parents[1] / "scripts", _Path(__file__).resolve().parent):
    if str(_dir) not in _sys.path:
        _sys.path.insert(0, str(_dir))
import json
import subprocess
import sys
import unittest

import test_boot28_eng_bundle as fixtures

from boot28_eng_provenance import sha256


class EngGraphicsTests(unittest.TestCase):

    def setUp(self):
        fixture = fixtures.EngBundleTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()

        self.root = fixture.root
        self.out = fixture.out
        self.record = fixture.record
        self.vendor = self.out / "target/product/ps4/system/vendor"

        self.overlay = self.root / "source-overlay"
        self.base = self.root / "base-vendor"
        self.output = self.root / "graphics-candidate"

        self.overlay.mkdir()
        self.base.mkdir()

        (self.overlay / "BOOT28-HWC3-overlay.json").write_text(
            json.dumps({"overlay": {}})
        )

        self.legacy_relative = (
            "target/product/ps4/system/vendor/"
            "lib64/hw/gralloc.minigbm.so"
        )

        self.legacy = self.out / self.legacy_relative
        self.legacy.parent.mkdir(parents=True, exist_ok=True)
        self.legacy.write_bytes(b"synthetic ENG legacy gralloc")

        self.inventory = self.record / "artifact-sha256.txt"

        with self.inventory.open("a") as stream:
            stream.write(
                f"{sha256(self.legacy)}  {self.legacy_relative}\n"
            )

        old_legacy = (
            self.overlay / "vendor/lib64/hw/gralloc.minigbm.so"
        )

        old_legacy.parent.mkdir(parents=True)
        old_legacy.write_bytes(b"historical non-ENG artifact")

    def stage(self, vendor=None):
        return subprocess.run(
            [
                sys.executable,
                str(
                    fixtures.ROOT
                    / "scripts/stage-minigbm-vendor-candidate.py"
                ),
                "--source-overlay",
                str(self.overlay),
                "--build-vendor",
                str(vendor or self.vendor),
                "--base-vendor-data",
                str(self.base),
                "--output",
                str(self.output),
                "--aosp-out",
                str(self.out),
                "--build-evidence",
                str(self.record),
            ],
            capture_output=True,
            text=True,
        )

    def assert_rejected(self, result):
        self.assertNotEqual(
            result.returncode,
            0,
            result.stdout + result.stderr,
        )

        self.assertIn(
            "ENG graphics staging rejected",
            result.stdout + result.stderr,
        )

        self.assertFalse(self.output.exists())

    def test_complete_eng_graphics_stack(self):
        result = self.stage()

        self.assertEqual(
            result.returncode,
            0,
            result.stdout + result.stderr,
        )

        manifest = json.loads(
            (
                self.output / "BOOT28-HWC3-overlay.json"
            ).read_text()
        )

        stack = manifest["minigbm_rebuilt_stack"]

        self.assertEqual(stack["build_variant"], "eng")
        self.assertEqual(len(stack["artifact_sha256"]), 7)
        self.assertFalse(
            stack["compiled_artifact_fallback_allowed"]
        )

        staged = (
            self.output / "vendor/lib64/hw/gralloc.minigbm.so"
        )

        self.assertEqual(
            staged.read_bytes(),
            self.legacy.read_bytes(),
        )

        for relative, digest in stack["artifact_sha256"].items():
            self.assertEqual(
                sha256(self.output / relative),
                digest,
            )

    def test_missing_legacy_gralloc_rejected(self):
        self.legacy.unlink()
        self.assert_rejected(self.stage())

    def test_modified_legacy_gralloc_rejected(self):
        self.legacy.write_bytes(b"modified")
        self.assert_rejected(self.stage())

    def test_unrecorded_legacy_gralloc_rejected(self):
        lines = self.inventory.read_text().splitlines()

        lines = [
            line
            for line in lines
            if not line.endswith(self.legacy_relative)
        ]

        self.inventory.write_text(
            "\n".join(lines) + "\n"
        )

        self.assert_rejected(self.stage())

    def test_non_eng_compilation_rejected(self):
        configuration = (
            self.record / "product-build-configuration.txt"
        )

        configuration.write_text(
            configuration.read_text().replace(
                "TARGET_BUILD_VARIANT=eng",
                "TARGET_BUILD_VARIANT=userdebug",
            )
        )

        self.assert_rejected(self.stage())

    def test_external_vendor_tree_rejected(self):
        external = self.root / "external-vendor"
        external.mkdir()

        self.assert_rejected(self.stage(external))


if __name__ == "__main__":
    unittest.main()
