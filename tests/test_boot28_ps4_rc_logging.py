import re
import unittest
from pathlib import Path

RC = Path(__file__).resolve().parents[1] / "device/sony/ps4/init/init.boot28-ps4.rc"


def service_block(text, name):
    match = re.search(rf"^service {re.escape(name)} .*?(?=^\S|\Z)", text, re.S | re.M)
    return match.group(0) if match else None


class Ps4RcLoggingTest(unittest.TestCase):
    def setUp(self):
        self.text = RC.read_text()

    def test_live_logcat_service_is_defined_and_started_on_boot(self):
        block = service_block(self.text, "boot28.klogcat")
        self.assertIsNotNone(block)
        self.assertIn("/dev/kmsg", block)
        self.assertRegex(self.text, r"(?m)^on boot\n(?:    .*\n)*?    start boot28\.klogcat$")

    def test_live_logcat_never_reads_the_kernel_buffer(self):
        # logd fills the kernel buffer from /dev/kmsg; reading it back would loop.
        block = service_block(self.text, "boot28.klogcat")
        buffers = re.search(r"-b (\S+)", block).group(1).split(",")
        self.assertNotIn("kernel", buffers)
        self.assertNotIn("all", buffers)

    def test_service_is_not_oneshot_so_it_follows_logd_restarts(self):
        self.assertNotIn("oneshot", service_block(self.text, "boot28.klogcat"))


if __name__ == "__main__":
    unittest.main()
