"""Tests for scripts/check-android-kernel-config.py."""

from pathlib import Path
import importlib.util
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/check-android-kernel-config.py"


def load_tool():
    spec = importlib.util.spec_from_file_location("check_android_kernel_config", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class CompareTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tool = load_tool()

    def write(self, text):
        handle = tempfile.NamedTemporaryFile("w", suffix=".config", delete=False)
        handle.write(text)
        handle.close()
        self.addCleanup(Path(handle.name).unlink)
        return Path(handle.name)

    def test_missing_enabled_and_forbidden_options(self):
        required = self.tool.load(self.write(
            "CONFIG_NET_KEY=y\n# CONFIG_DEVMEM is not set\nCONFIG_HZ=250\nCONFIG_BINDER=y\n"))
        actual = self.tool.load(self.write(
            "# CONFIG_NET_KEY is not set\nCONFIG_DEVMEM=y\nCONFIG_HZ=100\nCONFIG_BINDER=m\n"))
        problems = {key: (want, have) for key, want, have in self.tool.compare(required, actual)}
        self.assertEqual(problems, {"CONFIG_NET_KEY": ("y", "n"),
                                    "CONFIG_DEVMEM": ("n", "y"),
                                    "CONFIG_HZ": ("250", "100")})

    def test_absent_option_counts_as_not_set(self):
        required = self.tool.load(self.write("# CONFIG_SYSVIPC is not set\nCONFIG_NET_KEY=y\n"))
        actual = self.tool.load(self.write("CONFIG_OTHER=y\n"))
        problems = [key for key, _want, _have in self.tool.compare(required, actual)]
        self.assertEqual(problems, ["CONFIG_NET_KEY"])


if __name__ == "__main__":
    unittest.main()
