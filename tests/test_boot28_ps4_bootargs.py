import importlib.util
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/boot28-ps4-bootargs.py"
spec = importlib.util.spec_from_file_location("ps4_bootargs", SCRIPT)
bootargs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bootargs)

DIGEST = "ab" * 32
NETCONSOLE = "netconsole=6665@192.0.2.10/eth0,6666@192.0.2.20/02:00:00:00:00:01"


def build_words(**overrides):
    with tempfile.TemporaryDirectory() as directory:
        out = Path(directory) / "bootargs.txt"
        argv = ["build", "--vbmeta-digest", overrides.get("digest", DIGEST), "--vbmeta-size", "6720",
                "--build-id", overrides.get("build_id", "BOOT28-TEST"),
                "--netconsole-arg", overrides.get("netconsole", NETCONSOLE), "--out", str(out)]
        bootargs.main(argv)
        return out.read_text().split()


class Ps4BootargsTest(unittest.TestCase):
    def test_build_produces_a_valid_command_line(self):
        words = build_words()
        self.assertEqual(bootargs.check_words(words), [])
        self.assertIn(f"androidboot.vbmeta.digest={DIGEST}", words)
        self.assertIn("androidboot.init_rc=/system/etc/init/hw/init.boot28-ps4.rc", words)

    def test_the_old_vendor_rc_path_is_rejected(self):
        words = [w if not w.startswith("androidboot.init_rc=")
                 else "androidboot.init_rc=/vendor/etc/init/init.boot28-ps4.rc" for w in build_words()]
        self.assertTrue(any("init_rc" in p for p in bootargs.check_words(words)))

    def test_logging_arguments_are_required(self):
        words = [w for w in build_words() if not w.startswith("printk.time=")]
        self.assertTrue(any("printk.time" in p for p in bootargs.check_words(words)))
        words = [w for w in build_words() if not w.startswith("printk.devkmsg=")]
        self.assertTrue(any("devkmsg" in p for p in bootargs.check_words(words)))

    def test_duplicates_and_bad_values_are_rejected(self):
        words = build_words() + ["gb01.build=OTHER"]
        self.assertTrue(any("duplicate gb01.build" in p for p in bootargs.check_words(words)))
        with self.assertRaises(SystemExit):
            build_words(digest="not-a-digest")
        with self.assertRaises(SystemExit):
            build_words(netconsole="netconsole=bad")
        with self.assertRaises(SystemExit):
            build_words(build_id="has space")

    def test_base_file_carries_no_per_build_values(self):
        keys = {bootargs.key_of(w) for w in bootargs.read_base(bootargs.DEFAULT_BASE)}
        for key in ("androidboot.vbmeta.digest", "androidboot.vbmeta.size", "gb01.build", "netconsole"):
            self.assertNotIn(key, keys)

    def test_check_command_reports_failure(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bootargs.txt"
            path.write_text("console=tty0 panic=0")
            self.assertEqual(bootargs.main(["check", str(path)]), 1)
            path.write_text(" ".join(build_words()))
            self.assertEqual(bootargs.main(["check", str(path)]), 0)


if __name__ == "__main__":
    unittest.main()
