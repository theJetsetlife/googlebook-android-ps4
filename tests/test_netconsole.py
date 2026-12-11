import datetime
import importlib.util
import unittest
from pathlib import Path

SPEC = importlib.util.spec_from_file_location(
    "boot28_netconsole", Path(__file__).resolve().parents[1] / "scripts" / "boot28-netconsole.py")
nc = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(nc)


class NetconsoleTest(unittest.TestCase):
    def test_argument_format(self):
        self.assertEqual(
            nc.build_arg("192.0.2.20", "192.0.2.10", "AA:BB:CC:DD:EE:FF"),
            "netconsole=6665@192.0.2.20/eth0,6666@192.0.2.10/aa:bb:cc:dd:ee:ff")

    def test_rejects_bad_inputs(self):
        for kwargs in (
            dict(ps4_ip="192.0.2.300", host_ip="192.0.2.10", host_mac="aa:bb:cc:dd:ee:ff"),
            dict(ps4_ip="192.0.2.10", host_ip="192.0.2.10", host_mac="aa:bb:cc:dd:ee:ff"),
            dict(ps4_ip="192.0.2.20", host_ip="192.0.2.10", host_mac="aa:bb:cc"),
            dict(ps4_ip="192.0.2.20", host_ip="192.0.2.10", host_mac="aa:bb:cc:dd:ee:ff", dev="e th"),
        ):
            with self.assertRaises(ValueError):
                nc.build_arg(**kwargs)

    def test_cli_arg(self):
        self.assertEqual(nc.main(["arg", "--ps4-ip", "192.0.2.20", "--host-ip", "192.0.2.10",
                                  "--host-mac", "aa:bb:cc:dd:ee:ff"]), 0)
        self.assertEqual(nc.main(["arg", "--ps4-ip", "x", "--host-ip", "192.0.2.10",
                                  "--host-mac", "aa:bb:cc:dd:ee:ff"]), 2)

    def test_boot_start_gets_a_banner_and_boots_are_counted(self):
        now = datetime.datetime(2000, 1, 2, 3, 4, 5)
        data = b"[    9.1] init: a\n[    0.000000] Linux version 6.18\n[    0.1] next\n"
        out, number = nc.mark_boot_starts(data, now, 0)
        self.assertEqual(number, 1)
        self.assertEqual(out, b"[    9.1] init: a\n===== boot 1 began, received 2000-01-02 03:04:05 =====\n"
                              b"[    0.000000] Linux version 6.18\n[    0.1] next\n")
        out, number = nc.mark_boot_starts(b"[    0.000000] Linux version 6.18\n", now, number)
        self.assertEqual(number, 2)

    def test_data_without_a_kernel_start_is_unchanged(self):
        data = b"[   12.0] init: line\n"
        self.assertEqual(nc.mark_boot_starts(data, datetime.datetime.now(), 3), (data, 3))


if __name__ == "__main__":
    unittest.main()
