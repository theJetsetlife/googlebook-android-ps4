import importlib.util
import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEVICE = ROOT / "device" / "sony" / "ps4"
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))

import boot28_eng_apex_boringssl as boringssl  # noqa: E402
import boot28_eng_apex_jaguar as apex_jaguar  # noqa: E402
import boot28_eng_vendor_inputs as vendor_inputs  # noqa: E402

VENDOR_OVERRIDES = {
    "suspend_notification_service.rc": "suspend_notification_service",
    "suspend_diagnostics.rc": "suspend_diagnostics",
    "touchpad-inhibitor-service.rc": "touchpad-inhibitor",
    "hal_desktop_charge_control_default.rc": "hal_desktop_charge_control_default",
    "storage_metrics_service.rc": "storage_metrics_service",
    "android.hardware.health-service.android-desktop.rc": "vendor.ec-battery-limits-setprop",
}

SYSTEM_OVERRIDES = {
    "udsattestation.rc": "android.system.desktop.security.udsattestation",
}


def load_script(name, filename):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def service_blocks(text):
    blocks = {}
    current = None
    for line in text.splitlines():
        match = re.match(r"^service (\S+) ", line)
        if match:
            current = match.group(1)
            blocks[current] = []
        elif current and line.startswith((" ", "\t")):
            blocks[current].append(line.strip())
        elif line.strip() and not line.startswith("#"):
            current = None
    return blocks


class ApexBoringSslTest(unittest.TestCase):
    def test_every_selected_apex_replaces_libcrypto(self):
        for apex, files in boringssl.PACKAGES.items():
            self.assertTrue(apex.startswith("com.google.android.") and apex.endswith(".apex"))
            self.assertIn("lib64/libcrypto.so", files)
            self.assertTrue(set(files) <= set(boringssl.SOURCES))

    def test_tethering_is_excluded_with_a_reason(self):
        self.assertFalse(set(boringssl.PACKAGES) & set(boringssl.EXCLUDED))
        self.assertIn("com.google.android.tethering.apex", boringssl.EXCLUDED)
        self.assertTrue(all(boringssl.EXCLUDED.values()))

    def test_sources_are_the_source_built_system_pair(self):
        self.assertEqual(boringssl.SOURCES, {
            "lib64/libcrypto.so": "system/lib64/libcrypto.so",
            "lib64/libssl.so": "system/lib64/libssl.so",
        })

    def test_key_names_follow_the_package(self):
        self.assertEqual(boringssl.key_name("com.google.android.conscrypt.apex"),
                         "com.google.android.conscrypt")
        self.assertEqual(boringssl.key_name("com.google.android.art.apex"), "com.google.android.art")
        self.assertEqual(boringssl.key_name("com.android.i18n.apex"), "com.android.i18n")
        for bad in ("org.example.apex", "com.google.android.art.capex", "../com.google.android.x.apex"):
            with self.assertRaises(ValueError):
                boringssl.key_name(bad)

    def test_ledger_is_marked_engineering_only(self):
        ledger = boringssl.make_ledger([])
        self.assertEqual(ledger["format"], "BOOT28-ENG-apex-boringssl-v1")
        self.assertTrue(ledger["engineering_signed"])
        self.assertFalse(ledger["production_release"])

    def test_signed_plan_requests_the_replacement(self):
        text = (SCRIPTS / "build-boot28-eng-candidate.py").read_text()
        self.assertIn('"--apex-boringssl", "--apex-jaguar-rewrite", "--apex-key-dir"', text)
        system = (SCRIPTS / "build-runtime-system-candidate.py").read_text()
        self.assertIn('"apex_boringssl": apex_boringssl', system)


class ApexJaguarTest(unittest.TestCase):
    def test_source_built_packages_are_skipped_with_a_reason(self):
        self.assertIn("com.android.runtime.apex", apex_jaguar.SKIPPED)
        self.assertIn("com.google.android.adbd.apex", apex_jaguar.SKIPPED)
        self.assertTrue(all(apex_jaguar.SKIPPED.values()))

    def test_ledger_sums_rewritten_packages(self):
        entry = {"sites_found": 5, "rewritten_by_stub": 3, "rewritten_in_place": 2, "left_for_emulator": 0,
                 "remaining_bmi2": 0, "remaining_avx2": 0, "path": "lib64/libart.so"}
        import boot28_static_recompile as recompile
        records = [
            {"apex": "system/apex/com.google.android.art.apex", "status": "rewritten",
             "ledger": recompile.make_ledger("com.google.android.art.apex", [entry])},
            {"apex": "system/apex/com.android.runtime.apex", "status": "skipped", "reason": "x"},
        ]
        ledger = apex_jaguar.make_ledger(records)
        self.assertEqual(ledger["format"], "BOOT28-ENG-apex-jaguar-v1")
        self.assertEqual(ledger["summary"]["packages_rewritten"], 1)
        self.assertEqual(ledger["summary"]["sites_found"], 5)
        self.assertTrue(ledger["engineering_signed"])
        self.assertFalse(ledger["production_release"])

    def test_skipped_package_is_not_extracted(self):
        from pathlib import Path
        replacements, record = apex_jaguar.plan_package(
            Path("/nonexistent/com.android.runtime.apex"), Path("/nonexistent"), "fsck.erofs", 1, None)
        self.assertEqual(replacements, {})
        self.assertEqual(record["status"], "skipped")


class VendorBoringSslTest(unittest.TestCase):
    def test_vendor_pair_is_built_and_required(self):
        device_mk = (DEVICE / "device.mk").read_text()
        self.assertIn("libcrypto.vendor", device_mk)
        self.assertIn("libssl.vendor", device_mk)
        self.assertEqual(vendor_inputs.BORINGSSL_ARTIFACTS, {"lib64/libcrypto.so", "lib64/libssl.so"})
        self.assertTrue(vendor_inputs.BORINGSSL_ARTIFACTS <= vendor_inputs.VENDOR_ARTIFACTS)
        policy = json.loads((ROOT / "docs/BOOT28/eng-component-policy.json").read_text())
        for partition in policy["vendor_files"].values():
            for path in vendor_inputs.BORINGSSL_ARTIFACTS:
                self.assertEqual(partition[path], "replace")


class ServiceOverrideTest(unittest.TestCase):
    def check_override(self, path, service):
        text = path.read_text()
        self.assertTrue(text.startswith("# BOOT28 PS4 override of Ruby's " + path.name))
        blocks = service_blocks(text)
        self.assertIn(service, blocks)
        self.assertEqual(blocks[service].count("disabled"), 1)
        for other, lines in blocks.items():
            if other != service:
                self.assertNotIn("disabled", lines, other)

    def test_vendor_overrides_are_wired_on_both_partitions(self):
        device_mk = (DEVICE / "device.mk").read_text()
        policy = json.loads((ROOT / "docs/BOOT28/eng-component-policy.json").read_text())
        bundle = (SCRIPTS / "boot28_eng_bundle.py").read_text()
        build = (SCRIPTS / "build-boot28-ps4-isa-consumers.sh").read_text()
        for name, service in VENDOR_OVERRIDES.items():
            self.check_override(DEVICE / "vendor/etc/init" / name, service)
            relative = "etc/init/" + name
            self.assertIn(relative, vendor_inputs.SERVICE_OVERRIDES)
            self.assertIn("device/sony/ps4/vendor/etc/init/" + name + ":$(TARGET_COPY_OUT_VENDOR)/" + relative,
                          device_mk)
            for partition in policy["vendor_files"].values():
                self.assertEqual(partition[relative], "replace")
            self.assertIn('"system/vendor/' + relative + '"', bundle)
            self.assertIn("target/product/ps4/system/vendor/" + relative, build)

    def test_system_overrides_are_wired(self):
        device_mk = (DEVICE / "device.mk").read_text()
        policy = json.loads((ROOT / "docs/BOOT28/eng-component-policy.json").read_text())
        planner = (SCRIPTS / "build-boot28-eng-candidate.py").read_text()
        for name, service in SYSTEM_OVERRIDES.items():
            self.check_override(DEVICE / "system/etc/init" / name, service)
            relative = "system/etc/init/" + name
            self.assertIn("device/sony/ps4/" + relative + ":" + relative, device_mk)
            self.assertEqual(policy["system_files"][relative], {"operation": "replace"})
            self.assertIn('"' + relative + '"', planner)

    def test_health_hal_itself_stays_enabled(self):
        blocks = service_blocks(
            (DEVICE / "vendor/etc/init/android.hardware.health-service.android-desktop.rc").read_text())
        self.assertNotIn("disabled", blocks["vendor.health-default"])
        self.assertNotIn("disabled", blocks["vendor.charger"])


class InitScriptTest(unittest.TestCase):
    def setUp(self):
        self.text = (DEVICE / "init/init.boot28-ps4.rc").read_text()

    def test_log_mirror_does_not_replay_or_carry_events(self):
        line = next(line for line in self.text.splitlines() if line.startswith("service boot28.klogcat "))
        self.assertIn("-T 1", line)
        self.assertIn("-b main,system,crash ", line)
        self.assertNotIn("events", line)
        self.assertTrue(line.rstrip().endswith("*:W > /dev/kmsg\""))

    def test_apgetty_is_stopped_after_its_first_exit(self):
        self.assertIn("on property:init.svc.apgetty=restarting\n    stop apgetty", self.text)

    def test_data_root_is_labelled(self):
        self.assertIn("on post-fs-data\n    restorecon /data\n", self.text)

    def test_gbrunch_diagnostics_is_declared_here_without_a_serial_console(self):
        block = self.text.split("service gbrunch.diagnostics ", 1)[1].split("\n\n", 1)[0]
        self.assertNotIn("console", block)
        self.assertIn("/dev/kmsg", block)
        self.assertLess(self.text.index("service gbrunch.diagnostics "),
                        self.text.index("# Native Jaguar startup"))


class PlatformPropertyTest(unittest.TestCase):
    def test_audio_hal_bluetooth_module_property_is_set(self):
        device_mk = (DEVICE / "device.mk").read_text()
        self.assertIn("bluetooth.hfp.software_datapath.enabled=true", device_mk)
        self.assertIn("bluetooth.sco.managed_by_audio=true", device_mk)
        self.assertIn("persist.sys.settings.enable_desktop_ui=true", device_mk)

    def test_no_capability_the_ps4_lacks_is_claimed(self):
        device_mk = (DEVICE / "device.mk").read_text()
        for name in ("ro.boot.hypervisor.vm.supported", "trusty.security_vm.enabled", "mmd.zram.writeback"):
            self.assertNotIn(name, device_mk)


class MesaLabelTest(unittest.TestCase):
    def test_mesa_additions_are_same_process_hal_files(self):
        vendor = load_script("boot28_ruby_vendor_candidate", "build-ruby-vendor-candidate.py")
        self.assertEqual(vendor.SAME_PROCESS_HAL_ADDITIONS, vendor_inputs.MESA_ARTIFACTS)
        self.assertEqual(vendor.SAME_PROCESS_HAL_LABEL, b"u:object_r:same_process_hal_file:s0")


if __name__ == "__main__":
    unittest.main()
