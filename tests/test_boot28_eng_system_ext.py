"""Synthetic system_ext ENG provenance acceptance tests."""

import sys as _sys
from pathlib import Path as _Path
for _dir in (_Path(__file__).resolve().parents[1] / "scripts", _Path(__file__).resolve().parent):
    if str(_dir) not in _sys.path:
        _sys.path.insert(0, str(_dir))
import importlib.util
import unittest
from types import SimpleNamespace

import test_boot28_eng_bundle as fixtures

from boot28_eng_provenance import EvidenceError, sha256

spec = importlib.util.spec_from_file_location(
    "system_ext_builder",
    fixtures.ROOT
    / "scripts/build-system-ext-partition-candidate.py",
)

BUILDER = importlib.util.module_from_spec(spec)
spec.loader.exec_module(BUILDER)


class EngSystemExtTests(unittest.TestCase):

    def setUp(self):
        fixture = fixtures.EngBundleTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()

        self.out = fixture.out
        self.record = fixture.record
        self.root = self.out / "target/product/ps4/system_ext"

        self.prop = self.add_artifact(
            "etc/build.prop",
            b"ro.system_ext.build.type=eng\n",
        )

        self.library = self.add_artifact(
            "lib64/example.so",
            b"synthetic ENG library",
        )

        self.args = SimpleNamespace(
            aosp_out=self.out,
            build_evidence=self.record,
            system_ext_build_prop=self.prop,
            replacement=[],
        )

    def add_artifact(self, relative, contents):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(contents)

        with (
            self.record / "artifact-sha256.txt"
        ).open("a") as stream:
            stream.write(
                f"{sha256(path)}  "
                f"{path.relative_to(self.out).as_posix()}\n"
            )

        return path

    def test_valid_eng_property(self):
        report = BUILDER.verify_inputs(self.args)

        self.assertEqual(
            report["partition"],
            "system_ext",
        )

        self.assertEqual(
            report["build_variant"],
            "eng",
        )

    def test_non_eng_property_rejected(self):
        for variant in ("user", "userdebug"):
            with self.subTest(variant=variant):
                with self.assertRaises(EvidenceError):
                    BUILDER.validate_eng_properties(
                        f"ro.system_ext.build.type={variant}\n".encode()
                    )

    def test_missing_scoped_property_rejected(self):
        with self.assertRaises(EvidenceError):
            BUILDER.validate_eng_properties(
                b"ro.build.type=eng\n"
            )

    def test_conflicting_global_property_rejected(self):
        with self.assertRaises(EvidenceError):
            BUILDER.validate_eng_properties(
                b"ro.system_ext.build.type=eng\n"
                b"ro.build.type=user\n"
            )

    def test_duplicate_property_rejected(self):
        with self.assertRaises(EvidenceError):
            BUILDER.validate_eng_properties(
                b"ro.system_ext.build.type=eng\n"
                b"ro.system_ext.build.type=eng\n"
            )

    def test_ruby_properties_preserved(self):
        original = (
            b"ro.system_ext.build.type=user\n"
            b"ro.build.type=user\n"
            b"ro.example.ruby=preserve\n"
        )

        merged = BUILDER.merge_eng_properties(
            original,
            self.prop.read_bytes(),
        )

        self.assertIn(
            b"ro.example.ruby=preserve\n",
            merged,
        )

        self.assertIn(
            b"ro.system_ext.build.type=eng\n",
            merged,
        )

        self.assertIn(
            b"ro.build.type=eng\n",
            merged,
        )

    def test_modified_compiled_property_rejected(self):
        self.prop.write_bytes(b"modified")

        with self.assertRaises(EvidenceError):
            BUILDER.verify_inputs(self.args)

    def test_verified_replacement_accepted(self):
        self.args.replacement = [
            f"lib64/example.so={self.library}"
        ]

        report = BUILDER.verify_inputs(self.args)

        self.assertIn(
            "lib64/example.so",
            report["verified_inputs"],
        )

    def test_modified_replacement_rejected(self):
        self.library.write_bytes(b"modified")

        self.args.replacement = [
            f"lib64/example.so={self.library}"
        ]

        with self.assertRaises(EvidenceError):
            BUILDER.verify_inputs(self.args)

    def test_wrong_source_rejected(self):
        self.args.replacement = [
            f"lib64/incorrect.so={self.library}"
        ]

        with self.assertRaises(EvidenceError):
            BUILDER.verify_inputs(self.args)

    def test_duplicate_replacement_rejected(self):
        self.args.replacement = [
            f"lib64/example.so={self.library}",
            f"system_ext/lib64/example.so={self.library}",
        ]

        with self.assertRaises(EvidenceError):
            BUILDER.verify_inputs(self.args)

    def test_property_override_rejected(self):
        self.args.replacement = [
            f"etc/build.prop={self.prop}"
        ]

        with self.assertRaises(EvidenceError):
            BUILDER.verify_inputs(self.args)

    def test_non_eng_evidence_rejected(self):
        config = self.record / "product-build-configuration.txt"

        config.write_text(
            config.read_text().replace(
                "TARGET_BUILD_VARIANT=eng",
                "TARGET_BUILD_VARIANT=userdebug",
            )
        )

        with self.assertRaises(EvidenceError):
            BUILDER.verify_inputs(self.args)

    def test_wrong_avb_partition_rejected(self):
        with self.assertRaises(EvidenceError):
            BUILDER.parse_avb_info(
                "Partition Name: vendor\n"
            )


if __name__ == "__main__":
    unittest.main()
