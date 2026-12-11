import base64
import importlib.util
import json
from pathlib import Path
import struct
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/stage-boot28-ps4-product.py"
SPEC = importlib.util.spec_from_file_location("stage_boot28_ps4_product", SCRIPT)
PRODUCT = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(PRODUCT)


def make_adb_public_key(path: Path) -> Path:
    payload = bytearray(524)
    struct.pack_into("<I", payload, 0, 64)
    struct.pack_into("<I", payload, 4, 1)
    payload[8:264] = b"\x01" * 256
    payload[264:520] = b"\x02" * 256
    struct.pack_into("<I", payload, 520, 65537)
    path.write_text(base64.b64encode(payload).decode("ascii") + " test-key\n", encoding="ascii")
    return path


def make_local_inputs(root: Path) -> dict:
    template = PRODUCT._read_json(PRODUCT.TEMPLATE_PATH)
    records = []
    for item in template["required_files"]:
        source = root / item["path"]
        source.parent.mkdir(parents=True, exist_ok=True)
        source.write_text(f"fixture for {item['path']}\n", encoding="utf-8")
        records.append({
            "path": item["path"],
            "sha256": PRODUCT.sha256_file(source),
            "purpose": item["purpose"],
        })
    manifest = {
        "schema_version": 1,
        "local_only": True,
        "source_root_env": template["source_root_env"],
        "required_files": records,
        "imports": [],
    }
    return manifest


def make_aosp_workspace(root: Path) -> Path:
    (root / ".repo").mkdir(parents=True)
    (root / ".repo/manifests").mkdir()
    (root / ".repo/manifest.xml").write_text(
        '<manifest><remote name="aosp" fetch="https://android.googlesource.com/" />'
        '<project name="platform/build" path="build/make" /></manifest>\n',
        encoding="utf-8",
    )
    for relative in (
        "build/make/core/main.mk",
        "build/envsetup.sh",
        "device/google/cuttlefish/AndroidProducts.mk",
        "device/google/cuttlefish/vsoc_x86_64_only/pc/aosp_cf.mk",
    ):
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        text = "PRODUCT_NAME := aosp_cf_x86_64_pc\n" if relative.endswith("aosp_cf.mk") else "# fixture\n"
        path.write_text(text, encoding="utf-8")
    return root


class LocalManifestTests(unittest.TestCase):
    def test_generated_manifest_hashes_required_inputs(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "ruby"
            manifest_path = Path(temporary) / "local-imports.json"
            expected = make_local_inputs(root)
            manifest_path.write_text(json.dumps(expected), encoding="utf-8")
            actual = PRODUCT.validate_local_manifest(manifest_path, root)
            self.assertEqual(len(actual["required_files"]), 3)
            self.assertEqual(actual["imports"], [])

    def test_missing_required_file_is_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "ruby"
            manifest = make_local_inputs(root)
            (root / manifest["required_files"][-1]["path"]).unlink()
            manifest_path = Path(temporary) / "local-imports.json"
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaisesRegex(PRODUCT.ProductStageError, "missing"):
                PRODUCT.validate_local_manifest(manifest_path, root)

    def test_hash_mismatch_is_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "ruby"
            manifest = make_local_inputs(root)
            manifest["required_files"][0]["sha256"] = "0" * 64
            manifest_path = Path(temporary) / "local-imports.json"
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaisesRegex(PRODUCT.ProductStageError, "SHA-256 mismatch"):
                PRODUCT.validate_local_manifest(manifest_path, root)

    def test_manifest_generator_refuses_overwrite(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "ruby"
            make_local_inputs(root)
            destination = Path(temporary) / "local-imports.json"
            PRODUCT.write_local_manifest(root, destination=destination)
            first = destination.read_bytes()
            with self.assertRaisesRegex(PRODUCT.ProductStageError, "overwrite"):
                PRODUCT.write_local_manifest(root, destination=destination)
            self.assertEqual(destination.read_bytes(), first)

    def test_nonempty_import_list_is_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "ruby"
            manifest = make_local_inputs(root)
            manifest["imports"] = [{"path": "bin/hw/unreviewed-service"}]
            manifest_path = Path(temporary) / "local-imports.json"
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaisesRegex(PRODUCT.ProductStageError, "imports must remain an empty array"):
                PRODUCT.validate_local_manifest(manifest_path, root)


class ProductScaffoldTests(unittest.TestCase):
    def test_product_is_jaguar_eng_and_separate_from_cuttlefish(self):
        product = PRODUCT.PRODUCT_ROOT
        registration = (product / "AndroidProducts.mk").read_text(encoding="utf-8")
        product_mk = (product / "gb01_ps4.mk").read_text(encoding="utf-8")
        board = (product / "BoardConfig.mk").read_text(encoding="utf-8")
        self.assertIn("gb01_ps4-cp2a-eng", registration)
        self.assertNotIn("gb01_ps4-cp2a-userdebug", registration)
        self.assertNotIn("gb01_ps4-userdebug", registration)
        self.assertIn("PRODUCT_NAME := gb01_ps4", product_mk)
        self.assertIn("PRODUCT_SHIPPING_API_LEVEL := 37", product_mk)
        self.assertIn("TARGET_ARCH_VARIANT := jaguar", board)
        self.assertIn("TARGET_CPU_VARIANT := generic", board)
        self.assertIn("TARGET_CPU_VARIANT_RUNTIME := generic", board)
        self.assertNotIn("aosp_cf", product_mk)
        self.assertNotIn("cuttlefish", product_mk.lower())
        self.assertNotIn("aosp_cf", board)
        self.assertIn("PRODUCT_ADB_KEYS := device/sony/ps4/adb_keys",
                      (product / "device.mk").read_text(encoding="utf-8"))
        self.assertIn("persist.adb.tcp.port=5555",
                      (product / "device.mk").read_text(encoding="utf-8"))

    def test_manifest_makes_no_hal_claims(self):
        manifest = PRODUCT.ET.parse(PRODUCT.PRODUCT_ROOT / "vintf/manifest.xml").getroot()
        self.assertEqual(manifest.attrib.get("target-level"), "202604")
        self.assertEqual(manifest.findall("hal"), [])

    def test_permissive_mode_is_debug_boot_argument_only(self):
        args = (PRODUCT.PRODUCT_ROOT / "bootargs/ps4-userdebug.args").read_text(encoding="utf-8")
        board = (PRODUCT.PRODUCT_ROOT / "BoardConfig.mk").read_text(encoding="utf-8")
        product = (PRODUCT.PRODUCT_ROOT / "gb01_ps4.mk").read_text(encoding="utf-8")
        self.assertIn("androidboot.selinux=permissive", args)
        self.assertNotIn("androidboot.selinux=permissive", board)
        self.assertNotIn("androidboot.selinux=permissive", product)

    def test_aosp_workspace_preflight_rejects_unrelated_directory(self):
        with tempfile.TemporaryDirectory() as temporary:
            with self.assertRaisesRegex(PRODUCT.ProductStageError, "recognized Android 17/Cuttlefish"):
                PRODUCT.validate_aosp_workspace(Path(temporary))

    def test_aosp_workspace_preflight_resolves_standard_repo_manifest_include(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "aosp"
            make_aosp_workspace(root)
            (root / ".repo/manifest.xml").write_text(
                '<manifest><include name="default.xml" /></manifest>\n', encoding="utf-8"
            )
            (root / ".repo/manifests/default.xml").write_text(
                '<manifest><project name="platform/build" path="build/make" /></manifest>\n',
                encoding="utf-8",
            )
            self.assertEqual(PRODUCT.validate_aosp_workspace(root), root.resolve())

    def test_aosp_workspace_preflight_rejects_manifest_include_escape(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "aosp"
            make_aosp_workspace(root)
            (root / ".repo/manifest.xml").write_text(
                '<manifest><include name="../outside.xml" /></manifest>\n', encoding="utf-8"
            )
            with self.assertRaisesRegex(PRODUCT.ProductStageError, "Unsafe or empty Repo manifest include"):
                PRODUCT.validate_aosp_workspace(root)

    def test_aosp_workspace_preflight_rejects_manifest_include_cycle(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "aosp"
            make_aosp_workspace(root)
            (root / ".repo/manifest.xml").write_text(
                '<manifest><include name="default.xml" /></manifest>\n', encoding="utf-8"
            )
            (root / ".repo/manifests/default.xml").write_text(
                '<manifest><project name="platform/build" path="build/make" />'
                '<include name="default.xml" /></manifest>\n', encoding="utf-8"
            )
            with self.assertRaisesRegex(PRODUCT.ProductStageError, "Repeated or cyclic Repo manifest include"):
                PRODUCT.validate_aosp_workspace(root)

    def test_check_only_does_not_mutate_and_apply_is_idempotent(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = make_aosp_workspace(Path(temporary) / "aosp")
            key = make_adb_public_key(Path(temporary) / "adbkey.pub")
            plan = PRODUCT.stage_product(root, adb_public_key=key, apply=False)
            destination = root / PRODUCT.PRODUCT_AOSP_RELATIVE
            self.assertEqual(plan["status"], "check_passed")
            self.assertFalse(destination.exists())

            result = PRODUCT.stage_product(root, adb_public_key=key, apply=True)
            self.assertEqual(result["status"], "staged")
            self.assertTrue((destination / "AndroidProducts.mk").is_file())
            self.assertEqual((destination / "adb_keys").read_bytes(),
                             PRODUCT.read_adb_public_key(key))

            repeat = PRODUCT.stage_product(root, adb_public_key=key, apply=True)
            self.assertEqual(repeat["status"], "already_staged")

    def test_eng_staging_requires_valid_local_android_key(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = make_aosp_workspace(Path(temporary) / "aosp")
            invalid_key = Path(temporary) / "invalid.pub"
            invalid_key.write_text("ssh-rsa AAAA example\n", encoding="ascii")
            with self.assertRaisesRegex(PRODUCT.ProductStageError, "OpenSSH-formatted"):
                PRODUCT.stage_product(root, adb_public_key=invalid_key, apply=True)
            self.assertFalse((root / PRODUCT.PRODUCT_AOSP_RELATIVE).exists())

    def test_android_key_rejects_non_android_rsa_payload(self):
        with tempfile.TemporaryDirectory() as temporary:
            invalid_key = Path(temporary) / "adbkey.pub"
            invalid_key.write_text(base64.b64encode(b"not an Android RSA key").decode("ascii")
                                   + " test-key\n", encoding="ascii")
            with self.assertRaisesRegex(PRODUCT.ProductStageError, "524-byte"):
                PRODUCT.read_adb_public_key(invalid_key)

    def test_existing_scaffold_without_adb_key_line_is_replaced_reversibly(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = make_aosp_workspace(Path(temporary) / "aosp")
            destination = root / PRODUCT.PRODUCT_AOSP_RELATIVE
            old_files: dict[str, bytes] = {}
            for source, relative in PRODUCT.collect_product_files():
                contents = source.read_bytes()
                if relative.as_posix() == "device.mk":
                    contents = contents.replace(PRODUCT.ADB_KEY_PRODUCT_BLOCK, b"\n")
                target = destination / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(contents)
                old_files[relative.as_posix()] = contents

            key = make_adb_public_key(Path(temporary) / "adbkey.pub")
            with self.assertRaisesRegex(PRODUCT.ProductStageError, "Refusing to overwrite"):
                PRODUCT.stage_product(root, adb_public_key=key, apply=True)
            plan = PRODUCT.stage_product(root, adb_public_key=key,
                                         replace_managed_scaffold=True)
            self.assertEqual(plan["status"], "replacement_ready")
            result = PRODUCT.stage_product(root, adb_public_key=key,
                                           replace_managed_scaffold=True, apply=True)
            backup = Path(result["backup"])
            self.assertEqual(result["status"], "replaced")
            self.assertTrue(PRODUCT._directory_matches(backup, old_files))
            self.assertEqual((destination / "adb_keys").read_bytes(),
                             PRODUCT.read_adb_public_key(key))

    def test_qemu_adb_property_upgrade_preserves_current_keyed_scaffold(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = make_aosp_workspace(Path(temporary) / "aosp")
            destination = root / PRODUCT.PRODUCT_AOSP_RELATIVE
            key = make_adb_public_key(Path(temporary) / "adbkey.pub")
            public_key = PRODUCT.read_adb_public_key(key)
            for source, relative in PRODUCT.collect_product_files():
                contents = source.read_bytes()
                if relative.as_posix() == "device.mk":
                    contents = contents.replace(PRODUCT.ADB_TCP_PRODUCT_BLOCK, b"")
                    contents = contents.replace(
                        PRODUCT.ADB_KEY_PRODUCT_BLOCK,
                        PRODUCT.LEGACY_ADB_KEY_PRODUCT_BLOCK,
                    )
                target = destination / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(contents)
            (destination / "adb_keys").write_bytes(public_key)

            plan = PRODUCT.stage_product(root, adb_public_key=key,
                                         replace_managed_scaffold=True)
            self.assertEqual(plan["status"], "replacement_ready")
            result = PRODUCT.stage_product(root, adb_public_key=key,
                                           replace_managed_scaffold=True, apply=True)
            self.assertEqual(result["status"], "replaced")
            self.assertTrue(Path(result["backup"]).is_dir())
            self.assertIn("persist.adb.tcp.port=5555",
                          (destination / "device.mk").read_text(encoding="utf-8"))
            self.assertEqual((destination / "adb_keys").read_bytes(), public_key)

    def test_legacy_sibling_backup_is_moved_out_of_product_discovery(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = make_aosp_workspace(Path(temporary) / "aosp")
            destination = root / PRODUCT.PRODUCT_AOSP_RELATIVE
            legacy_backup = root / PRODUCT.LEGACY_BACKUP_RELATIVE
            keyless_files: dict[str, bytes] = {}
            for directory in (destination, legacy_backup):
                for source, relative in PRODUCT.collect_product_files():
                    contents = source.read_bytes()
                    if relative.as_posix() == "device.mk":
                        contents = contents.replace(PRODUCT.ADB_KEY_PRODUCT_BLOCK, b"\n")
                    target = directory / relative
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(contents)
                    keyless_files[relative.as_posix()] = contents

            key = make_adb_public_key(Path(temporary) / "adbkey.pub")
            plan = PRODUCT.stage_product(root, adb_public_key=key,
                                         replace_managed_scaffold=True)
            self.assertEqual(plan["status"], "replacement_ready")
            result = PRODUCT.stage_product(root, adb_public_key=key,
                                           replace_managed_scaffold=True, apply=True)
            relocated = Path(result["legacy_backup_destination"])
            self.assertTrue(PRODUCT._directory_matches(relocated, keyless_files))
            self.assertFalse(legacy_backup.exists())
            self.assertTrue((destination / "adb_keys").is_file())
            self.assertFalse((root / "device/sony/ps4.boot28-pre-adbkeys/AndroidProducts.mk").exists())
            self.assertTrue(Path(result["backup"]).is_dir())

    def test_non_eng_scaffolds_are_rejected(self):
        forbidden_targets = (
            "gb01_ps4-userdebug",
            "gb01_ps4-cp2a-userdebug",
            "gb01_ps4-cp2a-user",
        )

        for forbidden_target in forbidden_targets:
            with self.subTest(target=forbidden_target):
                with tempfile.TemporaryDirectory() as temporary:
                    root = make_aosp_workspace(Path(temporary) / "aosp")
                    key = make_adb_public_key(Path(temporary) / "adbkey.pub")
                    destination = root / PRODUCT.PRODUCT_AOSP_RELATIVE
                    previous_files = {}

                    for source, relative in PRODUCT.collect_product_files():
                        target = destination / relative
                        target.parent.mkdir(parents=True, exist_ok=True)
                        contents = source.read_bytes()

                        if relative.as_posix() == "AndroidProducts.mk":
                            contents = contents.replace(
                                PRODUCT.PRODUCT_LUNCH_CHOICE.encode("ascii"),
                                forbidden_target.encode("ascii"),
                            )

                        target.write_bytes(contents)
                        previous_files[relative.as_posix()] = contents

                    for replace_managed in (False, True):
                        for apply in (False, True):
                            with self.assertRaisesRegex(
                                PRODUCT.ProductStageError,
                                "Refusing to overwrite",
                            ):
                                PRODUCT.stage_product(
                                    root,
                                    adb_public_key=key,
                                    apply=apply,
                                    replace_managed_scaffold=replace_managed,
                                )

                    actual_files = {
                        path.relative_to(destination).as_posix(): path.read_bytes()
                        for path in destination.rglob("*")
                        if path.is_file()
                    }

                    self.assertEqual(actual_files, previous_files)
                    self.assertFalse(
                        (root / PRODUCT.MANAGED_BACKUP_RELATIVE).exists()
                    )

    def test_existing_unmanaged_destination_is_never_overwritten(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = make_aosp_workspace(Path(temporary) / "aosp")
            destination = root / PRODUCT.PRODUCT_AOSP_RELATIVE
            destination.mkdir(parents=True)
            (destination / "operator-file.txt").write_text("preserve\n", encoding="utf-8")
            key = make_adb_public_key(Path(temporary) / "adbkey.pub")
            with self.assertRaisesRegex(PRODUCT.ProductStageError, "Refusing to overwrite"):
                PRODUCT.stage_product(root, adb_public_key=key, apply=True)
            self.assertEqual((destination / "operator-file.txt").read_text(encoding="utf-8"), "preserve\n")


if __name__ == "__main__":
    unittest.main()
