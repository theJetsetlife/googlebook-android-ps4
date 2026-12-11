import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEVICE = ROOT / "device" / "sony" / "ps4"


class CameraWiringTest(unittest.TestCase):
    def test_external_provider_is_packaged_and_declared(self):
        device_mk = (DEVICE / "device.mk").read_text()
        self.assertIn("android.hardware.camera.provider-V1-external-service", device_mk)
        manifest = (DEVICE / "camera" / "android.hardware.camera.provider.external.xml").read_text()
        self.assertIn("<name>android.hardware.camera.provider</name>", manifest)
        self.assertIn("<version>1</version>", manifest)
        self.assertIn("ICameraProvider/external/0", manifest)

    def test_donor_providers_stay_disabled(self):
        for name in ("android.hardware.camera.provider@2.7-service-legacy-wrapper.rc",
                     "android.hardware.camera.provider-usb-service.android-desktop.rc"):
            text = (DEVICE / "vendor" / "etc" / "init" / name).read_text()
            self.assertIn("    disabled", text)


if __name__ == "__main__":
    unittest.main()
