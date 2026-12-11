import unittest
from pathlib import Path

FRAGMENT = Path(__file__).resolve().parents[1] / "googlebook" / "kernel-boot24" / "camera-uvc.fragment.config"
REQUIRED = {
    "CONFIG_MEDIA_SUPPORT",
    "CONFIG_MEDIA_CAMERA_SUPPORT",
    "CONFIG_MEDIA_USB_SUPPORT",
    "CONFIG_VIDEO_DEV",
    "CONFIG_USB_VIDEO_CLASS",
}


class CameraFragmentTest(unittest.TestCase):
    def test_every_required_option_is_built_in(self):
        enabled = {
            line.split("=")[0]
            for line in FRAGMENT.read_text().splitlines()
            if line.endswith("=y") and not line.startswith("#")
        }
        self.assertEqual(REQUIRED - enabled, set())


if __name__ == "__main__":
    unittest.main()
