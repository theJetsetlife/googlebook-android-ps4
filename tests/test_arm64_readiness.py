import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "boot28-arm64-readiness.py"


class Arm64ReadinessTest(unittest.TestCase):
    def run_check(self, prop_text):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "system"
            root.mkdir()
            (root / "build.prop").write_text(prop_text)
            return subprocess.run(
                [sys.executable, "-I", str(SCRIPT), "--system-root", str(root)],
                capture_output=True, text=True,
            )

    def test_bridge_disabled_is_not_ready(self):
        result = self.run_check("ro.dalvik.vm.native.bridge=0\n")
        self.assertEqual(result.returncode, 1)
        self.assertIn("NOT READY", result.stdout)
        self.assertIn("ro.dalvik.vm.native.bridge", result.stdout)

    def test_bridge_enabled_but_files_missing_is_not_ready(self):
        props = (
            "ro.dalvik.vm.native.bridge=libndk_translation.so\n"
            "ro.dalvik.vm.isa.arm64=x86_64\n"
            "ro.berberis.is_2nd_native_bridge=true\n"
            "ro.berberis.version=16.0.0\n"
        )
        result = self.run_check(props)
        self.assertEqual(result.returncode, 1)
        self.assertIn("NOT READY", result.stdout)


if __name__ == "__main__":
    unittest.main()
