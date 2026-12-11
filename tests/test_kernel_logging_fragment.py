import unittest
from pathlib import Path

FRAGMENT = Path(__file__).resolve().parents[1] / "googlebook" / "kernel-boot24" / "logging.fragment.config"
REQUIRED = {
    "CONFIG_SOFTLOCKUP_DETECTOR",
    "CONFIG_DETECT_HUNG_TASK",
    "CONFIG_WQ_WATCHDOG",
    "CONFIG_NETCONSOLE_DYNAMIC",
    "CONFIG_PSTORE",
    "CONFIG_PSTORE_CONSOLE",
    "CONFIG_PSTORE_RAM",
}


def options():
    values = {}
    for line in FRAGMENT.read_text().splitlines():
        if line and not line.startswith("#"):
            key, _, value = line.partition("=")
            values[key] = value
    return values


class LoggingFragmentTest(unittest.TestCase):
    def test_every_required_option_is_built_in(self):
        values = options()
        self.assertEqual({key for key in REQUIRED if values.get(key) != "y"}, set())

    def test_no_option_turns_a_warning_into_a_panic(self):
        for key in options():
            self.assertNotIn("PANIC", key)

    def test_hung_task_timeout_is_sane(self):
        self.assertTrue(30 <= int(options()["CONFIG_DEFAULT_HUNG_TASK_TIMEOUT"]) <= 120)


if __name__ == "__main__":
    unittest.main()
