
import sys as _sys
from pathlib import Path as _Path
for _dir in (_Path(__file__).resolve().parents[1] / "scripts", _Path(__file__).resolve().parent):
    if str(_dir) not in _sys.path:
        _sys.path.insert(0, str(_dir))
import copy
import json
import runpy
import unittest
from pathlib import Path
from types import SimpleNamespace

recipe = runpy.run_path(
    "scripts/build-boot28-eng-candidate.py"
)


class EngRecipeTests(unittest.TestCase):

    def setUp(self):
        self.policy = recipe["policy_template"]()

        for record in self.policy["system_files"].values():
            record["operation"] = "replace"

        for record in self.policy["system_symlinks"].values():
            record.update({
                "uid": 0,
                "gid": 0,
                "label": "u:object_r:synthetic_test:s0",
            })

        for records in self.policy["vendor_files"].values():
            for name in records:
                records[name] = "replace"

        self.source = {
            "format": "BOOT28-G01-source-inputs-v1",
            "physical_storage_written": False,
            "source_raw": "/source/original.raw",
            "partitions": {
                name: {"path": "/source/" + name + ".img"}
                for name in recipe["REQUIRED_SOURCE"]
            },
        }

        self.args = SimpleNamespace(
            aosp_root=Path("/aosp"),
            aosp_out=Path("/eng"),
            build_evidence=Path("/eng/evidence"),
            avb_key=Path("/keys/avb.pem"),
            output=Path("/candidate"),
        )

    def plan(self):
        return recipe["make_plan"](
            self.args,
            self.source,
            self.policy,
        )

    def test_complete_pipeline(self):
        self.assertEqual(
            list(self.plan()["commands"]),
            [
                "export", "verify_export",
                "system", "product", "vendor", "gbvendor",
                "system_ext", "init_boot", "efi", "verify_efi",
                "vbmeta", "assemble",
            ],
        )

    def test_plan_cannot_authorize_execution(self):
        self.assertFalse(
            self.plan()["execution_authorized"]
        )

    def test_no_automatic_key_generation(self):
        self.assertNotIn(
            "--generate-key",
            self.plan()["commands"]["vbmeta"],
        )

    def test_no_historical_fallback(self):
        self.assertFalse(
            self.plan()["compiled_artifact_fallback_allowed"]
        )

    def test_all_seven_reports(self):
        command = self.plan()["commands"]["assemble"]

        for name in (
            "system", "product", "vendor", "system-ext",
            "gbvendor", "init-boot", "vbmeta",
        ):
            self.assertIn("--" + name + "-report", command)

    def test_unresolved_policy_rejected(self):
        self.policy = recipe["policy_template"]()

        with self.assertRaises(ValueError):
            self.plan()

    def test_missing_source_rejected(self):
        del self.source["partitions"]["system_ext_a"]

        with self.assertRaises(ValueError):
            self.plan()

    def test_missing_graphics_policy_rejected(self):
        self.policy["vendor_files"]["GBVENDOR"].clear()

        with self.assertRaises(ValueError):
            self.plan()

    def test_native_artifact_paths(self):
        command = self.plan()["commands"]["system"]

        self.assertIn(
            "/eng/target/product/ps4/system/apex/com.android.runtime.apex",
            command,
        )

    def test_aliased_vendor_source_uses_the_built_install_name(self):
        for stage in ("vendor", "gbvendor"):
            command = self.plan()["commands"][stage]
            sources = [
                item.split("=", 1)[1]
                for item in command
                if item.startswith("bin/crossystem=")
            ]

            if stage == "vendor":
                self.assertEqual(
                    sources,
                    ["/eng/target/product/ps4/system/vendor/bin/crossystem.ps4"],
                )

            for source in sources:
                self.assertTrue(source.endswith("crossystem.ps4"))

    def test_signed_policy_replaces_native_r01_and_k04_outputs(self):
        policy_path = (
            recipe["REPO"]
            / "docs/BOOT28/eng-component-policy.json"
        )
        policy = json.loads(policy_path.read_text())
        args = copy.deepcopy(self.args)
        args.avb_key = Path("/keys/vbmeta.pem")

        plan = recipe["make_signed_plan"](
            args,
            self.source,
            policy,
        )
        command = plan["commands"]["system"]

        for name in (
            "system/lib64/libcrypto.so",
            "system/lib64/libssl.so",
            "system/lib64/libz.so",
            "system/lib64/libhwui.so",
            "system/bin/vold",
            "system/bin/surfaceflinger",
            "system/bin/cameraserver",
            "system/bin/audioserver",
            "system/lib64/libaudioprocessing.so",
            "system/lib64/libaudioutils.so",
            "system/lib64/libblas.so",
            "system/lib64/libFFTEm.so",
            "system/bin/fsck.exfat",
            "system/bin/mkfs.exfat",
        ):
            with self.subTest(name=name):
                self.assertEqual(
                    policy["system_files"][name],
                    {"operation": "replace"},
                )
                self.assertIn(
                    name + "=/eng/target/product/ps4/" + name,
                    command,
                )

    def test_invalid_new_file_metadata_rejected(self):
        self.policy["system_files"]["system/bin/logcatd"] = {
            "operation": "add",
        }

        with self.assertRaises(ValueError):
            self.plan()


if __name__ == "__main__":
    unittest.main()
