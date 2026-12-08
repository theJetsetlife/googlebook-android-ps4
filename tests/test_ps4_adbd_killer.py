"""Decision tests for the PS4 replacement of Ruby's vendor ADB guard script.

Ruby's shipped /vendor/bin/init.adbd-killer.sh reads the ChromeOS firmware GBB
ADB guard with futility, which cannot execute on PlayStation 4 hardware. The PS4
replacement keeps the vendor's ro.vendor.adbd.unsafe property contract and
decides from ro.debuggable instead. These tests pin that
decision so a later edit cannot silently enable an external ADB listener on a
production user build.
"""

from pathlib import Path
import shutil
import subprocess
import unittest


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "device/sony/ps4/vendor/init.adbd-killer.sh"
INIT_RC = ROOT / "device/sony/ps4/vendor/etc/init/init.adbd-killer.rc"
# The property contract this script must keep speaking.
TRIGGER_PROPERTY = "ro.vendor.adbd.unsafe"


def run_script(secure: str, debuggable: str, build_type: str) -> str:
    """Execute the script's decision with getprop and setprop stubbed out."""
    body = SCRIPT.read_text(encoding="utf-8")
    decision = body[body.index("ADB_ENABLED=0"):]
    stubs = (
        'getprop() { case "$1" in\n'
        f"  ro.secure) echo {secure} ;;\n"
        f"  ro.debuggable) echo {debuggable} ;;\n"
        f"  ro.build.type) echo {build_type} ;;\n"
        '  *) echo "$2" ;;\n'
        "esac; }\n"
        'setprop() { echo "SETPROP $1 $2"; }\n'
    )
    shell = shutil.which("sh")
    assert shell is not None
    completed = subprocess.run([shell], input=stubs + decision, text=True,
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                               timeout=30, check=True)
    return completed.stdout.strip()


class ADBGuardDecisionTests(unittest.TestCase):
    def test_userdebug_development_build_enables_external_listener(self):
        self.assertEqual(run_script("1", "1", "userdebug"),
                         f"SETPROP {TRIGGER_PROPERTY} 1")

    def test_debuggable_system_with_user_product_enables_listener(self):
        # Observed in Candidate 023: the userdebug system sets ro.debuggable=1,
        # then Ruby's user /product/build.prop overrides ro.build.type to
        # "user". The build-type string is not a reliable gate.
        self.assertEqual(run_script("1", "1", "user"),
                         f"SETPROP {TRIGGER_PROPERTY} 1")

    def test_eng_build_enables_external_listener(self):
        self.assertEqual(run_script("1", "1", "eng"),
                         f"SETPROP {TRIGGER_PROPERTY} 1")

    def test_insecure_build_keeps_upstream_behaviour(self):
        # Upstream enabled ADB whenever ro.secure=0; that path is preserved.
        self.assertEqual(run_script("0", "0", "user"),
                         f"SETPROP {TRIGGER_PROPERTY} 1")

    def test_production_user_build_does_not_enable_external_listener(self):
        self.assertEqual(run_script("1", "0", "user"), "")

    def test_non_debuggable_build_stays_closed_whatever_its_build_type(self):
        for build_type in ("user", "userdebug", "eng", "unknown"):
            with self.subTest(build_type=build_type):
                self.assertEqual(run_script("1", "0", build_type), "")

    def test_missing_properties_default_to_closed(self):
        self.assertEqual(run_script("1", "0", "unknown"), "")


class ADBGuardContractTests(unittest.TestCase):
    def test_native_trigger_binds_only_tcp_on_ps4(self):
        rc = INIT_RC.read_text(encoding="utf-8")
        trigger = rc.split("on property:ro.vendor.adbd.unsafe=1", 1)[1]
        self.assertIn("setprop service.adb.listen_addrs tcp:5555", trigger)
        self.assertNotIn('setprop service.adb.listen_addrs ""', trigger)
        self.assertNotIn("vsock:", trigger)

    def test_script_does_not_depend_on_chromeos_firmware_tooling(self):
        body = SCRIPT.read_text(encoding="utf-8")
        decision = body[body.index("ADB_ENABLED=0"):]
        self.assertNotIn("futility", decision)
        self.assertNotIn("gbb", decision)

    def test_script_does_not_weaken_adb_authentication(self):
        # The vendor mechanism governs the listening address only; key
        # authentication stays with ro.adb.secure and /product adb_keys. Only
        # executable lines are inspected: the header quotes the vendor rc file.
        body = SCRIPT.read_text(encoding="utf-8")
        code = "\n".join(line for line in body[body.index("ADB_ENABLED=0"):]
                         .splitlines() if not line.lstrip().startswith("#"))
        self.assertNotIn("adb_keys", code)
        self.assertNotIn("adbd", code.replace("ro.vendor.adbd.unsafe", ""))
        for forbidden in ("ro.adb.secure", "service.adb.listen_addrs"):
            self.assertNotIn(forbidden, code)

    def test_script_targets_the_vendor_shell_interpreter(self):
        self.assertTrue(SCRIPT.read_text(encoding="utf-8")
                        .startswith("#!/vendor/bin/sh"))


if __name__ == "__main__":
    unittest.main()
