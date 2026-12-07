"""Recipe validation tests for scripts/build-boot28-candidate.py (no images needed)."""

from pathlib import Path
import copy
import importlib.util
import json
import shutil
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/build-boot28-candidate.py"
RECIPES = ROOT / "docs/BOOT28/recipes"


def load_tool():
    spec = importlib.util.spec_from_file_location("boot28_candidate_pipeline", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class RecipeCheckTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tool = load_tool()
        cls.base = json.loads((RECIPES / "candidate024.json").read_text())

    def recipe_with_apex(self):
        recipe = copy.deepcopy(self.base)
        name = "com.example.test.apex"
        recipe["inputs"]["apex_src"] = {"path": "${BUILD_ROOT}/x.apex", "sha256": "0" * 64}
        recipe["inputs"]["jar"] = {"path": "${BUILD_ROOT}/signapk.jar", "sha256": "1" * 64}
        recipe["inputs"]["jni"] = {"path": "${BUILD_ROOT}/jni.so", "sha256": "2" * 64}
        recipe["tools"].update({"signapk_jar": "input:jar", "signapk_jni": "input:jni"})
        recipe["apexes"] = {name: {"source": "input:apex_src",
                                   "replace": {"lib64/libcrypto.so": "input:jaguar_libcrypto"},
                                   "payload_key": "k.pem", "container_key": "c"}}
        recipe["system"]["replace"]["system/apex/" + name] = "apex:" + name
        recipe["expected"]["apexes"] = {name: "3" * 64}
        return recipe

    def test_checked_in_recipes_are_well_formed(self):
        for path in sorted(RECIPES.glob("candidate*.json")):
            recipe = self.tool.load_recipe(path)
            if all(step in recipe["expected"] for step in self.tool.STEP_OUTPUT):
                self.tool.check_recipe(recipe)

    def test_apex_recipe_is_accepted(self):
        self.tool.check_recipe(self.recipe_with_apex())

    def test_built_apex_must_be_installed(self):
        recipe = self.recipe_with_apex()
        recipe["system"]["replace"].pop("system/apex/com.example.test.apex")
        with self.assertRaises(self.tool.RecipeError):
            self.tool.check_recipe(recipe)

    def test_apex_reference_needs_an_apexes_entry(self):
        recipe = self.recipe_with_apex()
        recipe["system"]["replace"]["system/apex/other.apex"] = "apex:other.apex"
        with self.assertRaises(self.tool.RecipeError):
            self.tool.check_recipe(recipe)

    def test_every_apex_needs_an_expected_hash(self):
        recipe = self.recipe_with_apex()
        recipe["expected"]["apexes"] = {}
        with self.assertRaises(self.tool.RecipeError):
            self.tool.check_recipe(recipe)

    def test_gbvendor_addition_must_resolve(self):
        recipe = copy.deepcopy(self.base)
        recipe["gbvendor"]["add"] = {"etc/init/x.rc": "repo:does/not/exist.rc"}
        with self.assertRaises(self.tool.RecipeError):
            self.tool.check_recipe(recipe)

    def test_gbvendor_addition_is_passed_to_vendor_tool(self):
        recipe = copy.deepcopy(self.base)
        recipe["gbvendor"]["add"] = {"etc/init/init.boot28-qemu.rc":
                                     "repo:device/sony/ps4/qemu/init.boot28-qemu.rc"}
        self.tool.check_recipe(recipe)

    def test_apex_output_path(self):
        out = self.tool.apex_output(Path("/w"), "com.example.test.apex")
        self.assertEqual(out, Path("/w/apexes/com.example.test/com.example.test.apex"))



class FreeSpaceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tool = load_tool()

    def usage(self, free_gib):
        return mock.patch.object(self.tool.shutil, "disk_usage",
                                 return_value=shutil._ntuple_diskusage(0, 0, int(free_gib * 2**30)))

    def test_full_disk_blocks_assembly(self):
        with tempfile.TemporaryDirectory() as tmp, self.usage(2.7):
            need, free, checked = self.tool.free_space_shortfall(Path(tmp) / "new/work", "assemble")
        self.assertEqual(need, self.tool.STEP_FREE_GIB["assemble"])
        self.assertAlmostEqual(free, 2.7)
        self.assertEqual(checked, Path(tmp))

    def test_enough_space_passes(self):
        with tempfile.TemporaryDirectory() as tmp, self.usage(185):
            for step in self.tool.STEPS:
                self.assertIsNone(self.tool.free_space_shortfall(Path(tmp), step))


if __name__ == "__main__":
    unittest.main()
