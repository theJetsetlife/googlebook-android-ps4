"""Synthetic partition provenance acceptance tests."""

import sys as _sys
from pathlib import Path as _Path
for _dir in (_Path(__file__).resolve().parents[1] / "scripts", _Path(__file__).resolve().parent):
    if str(_dir) not in _sys.path:
        _sys.path.insert(0, str(_dir))
import unittest
from types import SimpleNamespace

import test_boot28_eng_bundle as fixtures

from boot28_eng_partition_inputs import (
    verify_partition_inputs,
)

from boot28_eng_provenance import (
    EvidenceError,
    sha256,
)
from boot28_eng_k04 import NAMES as K04_NAMES


class EngPartitionInputTests(unittest.TestCase):

    def setUp(self):
        fixture = fixtures.EngBundleTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()

        self.out = fixture.out
        self.record = fixture.record
        self.ps4 = self.out / "target/product/ps4"

        self.system_prop = self.add_artifact(
            "system/build.prop",
            b"ro.build.type=eng\nro.system.build.type=eng\n",
        )

        self.product_prop = self.add_artifact(
            "system/product/etc/build.prop",
            b"ro.build.type=eng\nro.product.build.type=eng\n",
        )

        self.keys = self.add_artifact(
            "system/product/etc/security/adb_keys",
            b"synthetic-key-fixture",
        )

        self.system = SimpleNamespace(
            aosp_out=self.out,
            build_evidence=self.record,
            system_build_prop=self.system_prop,
            runtime_apex=(
                self.ps4 / "system/apex/com.android.runtime.apex"
            ),
            bootstrap_linker=(
                self.ps4 / "system/bin/bootstrap/linker64"
            ),
            bootstrap_lib_dir=(
                self.ps4 / "system/lib64/bootstrap"
            ),
            init_binary=self.ps4 / "system/bin/init",
            replace_file=[],
            add_file=[],
            add_symlink=[],
            resume=False,
        )
        self.system.replace_file = [
            f"system/bin/{name}={self.ps4}/system/bin/{name}"
            for name in K04_NAMES
        ]

        self.product = SimpleNamespace(
            aosp_out=self.out,
            build_evidence=self.record,
            product_build_prop=self.product_prop,
            adb_keys=self.keys,
        )

    def add_artifact(self, relative, data):
        path = self.ps4 / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

        with (
            self.record / "artifact-sha256.txt"
        ).open("a") as stream:
            source_relative = path.relative_to(self.out).as_posix()

            stream.write(
                f"{sha256(path)}  {source_relative}\n"
            )

        return path

    def test_valid_system_inputs(self):
        result = verify_partition_inputs(self.system, "system")

        self.assertEqual(result["build_variant"], "eng")
        self.assertEqual(len(result["verified_inputs"]), 11)

    def test_valid_product_inputs(self):
        result = verify_partition_inputs(self.product, "product")

        self.assertEqual(result["build_variant"], "eng")
        self.assertEqual(len(result["verified_inputs"]), 2)

    def test_missing_runtime_apex_rejected(self):
        self.system.runtime_apex = None

        with self.assertRaises(EvidenceError):
            verify_partition_inputs(self.system, "system")

    def test_missing_k04_replacements_rejected(self):
        self.system.replace_file = []

        with self.assertRaises(EvidenceError):
            verify_partition_inputs(self.system, "system")

    def test_missing_bootstrap_libraries_rejected(self):
        self.system.bootstrap_lib_dir = None

        with self.assertRaises(EvidenceError):
            verify_partition_inputs(self.system, "system")

    def test_modified_system_property_rejected(self):
        self.system_prop.write_bytes(b"modified")

        with self.assertRaises(EvidenceError):
            verify_partition_inputs(self.system, "system")

    def test_modified_product_property_rejected(self):
        self.product_prop.write_bytes(b"modified")

        with self.assertRaises(EvidenceError):
            verify_partition_inputs(self.product, "product")

    def test_modified_adb_keys_rejected(self):
        self.keys.write_bytes(b"modified")

        with self.assertRaises(EvidenceError):
            verify_partition_inputs(self.product, "product")

    def test_wrong_compiled_source_rejected(self):
        self.system.init_binary = self.system.runtime_apex

        with self.assertRaises(EvidenceError):
            verify_partition_inputs(self.system, "system")

    def test_unrecorded_replacement_rejected(self):
        path = self.ps4 / "system/bin/unrecorded"
        path.write_bytes(b"unrecorded")

        self.system.replace_file = [
            *(
                f"system/bin/{name}={self.ps4}/system/bin/{name}"
                for name in K04_NAMES
            ),
            f"system/bin/example={path}",
        ]

        with self.assertRaises(EvidenceError):
            verify_partition_inputs(self.system, "system")

    def test_verified_replacement_accepted(self):
        path = self.add_artifact(
            "system/bin/example",
            b"synthetic ENG replacement",
        )

        self.system.replace_file = [
            *(
                f"system/bin/{name}={self.ps4}/system/bin/{name}"
                for name in K04_NAMES
            ),
            f"system/bin/example={path}",
        ]

        result = verify_partition_inputs(self.system, "system")

        self.assertIn(
            "system/bin/example",
            result["verified_inputs"],
        )

    def test_property_override_rejected(self):
        self.system.replace_file = [
            f"system/build.prop={self.system_prop}"
        ]

        with self.assertRaises(EvidenceError):
            verify_partition_inputs(self.system, "system")

    def test_verified_symlink_accepted(self):
        self.system.add_symlink = [
            "system/bin/logpersist.cat=logpersist.start,0,2000,u:object_r:system_file:s0"
        ]

        result = verify_partition_inputs(self.system, "system")

        self.assertEqual(
            result["verified_inputs"]["system/bin/logpersist.cat"]["kind"],
            "symlink",
        )

    def test_unrecorded_symlink_rejected(self):
        self.system.add_symlink = [
            "system/bin/unknown=init,0,2000,u:object_r:system_file:s0"
        ]

        with self.assertRaises(EvidenceError):
            verify_partition_inputs(self.system, "system")

    def test_non_eng_evidence_rejected(self):
        path = self.record / "product-build-configuration.txt"

        path.write_text(
            path.read_text().replace(
                "TARGET_BUILD_VARIANT=eng",
                "TARGET_BUILD_VARIANT=userdebug",
            )
        )

        with self.assertRaises(EvidenceError):
            verify_partition_inputs(self.system, "system")

        with self.assertRaises(EvidenceError):
            verify_partition_inputs(self.product, "product")

    def test_unbound_resume_rejected(self):
        self.system.resume = True

        with self.assertRaises(EvidenceError):
            verify_partition_inputs(self.system, "system")


if __name__ == "__main__":
    unittest.main()
