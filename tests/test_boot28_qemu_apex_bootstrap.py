import importlib.util
from pathlib import Path
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts/run-boot28-qemu-probe.py"
SPEC = importlib.util.spec_from_file_location("boot28_qemu_probe", SCRIPT)
PROBE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(PROBE)


class ApexBootstrapTests(unittest.TestCase):
    def test_completed_activation_and_init_status(self):
        log = """apexd-bootstrap: Successfully scanned 46 preinstalled APEXes duration=1925ms
apexd-bootstrap: Activated 46 packages. duration=976ms
init: Service 'apexd-bootstrap' (pid 172) exited with status 0 waiting took 3.827000 seconds
init: Sending SIGKILL to service 'apexd-bootstrap' (pid 172) process group...
"""
        self.assertEqual(PROBE.observe_apex_bootstrap(log), {
            "preinstalled_scanned": 46, "packages_activated": 46, "exit_status": 0,
            "signal": None, "failure_reboot_requested": False,
        })

    def test_new_attempt_and_main_apexd_cannot_supply_bootstrap_success(self):
        log = """apexd-bootstrap: Activated 46 packages.
init: Service 'apexd-bootstrap' (pid 172) exited with status 0
init: ... started service 'apexd-bootstrap' has pid 200
apexd-bootstrap: Successfully scanned 46 preinstalled APEXes duration=2469ms
apexd: Activated 46 packages.
init: Service 'apexd-bootstrap' (pid 200) received SIGSEGV waiting took 5.124000 seconds
init: Got shutdown_command 'reboot,bootloader,bootstrap-apexd-failed' Calling HandlePowerctlMessage()
"""
        self.assertEqual(PROBE.observe_apex_bootstrap(log), {
            "preinstalled_scanned": 46, "packages_activated": None, "exit_status": None,
            "signal": "SIGSEGV", "failure_reboot_requested": True,
        })

    def test_reboot_reason_alone_has_no_service_outcome(self):
        result = PROBE.observe_apex_bootstrap(
            "init: Got shutdown_command 'reboot,bootloader,bootstrap-apexd-failed'")
        self.assertTrue(result["failure_reboot_requested"])
        self.assertIsNone(result["exit_status"])
        self.assertIsNone(result["signal"])
        self.assertIsNone(result["packages_activated"])


if __name__ == "__main__":
    unittest.main()
