import hashlib
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "stage_mesa", REPO / "scripts/stage-boot28-mesa-prebuilts.py"
)
stage_mesa = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(stage_mesa)


class Args:
    def __init__(self, **values):
        self.__dict__.update(values)


class MesaPrebuiltTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        root = Path(self.temporary.name)
        self.candidate = root / "candidate"
        self.aosp = root / "aosp"
        self.aosp.mkdir()
        files = {}
        for index, relative in enumerate(stage_mesa.MODULES):
            path = self.candidate / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"\x7fELF" + bytes([index]) * 32)
            files[relative] = {"sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
        (self.candidate / "manifest.json").write_text(json.dumps({"files": files}))
        self.blueprint = root / "Android.bp"
        self.blueprint.write_text("// test\n")
        self.saved = (stage_mesa.PINS, stage_mesa.BLUEPRINT)
        stage_mesa.PINS = root / "prebuilts.json"
        stage_mesa.BLUEPRINT = self.blueprint

    def tearDown(self):
        stage_mesa.PINS, stage_mesa.BLUEPRINT = self.saved
        self.temporary.cleanup()

    def pin_and_stage(self):
        stage_mesa.pin(Args(candidate=self.candidate, vendor_build_prop_sha256="0" * 64))
        stage_mesa.stage(Args(candidate=self.candidate, aosp=self.aosp))

    def test_pinned_files_stage_and_check(self):
        self.pin_and_stage()
        pins = json.loads(stage_mesa.PINS.read_text())
        self.assertEqual(set(pins["files"]), set(stage_mesa.MODULES))
        stage_mesa.check(Args(aosp=self.aosp))

    def test_changed_staged_binary_is_rejected(self):
        self.pin_and_stage()
        staged = self.aosp / stage_mesa.STAGED_RELATIVE / "lib64/egl/libEGL_mesa.so"
        staged.write_bytes(b"changed")
        with self.assertRaises(SystemExit):
            stage_mesa.check(Args(aosp=self.aosp))

    def test_extra_staged_file_is_rejected(self):
        self.pin_and_stage()
        (self.aosp / stage_mesa.STAGED_RELATIVE / "lib64/extra.so").write_bytes(b"x")
        with self.assertRaises(SystemExit):
            stage_mesa.check(Args(aosp=self.aosp))

    def test_candidate_must_match_its_manifest(self):
        (self.candidate / "lib64/libgbm_mesa.so").write_bytes(b"other")
        with self.assertRaises(SystemExit):
            stage_mesa.pin(Args(candidate=self.candidate, vendor_build_prop_sha256="0" * 64))

    def test_repository_blueprint_declares_every_module(self):
        text = (REPO / "mesa/26.3.1/aosp/Android.bp").read_text()
        for relative, name in stage_mesa.MODULES.items():
            self.assertIn('name: "%s"' % name, text)
            self.assertIn('srcs: ["%s"]' % relative, text)


if __name__ == "__main__":
    unittest.main()
