"""Regression fixtures for BOOT28 G01 packaging integration."""
import sys as _sys
from pathlib import Path as _Path
for _dir in (_Path(__file__).resolve().parents[1] / "scripts", _Path(__file__).resolve().parent):
    if str(_dir) not in _sys.path:
        _sys.path.insert(0, str(_dir))
import hashlib
import stat
import tempfile
import unittest
from pathlib import Path

from boot28_eng_avb_properties import (
    native_boot_snapshot, reconcile_init_boot_properties, boot_patch_month,
    select_property, reconcile_properties,
)
from boot28_eng_efi_archive import (
    complete_efi_structure, encode_archive, read_entries, merge_efi_archives,
    REQUIRED_VENDOR,
)
from boot28_eng_init_boot import NATIVE_FILES, MARKER, MARKER_CONTENT, select_native_ramdisk
from boot28_eng_signing import verify_reconciled_ramdisk


def record(mode, payload=b"", major=0, minor=0):
    return ((mode, 0, 0, 1, 0, 0, 0, major, minor), payload)


DIR = record(stat.S_IFDIR | 0o755)
STRUCTURE = {"first_stage_ramdisk"} | {
    "first_stage_ramdisk/" + name for name in (
        "debug_ramdisk", "dev", "metadata", "mnt", "proc",
        "second_stage_resources", "sys",
    )
}


def fixture_archives():
    common = {"debug_ramdisk": DIR, "dev": DIR, "system": DIR,
              "system/bin": DIR, "system/etc": DIR, "system/etc/init": DIR,
              "system/etc/ramdisk": DIR}
    base = dict(common)
    native = dict(common)
    for name in NATIVE_FILES:
        mode = stat.S_IFREG | (0o750 if name == "init" else 0o755 if "/bin/" in name else 0o644)
        base[name] = record(mode, b"old")
        native[name] = record(mode, b"native")
    for name, major, minor in (("console", 5, 1), ("kmsg", 1, 11),
                               ("null", 1, 3), ("urandom", 1, 9)):
        base["dev/" + name] = record(stat.S_IFCHR | 0o755, major=major, minor=minor)
        native["dev/" + name] = record(stat.S_IFCHR | 0o644, major=major, minor=minor)
    base.update({name: DIR for name in STRUCTURE})
    native[MARKER] = record(stat.S_IFREG | 0o644, MARKER_CONTENT)
    return base, native


class Evidence:
    def __init__(self, root, product_patch="2026-06-05", product_id="CP2A.260605.016", boot_patch=None):
        self.root = root
        self.hashes = {}
        for scope, relative in (
            ("bootimage", "target/product/ps4/ramdisk/system/etc/ramdisk/build.prop"),
            ("system", "target/product/ps4/system/build.prop"),
            ("product", "target/product/ps4/system/product/etc/build.prop"),
        ):
            prefix = "ro." + scope + ".build."
            values = {prefix + "type": "eng", prefix + "id": product_id if scope == "product" else "CP2A.260605.016",
                      prefix + "version.incremental": "eng.majorx", prefix + "version.release": "17",
                      prefix + "fingerprint": "Sony/gb01_ps4/ps4:17/CP2A.260605.016/eng.majorx:eng/test-keys"}
            if scope != "bootimage":
                values["ro.build.version.security_patch"] = product_patch if scope == "product" else "2026-06-05"
            elif boot_patch:
                values[prefix + "version.security_patch"] = boot_patch
            path = root / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("\n".join(k + "=" + v for k, v in values.items()) + "\n")
            self.hashes[relative] = hashlib.sha256(path.read_bytes()).hexdigest()

    def require_artifact(self, relative):
        path = self.root / relative
        if hashlib.sha256(path.read_bytes()).hexdigest() != self.hashes[relative]:
            raise ValueError("fixture artifact hash mismatch")
        return path


class G01IntegrationContracts(unittest.TestCase):
    def test_native_build_exports_and_records_target_release(self):
        recipe = Path(
            "scripts/build-boot28-ps4-isa-consumers.sh"
        ).read_text()

        self.assertIn(
            "export TARGET_RELEASE=cp2a\nsource build/envsetup.sh",
            recipe,
        )
        self.assertIn(
            '[[ "$TARGET_RELEASE" == "cp2a" ]]',
            recipe,
        )
        self.assertIn(
            'printf \'TARGET_RELEASE=%s\\n\' "$TARGET_RELEASE"',
            recipe,
        )
        self.assertNotIn(
            "get_build_var TARGET_RELEASE",
            recipe,
        )

    def snapshot(self, **kwargs):
        with tempfile.TemporaryDirectory() as directory:
            return native_boot_snapshot(Evidence(Path(directory), **kwargs))

    def test_boot_patch_bound_to_two_native_artifacts(self):
        snapshot = self.snapshot()
        self.assertEqual(boot_patch_month(snapshot), "2026-06")
        self.assertNotIn("ro.build.version.security_patch", snapshot["properties"])
        key = "com.android.build.init_boot."
        values, origins = reconcile_init_boot_properties({
            key + "fingerprint": b"Lenovo/ruby/ruby:17/id/old:user/release-keys",
            key + "os_version": b"17", key + "security_patch": b"2026-09-01",
        }, snapshot)
        self.assertEqual(values[key + "security_patch"], b"2026-06-05")
        self.assertEqual(origins[key + "security_patch"]["source_artifact"], "target/product/ps4/system/build.prop")
        self.assertEqual(origins[key + "security_patch"]["bootimage_build_prop_sha256"], snapshot["build_prop_sha256"])

    def test_mismatched_spl_rejected(self):
        with self.assertRaises(ValueError):
            self.snapshot(product_patch="2026-09-01")

    def test_mismatched_identity_rejected(self):
        with self.assertRaises(ValueError):
            self.snapshot(product_id="wrong")

    def test_tampered_native_property_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            evidence = Evidence(Path(directory))
            path = evidence.root / "target/product/ps4/system/build.prop"
            path.write_text(path.read_text() + "# tamper\n")
            with self.assertRaises(ValueError):
                native_boot_snapshot(evidence)

    def test_explicit_native_boot_spl_preserved(self):
        snapshot = self.snapshot(boot_patch="2026-06-01")
        self.assertNotIn("native_security_patch_source", snapshot)
        self.assertEqual(select_property(snapshot, "init_boot", "security_patch")[0], "2026-06-01")

    def logical_fixtures(self):
        boot = self.snapshot()
        snapshots = {"init_boot": boot}
        originals = {}
        for partition in ("system", "product", "vendor", "system_ext", "init_boot"):
            prefix = "com.android.build." + partition + "."
            originals.update({prefix + "fingerprint": b"Lenovo/ruby/ruby:17/id/old:user/release-keys",
                              prefix + "os_version": b"17", prefix + "security_patch": b"2026-09-01"})
            if partition == "init_boot":
                continue
            p = "ro." + partition + ".build."
            snapshots[partition] = {"partition": partition, "build_prop_sha256": "a" * 64,
                "properties": {p + "fingerprint": "Lenovo/ruby/ruby:17/id/old:user/release-keys",
                               p + "version.release": "17", p + "version.security_patch": "2026-06-05"}}
        return originals, snapshots

    def test_all_logical_property_reconciliation(self):
        original, snapshots = self.logical_fixtures()
        del snapshots["system_ext"]["properties"]["ro.system_ext.build.version.security_patch"]
        snapshots["vendor"]["properties"]["ro.vendor.build.version.security_patch"] = ""
        values, origins = reconcile_properties(original, snapshots)
        self.assertEqual(len(values), 15)
        for part in ("system_ext", "vendor"):
            key = "com.android.build." + part + ".security_patch"
            self.assertEqual(values[key], b"2026-06-05")
            source = origins[key]["inherited_logical_security_patch_policy"]
            self.assertEqual(source["native_platform_source"]["source_artifact"], "target/product/ps4/system/build.prop")
            self.assertFalse(source["security_fix_coverage_verified"])

    def test_original_earlier_spl_bounds_fallback(self):
        original, snapshots = self.logical_fixtures()
        key = "com.android.build.system_ext.security_patch"
        original[key] = b"2026-05-01"
        del snapshots["system_ext"]["properties"]["ro.system_ext.build.version.security_patch"]
        values, origins = reconcile_properties(original, snapshots)
        self.assertEqual(values[key], b"2026-05-01")
        self.assertEqual(origins[key]["inherited_logical_security_patch_policy"]["selected_from"], "original-ruby-vbmeta")

    def test_explicit_logical_spl_not_overridden(self):
        original, snapshots = self.logical_fixtures()
        snapshots["system_ext"]["properties"]["ro.system_ext.build.version.security_patch"] = "2026-04-01"
        values, origins = reconcile_properties(original, snapshots)
        key = "com.android.build.system_ext.security_patch"
        self.assertEqual(values[key], b"2026-04-01")
        self.assertNotIn("inherited_logical_security_patch_policy", origins[key])

    def test_bad_explicit_logical_spl_rejected(self):
        for value in ("not-a-date", "2026-10-01", 123):
            original, snapshots = self.logical_fixtures()
            snapshots["system_ext"]["properties"]["ro.system_ext.build.version.security_patch"] = value
            with self.assertRaises(ValueError):
                reconcile_properties(original, snapshots)

    def test_missing_logical_spl_without_verified_platform_rejected(self):
        original, snapshots = self.logical_fixtures()
        snapshots["init_boot"] = self.snapshot(boot_patch="2026-06-05")
        del snapshots["system_ext"]["properties"]["ro.system_ext.build.version.security_patch"]
        with self.assertRaises(ValueError):
            reconcile_properties(original, snapshots)

    def test_missing_logical_fingerprint_still_rejected(self):
        original, snapshots = self.logical_fixtures()
        del snapshots["system_ext"]["properties"]["ro.system_ext.build.fingerprint"]
        with self.assertRaises(ValueError):
            reconcile_properties(original, snapshots)

    def test_reconciled_init_boot_independent_readback(self):
        original, native = map(encode_archive, fixture_archives())
        deployed, report = select_native_ramdisk(original, native, {})
        self.assertEqual(len(report["retained_structural_directories"]), 8)
        self.assertEqual(len(report["native_device_mode_differences"]), 4)
        verify_reconciled_ramdisk(original, native, deployed, report)
        with self.assertRaises(ValueError):
            verify_reconciled_ramdisk(original, native, native, report)
        with self.assertRaises(ValueError):
            verify_reconciled_ramdisk(original, native, deployed, dict(report, compiled_entries=[]))

    def test_efi_scaffold_and_vendor_merge(self):
        _, native = fixture_archives()
        generic = encode_archive(native)
        reconciled, added = complete_efi_structure(generic)
        self.assertEqual(set(added), STRUCTURE)
        self.assertEqual(read_entries(reconciled), dict(native, **{name: DIR for name in STRUCTURE}))
        self.assertEqual(complete_efi_structure(reconciled), (reconciled, []))
        vendor = {"system": DIR, "system/bin": DIR}
        vendor.update({name: record(stat.S_IFREG | (0o755 if name.startswith("system/bin/") else 0o644), b"vendor") for name in REQUIRED_VENDOR})
        merged = merge_efi_archives(reconciled, encode_archive(vendor), REQUIRED_VENDOR)
        result = read_entries(merged)
        self.assertTrue(all(result["first_stage_ramdisk/" + name] == vendor[name] for name in REQUIRED_VENDOR))
        self.assertTrue(all(result[name] == value for name, value in native.items()))

    def test_invalid_existing_scaffold_rejected(self):
        _, native = fixture_archives()
        native["first_stage_ramdisk"] = record(stat.S_IFREG | 0o644, b"wrong")
        with self.assertRaises(ValueError):
            complete_efi_structure(encode_archive(native))


if __name__ == "__main__":
    unittest.main()
