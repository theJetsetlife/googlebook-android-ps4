import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

EC_DIR = Path(__file__).resolve().parents[1] / "device" / "sony" / "ps4" / "ec"


class Ps4EcCoreTest(unittest.TestCase):
    def test_core_against_fake_sysfs(self):
        compiler = shutil.which("g++") or shutil.which("clang++")
        if compiler is None:
            self.skipTest("no C++ compiler available")

        with tempfile.TemporaryDirectory() as tmp:
            binary = Path(tmp) / "ec_core_test"
            subprocess.run(
                [compiler, "-std=c++17", "-Wall", "-Werror", "-o", str(binary),
                 str(EC_DIR / "tests" / "ec_core_test.cpp"), str(EC_DIR / "ec_core.cpp")],
                check=True,
            )
            result = subprocess.run([str(binary)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("ec_core tests passed", result.stdout)

    def test_service_declares_the_interface_the_clients_use(self):
        manifest = (EC_DIR / "vendor.google.desktop.ec-executor.xml").read_text()
        self.assertIn("<name>vendor.google.desktop</name>", manifest)
        self.assertIn("<version>2</version>", manifest)
        self.assertIn("IEcExecutor/default", manifest)
        rc = (EC_DIR / "ec-executor.rc").read_text()
        self.assertIn("service vendor.google.desktop.ec-executor /vendor/bin/hw/vendor.google.desktop.ec-executor", rc)
        self.assertIn("interface aidl vendor.google.desktop.IEcExecutor/default", rc)

    def test_crossystem_stand_in(self):
        compiler = shutil.which("g++") or shutil.which("clang++")
        if compiler is None:
            self.skipTest("no C++ compiler available")
        with tempfile.TemporaryDirectory() as tmp:
            binary = Path(tmp) / "crossystem_core_test"
            subprocess.run(
                [compiler, "-std=c++17", "-Wall", "-Werror", "-o", str(binary),
                 str(EC_DIR / "tests" / "crossystem_core_test.cpp"),
                 str(EC_DIR / "crossystem_core.cpp")],
                check=True,
            )
            result = subprocess.run([str(binary)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("crossystem_core_test OK", result.stdout)


if __name__ == "__main__":
    unittest.main()
