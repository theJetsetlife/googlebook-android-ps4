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


if __name__ == "__main__":
    unittest.main()
