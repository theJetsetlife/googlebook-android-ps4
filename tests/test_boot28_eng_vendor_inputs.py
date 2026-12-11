"""Synthetic ENG vendor and GBVENDOR provenance tests."""

import sys as _sys
from pathlib import Path as _Path
for _dir in (_Path(__file__).resolve().parents[1] / "scripts", _Path(__file__).resolve().parent):
    if str(_dir) not in _sys.path:
        _sys.path.insert(0, str(_dir))
import unittest
from types import SimpleNamespace

import test_boot28_eng_bundle as fixtures

from boot28_eng_provenance import EvidenceError, sha256

from boot28_eng_vendor_inputs import (
    GRAPHICS_ARTIFACTS,
    SERVICE_OVERRIDES,
    SOURCE_ALIASES,
    VENDOR_ARTIFACTS,
    verify_vendor_inputs,
    verify_vendor_properties,
)


class EngVendorInputTests(unittest.TestCase):

    def setUp(self):
        fixture = fixtures.EngBundleTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()

        self.out = fixture.out
        self.record = fixture.record
        self.vendor = self.out / "target/product/ps4/system/vendor"

        self.prop = self.add_artifact(
            "build.prop",
            b"ro.vendor.build.type=eng\n",
        )

        self.legacy = self.add_artifact(
            "lib64/hw/gralloc.minigbm.so",
            b"synthetic ENG gralloc",
        )

        self.args = SimpleNamespace(
            aosp_out=self.out,
            build_evidence=self.record,
            source_gbvendor_image=None,
            vendor_build_prop=self.prop,
            replacement=[
                f"vendor/{relative}={self.vendor / SOURCE_ALIASES.get(relative, relative)}"
                for relative in sorted(VENDOR_ARTIFACTS)
            ],
            addition=[],
            upsert=[],
        )

    def add_artifact(self, relative, contents):
        path = self.vendor / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(contents)

        inventory = self.record / "artifact-sha256.txt"

        with inventory.open("a") as stream:
            stream.write(
                f"{sha256(path)}  "
                f"{path.relative_to(self.out).as_posix()}\n"
            )

        return path

    def test_valid_logical_vendor(self):
        result = verify_vendor_inputs(self.args)

        self.assertEqual(result["partition"], "vendor")
        self.assertEqual(result["build_variant"], "eng")
        self.assertEqual(len(result["verified_inputs"]), len(VENDOR_ARTIFACTS) + 1)

    def test_valid_gbvendor(self):
        self.args.source_gbvendor_image = "synthetic-base"

        result = verify_vendor_inputs(self.args)

        self.assertEqual(result["partition"], "GBVENDOR")
        self.assertFalse(
            result["compiled_artifact_fallback_allowed"]
        )

    def test_missing_gbvendor_graphics_artifact(self):
        self.args.source_gbvendor_image = "synthetic-base"
        self.args.replacement.pop()

        with self.assertRaises(EvidenceError):
            verify_vendor_inputs(self.args)

    def test_service_overrides_are_required_on_every_vendor_partition(self):
        for source in (None, "synthetic-base"):
            for missing in sorted(SERVICE_OVERRIDES):
                with self.subTest(source=source, missing=missing):
                    self.args.source_gbvendor_image = source
                    self.args.replacement = [
                        item for item in self.args.replacement
                        if not item.startswith(f"vendor/{missing}=")
                    ]

                    with self.assertRaises(EvidenceError):
                        verify_vendor_inputs(self.args)

    def test_service_overrides_only_disable_the_service(self):
        """Overrides may add `disabled`; every other line of the declaration must be kept."""
        from pathlib import Path

        root = Path(__file__).resolve().parents[1] / "device/sony/ps4"
        for relative in sorted(SERVICE_OVERRIDES):
            text = (root / "vendor" / relative).read_text()
            body = [line for line in text.splitlines()
                    if line and not line.lstrip().startswith("#")]
            self.assertTrue(any(line.startswith("service ") for line in body), relative)
            self.assertIn("    disabled", body, relative)

    def test_modified_graphics_binary(self):
        self.legacy.write_bytes(b"modified")

        with self.assertRaises(EvidenceError):
            verify_vendor_inputs(self.args)

    def test_non_eng_vendor_properties(self):
        for variant in ("user", "userdebug"):
            with self.subTest(variant=variant):
                data = f"ro.vendor.build.type={variant}\n".encode()

                with self.assertRaises(EvidenceError):
                    verify_vendor_properties(data)

    def test_duplicate_vendor_properties(self):
        with self.assertRaises(EvidenceError):
            verify_vendor_properties(
                b"ro.vendor.build.type=eng\n"
                b"ro.vendor.build.type=user\n"
            )

    def test_conflicting_global_property(self):
        with self.assertRaises(EvidenceError):
            verify_vendor_properties(
                b"ro.vendor.build.type=eng\n"
                b"ro.build.type=user\n"
            )

    def test_property_override_rejected(self):
        self.args.addition = [
            f"vendor/build.prop={self.prop}"
        ]

        with self.assertRaises(EvidenceError):
            verify_vendor_inputs(self.args)

    def test_incorrect_destination_source_rejected(self):
        self.args.replacement = [
            f"vendor/lib64/incorrect.so={self.legacy}"
        ]

        with self.assertRaises(EvidenceError):
            verify_vendor_inputs(self.args)

    def test_duplicate_destination_rejected(self):
        self.args.upsert = [
            self.args.replacement[0]
        ]

        with self.assertRaises(EvidenceError):
            verify_vendor_inputs(self.args)

    def test_non_eng_evidence_rejected(self):
        path = self.record / "product-build-configuration.txt"

        path.write_text(
            path.read_text().replace(
                "TARGET_BUILD_VARIANT=eng",
                "TARGET_BUILD_VARIANT=userdebug",
            )
        )

        with self.assertRaises(EvidenceError):
            verify_vendor_inputs(self.args)


if __name__ == "__main__":
    unittest.main()
