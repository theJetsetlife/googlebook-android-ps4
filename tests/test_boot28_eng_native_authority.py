
import sys
import unittest
from pathlib import Path

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1] / "scripts")
)

from boot28_eng_native_authority import (
    authoritative, parse_properties, validate_native
)

class NativeAuthorityTests(unittest.TestCase):
    def native(self):
        return bytes([
        ]) + (
            "ro.vendor.build.type=eng" + chr(10)
            + "ro.vendor.build.fingerprint=Sony/ps4/ps4:17/CP2A/1:eng/test-keys" + chr(10)
            + "ro.vendor.build.tags=test-keys" + chr(10)
            + "dalvik.vm.isa.x86_64.variant=generic" + chr(10)
            + "dalvik.vm.isa.x86_64.features=ssse3,sse4.1,sse4.2,avx,popcnt" + chr(10)
            + "ro.bionic.cpu_variant=generic" + chr(10)
            + "ro.hardware.hwcomposer=drm" + chr(10)
            + "ro.vendor.hwc.use_overlay_planes=false" + chr(10)
            + "ro.vendor.hwc.drm.present_fence_not_reliable=true" + chr(10)
            + "debug.minigbm.amdgpu.linear_only=true" + chr(10)
        ).encode()

    def test_ruby_override_removed(self):
        original = (
            "dalvik.vm.isa.x86_64.variant=pantherlake" + chr(10)
            + "ro.vendor.build.type=user" + chr(10)
            + "ro.vendor.ruby.legacy_override=true" + chr(10)
        ).encode()

        result = parse_properties(
            authoritative(original, self.native(), "vendor")
        )

        self.assertEqual(result["ro.vendor.build.type"], "eng")
        self.assertEqual(result["dalvik.vm.isa.x86_64.variant"], "generic")
        self.assertNotIn("ro.vendor.ruby.legacy_override", result)

    def test_donor_isa_features_replaced_without_avx2(self):
        original = (
            "dalvik.vm.isa.x86_64.variant=pantherlake" + chr(10)
            + "dalvik.vm.isa.x86_64.features=ssse3,sse4.1,sse4.2,avx,avx2,popcnt" + chr(10)
        ).encode()

        result = parse_properties(
            authoritative(original, self.native(), "vendor")
        )

        features = result["dalvik.vm.isa.x86_64.features"].split(",")
        self.assertEqual(features, ["ssse3", "sse4.1", "sse4.2", "avx", "popcnt"])

    def test_conflicting_native_duplicate_rejected(self):
        with self.assertRaises(ValueError):
            parse_properties(b"key=one" + bytes([10]) + b"key=two")

    def test_identical_native_duplicate_deduplicated(self):
        self.assertEqual(
            parse_properties(b"key=one" + bytes([10]) + b"key=one"),
            {"key": "one"}
        )

    def test_pantherlake_rejected(self):
        with self.assertRaises(ValueError):
            validate_native(
                self.native().replace(b"generic", b"pantherlake"),
                "vendor"
            )

    def test_user_build_rejected(self):
        with self.assertRaises(ValueError):
            validate_native(
                self.native().replace(b"build.type=eng", b"build.type=user"),
                "vendor"
            )

    def test_missing_graphics_property_rejected(self):
        with self.assertRaises(ValueError):
            validate_native(
                self.native().replace(
                    b"debug.minigbm.amdgpu.linear_only=true", b""
                ),
                "vendor"
            )

    def test_native_fingerprint_preserved(self):
        native = parse_properties(self.native())
        result = parse_properties(
            authoritative(b"", self.native(), "vendor")
        )
        self.assertEqual(result, native)
