"""The service inventory must classify failure impact the way Android init actually propagates it."""
import importlib.util
from pathlib import Path
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/boot28-service-inventory.py"
spec = importlib.util.spec_from_file_location("service_inventory", SCRIPT)
inventory = importlib.util.module_from_spec(spec)
spec.loader.exec_module(inventory)

RC = """\
on post-fs-data
    mkdir /data/misc/x 0750 system system
    start lazy_service

on property:sys.boot_completed=1
    setprop ctl.start vendor.on_demand

service timberslide /system/bin/timberslide --name cros_ec
   user system
   class core

service vendor.on_demand /vendor/bin/hw/ondemand
    class hal
    oneshot
    disabled

service bpfloader /system/bin/bpfloader
    class core
    oneshot
    reboot_on_failure reboot,bpfloader-failed

service vendor.camera.provider-usb /vendor/bin/hw/camera
    class hal
    interface aidl android.hardware.camera.provider.ICameraProvider/usb/0
    disabled

service lazy_service /vendor/bin/lazy
    class main
"""


class ParseTests(unittest.TestCase):
    def setUp(self):
        self.services, self.triggers = inventory.parse_rc(RC)
        self.by_name = {s["name"]: s for s in self.services}

    def test_all_services_found_and_triggers_recorded(self):
        self.assertEqual(len(self.services), 5)
        self.assertEqual({(t["action"], t["service"]) for t in self.triggers},
                         {("start", "lazy_service"), ("start", "vendor.on_demand")})

    def test_failure_impact(self):
        impact = {n: inventory.failure_impact(dict(s, flags=s["flags"]))
                  for n, s in self.by_name.items()}
        self.assertEqual(impact["timberslide"], "restart-loop-core")
        self.assertEqual(impact["vendor.on_demand"], "one-shot")
        self.assertEqual(impact["bpfloader"], "boot-fatal")
        self.assertEqual(impact["lazy_service"], "restart-loop")
        self.assertEqual(impact["vendor.camera.provider-usb"], "one-shot")

    def test_disabled_flag_and_interface_captured(self):
        camera = self.by_name["vendor.camera.provider-usb"]
        self.assertIn("disabled", camera["flags"])
        self.assertEqual(camera["options"]["interface"],
                         ["aidl android.hardware.camera.provider.ICameraProvider/usb/0"])

    def test_classification(self):
        record = dict(self.by_name["timberslide"], needed=[])
        self.assertEqual(inventory.classify(record), "chromeos-ec")
        record = dict(self.by_name["vendor.camera.provider-usb"], needed=["libcros_ml_core_internal.so"])
        self.assertEqual(inventory.classify(record), "camera")


class ScanTests(unittest.TestCase):
    def test_scan_root_maps_service_paths_onto_the_tree(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "etc/init").mkdir(parents=True)
            (root / "bin/hw").mkdir(parents=True)
            (root / "etc/init/a.rc").write_text(RC)
            (root / "bin/hw/ondemand").write_bytes(b"\x7fELF")
            services, triggers, _ = inventory.scan_root("vendor", root)
            inventory.attach_started_by(services, triggers)
            by_name = {s["name"]: s for s in services}
            self.assertTrue(by_name["vendor.on_demand"]["exists"])
            self.assertFalse(by_name["timberslide"]["exists"])
            self.assertEqual(by_name["vendor.on_demand"]["started_by"],
                             ["start on property:sys.boot_completed=1"])


if __name__ == "__main__":
    unittest.main()
