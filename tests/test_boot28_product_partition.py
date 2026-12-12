import base64
import importlib.util
import os
from pathlib import Path
import struct
import tempfile
import tarfile
from types import SimpleNamespace
import unittest
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


PRODUCT = load_module("build_product_partition_candidate",
                      ROOT / "scripts/build-product-partition-candidate.py")
ASSEMBLER = load_module("assemble_boot28_development_image",
                        ROOT / "scripts/assemble-boot28-development-image.py")
SYSTEM = load_module("build_runtime_system_candidate",
                    ROOT / "scripts/build-runtime-system-candidate.py")
VENDOR = load_module("build_ruby_vendor_candidate",
                     ROOT / "scripts/build-ruby-vendor-candidate.py")


def valid_adb_key():
    payload = bytearray(524)
    struct.pack_into("<I", payload, 0, 64)
    struct.pack_into("<I", payload, 4, 1)
    payload[8:264] = b"\x01" * 256
    payload[264:520] = b"\x02" * 256
    struct.pack_into("<I", payload, 520, 65537)
    return base64.b64encode(payload) + b" operator-key\n"


class ProductPartitionHelpers(unittest.TestCase):
    def test_compiled_android_key_is_accepted(self):
        self.assertEqual(PRODUCT.parse_android_adb_keys(valid_adb_key()), valid_adb_key())

    def test_malformed_or_multiple_keys_are_rejected(self):
        with self.assertRaises(PRODUCT.ProductImageError):
            PRODUCT.parse_android_adb_keys(b"ssh-rsa AAAA test\n")
        with self.assertRaises(PRODUCT.ProductImageError):
            PRODUCT.parse_android_adb_keys(valid_adb_key() * 2)

    def test_invalid_android_rsa_layout_is_rejected(self):
        payload = bytearray(524)
        struct.pack_into("<I", payload, 0, 63)
        struct.pack_into("<I", payload, 520, 65537)
        line = base64.b64encode(payload) + b" key\n"
        with self.assertRaisesRegex(PRODUCT.ProductImageError, "unsupported Android RSA layout"):
            PRODUCT.parse_android_adb_keys(line)

    def test_merge_replaces_duplicates_and_preserves_ruby_properties(self):
        source = b"# Ruby product\nro.product.brand=Lenovo\npersist.adb.tcp.port=5555\n"
        source += b"persist.adb.tcp.port=1234\nro.product.model=ruby\n"
        merged = PRODUCT.merge_property(source, "persist.adb.tcp.port", "5555")
        self.assertEqual(merged.count(b"persist.adb.tcp.port="), 1)
        self.assertIn(b"ro.product.brand=Lenovo\n", merged)
        self.assertIn(b"ro.product.model=ruby\n", merged)
        self.assertIn(b"persist.adb.tcp.port=5555\n", merged)

    def test_system_debug_merge_keeps_ruby_properties_and_sets_real_build_flags(self):
        ruby = (b"# Ruby build\nro.product.device=ruby\nro.build.type=user\n"
                b"ro.debuggable=0\nro.secure=1\n")
        compiled = (b"ro.build.type=userdebug\nro.debuggable=1\nro.secure=1\n"
                    b"ro.product.device=ps4\n")
        merged, selected = SYSTEM.merge_property_data(
            ruby, compiled, ("ro.build.type", "ro.debuggable", "ro.secure"))
        self.assertEqual(selected, {
            "ro.build.type": "userdebug",
            "ro.debuggable": "1",
            "ro.secure": "1",
        })
        self.assertIn(b"ro.product.device=ruby\n", merged)
        self.assertNotIn(b"ro.product.device=ps4\n", merged)
        self.assertEqual(merged.count(b"ro.build.type="), 1)
        self.assertEqual(merged.count(b"ro.debuggable="), 1)

    def test_vendor_avb_settings_and_property_metadata_are_parsed(self):
        info = """Image size:               387108864 bytes
Hash Algorithm:           sha256
Partition Name:           vendor
Salt:                     00000000000000000000000000000000
FEC num roots:            2
Prop: com.android.build.vendor.os_version -> '17'
"""
        parsed = VENDOR.parse_vendor_avb(info)
        self.assertEqual(parsed["partition_size"], 387108864)
        self.assertEqual(parsed["fec_num_roots"], 2)
        self.assertEqual(parsed["properties"], [("com.android.build.vendor.os_version", "17")])

    def test_vendor_replacement_paths_cannot_escape_vendor_tree(self):
        with self.assertRaisesRegex(SystemExit, "Unsafe vendor replacement path"):
            VENDOR.parse_replacement("../system/build.prop=/tmp/input")

    def test_system_debug_file_addition_requires_explicit_metadata(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "logcatd"
            source.write_text("#!/system/bin/sh\n")
            parsed = SYSTEM.parse_add_file(
                f"system/bin/logcatd={source},0,2000,0755,u:object_r:logcat_exec:s0")
            self.assertEqual(parsed[0].as_posix(), "system/bin/logcatd")
            self.assertEqual((parsed[2], parsed[3], parsed[4]), (0, 2000, 0o755))
            self.assertEqual(parsed[5], b"u:object_r:logcat_exec:s0")

    def test_system_symlink_addition_rejects_path_escape(self):
        with self.assertRaisesRegex(SystemExit, "Invalid new system symlink"):
            SYSTEM.parse_add_symlink(
                "system/bin/logpersist.cat=../../data,0,0,u:object_r:system_file:s0")

    def test_compiled_product_property_must_be_unambiguous(self):
        self.assertEqual(
            PRODUCT.parse_build_property(b"persist.adb.tcp.port=5555\n", "persist.adb.tcp.port"),
            "5555")
        with self.assertRaisesRegex(PRODUCT.ProductImageError, "unambiguous"):
            PRODUCT.parse_build_property(
                b"persist.adb.tcp.port=5555\npersist.adb.tcp.port=5556\n",
                "persist.adb.tcp.port")

    def test_product_avb_parameters_and_properties_are_parsed(self):
        info = """Image size:               1971519488 bytes
Original image size:      1934520320 bytes
Hash Algorithm:           sha256
Partition Name:           product
Salt:                     694d8fceac2ef8e2117756ff35d8248540d2ec3ce8fc5e5ee5169b16266773b2
FEC num roots:            2
Prop: com.android.build.product.os_version -> '17'
"""
        parsed = PRODUCT.parse_avb_info(info)
        self.assertEqual(parsed["partition_size"], 1971519488)
        self.assertEqual(parsed["fec_num_roots"], 2)
        self.assertEqual(parsed["properties"], [("com.android.build.product.os_version", "17")])

    def test_non_product_avb_footer_is_rejected(self):
        info = """Image size: 123 bytes
Original image size: 100 bytes
Hash Algorithm: sha256
Partition Name: vendor
Salt: abcd
FEC num roots: 2
"""
        with self.assertRaisesRegex(PRODUCT.ProductImageError, "not product"):
            PRODUCT.parse_avb_info(info)

    def test_xattr_sidecar_round_trips_binary_values_and_relative_paths(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            file_path = root / "adb_keys"
            file_path.write_bytes(b"public key")
            sidecar = root / "xattrs.bin"
            path_value = os.fsencode(file_path)
            name_value = b"security.selinux"
            label_value = b"u:object_r:adb_keys_file:s0"
            sidecar.write_bytes(
                f"{len(path_value)} {len(name_value)} {len(label_value)}\n".encode()
                + path_value + b"\n" + name_value + b"\n" + label_value + b"\n")
            self.assertEqual(
                PRODUCT.read_xattr_sidecar(sidecar, root),
                {"adb_keys": {"security.selinux": label_value}})

    def test_xattr_sidecar_rejects_paths_outside_extraction_root(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "tree"
            root.mkdir()
            sidecar = Path(directory) / "xattrs.bin"
            path_value = os.fsencode(Path(directory) / "outside")
            name_value = b"security.selinux"
            label_value = b"u:object_r:system_file:s0"
            sidecar.write_bytes(
                f"{len(path_value)} {len(name_value)} {len(label_value)}\n".encode()
                + path_value + b"\n" + name_value + b"\n" + label_value + b"\n")
            with self.assertRaisesRegex(PRODUCT.ProductImageError, "escapes"):
                PRODUCT.read_xattr_sidecar(sidecar, root)

    def test_product_file_replacement_rejects_symlink_targets(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            outside = root / "outside"
            outside.write_bytes(b"preserve me")
            link = root / "product-root" / "adb_keys"
            link.parent.mkdir()
            link.symlink_to(outside)
            with self.assertRaisesRegex(PRODUCT.ProductImageError, "symlink"):
                PRODUCT.replace_file(link, b"replacement")
            self.assertEqual(outside.read_bytes(), b"preserve me")

    def test_image_tree_path_rejects_symlinked_parent_directories(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "tree"
            root.mkdir()
            outside = Path(directory) / "outside"
            outside.mkdir()
            (root / "etc").symlink_to(outside, target_is_directory=True)
            with self.assertRaisesRegex(PRODUCT.ProductImageError, "real directory"):
                PRODUCT.safe_tree_path(root, Path("etc/security/adb_keys"))

    def test_pax_tar_carries_captured_selinux_labels_and_host_xattrs(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "tree"
            root.mkdir()
            key = root / "adb_keys"
            key.write_bytes(b"public key")
            os.utime(key, ns=(1_765_000_000_123_456_789,
                              1_765_000_000_123_456_789))
            os.setxattr(key, "user.boot28.note", b"host-xattr")
            symlink = root / "link"
            symlink.symlink_to("adb_keys")
            captured = {
                "adb_keys": {"security.selinux": b"u:object_r:adb_keys_file:s0"},
                "link": {"security.selinux": b"u:object_r:system_file:s0"},
            }
            archive_path = Path(directory) / "product.tar"
            PRODUCT.write_erofs_tar(root, archive_path, captured)
            with tarfile.open(archive_path) as archive:
                key_info = archive.getmember("adb_keys")
                link_info = archive.getmember("link")
            self.assertEqual(
                base64.b64decode(key_info.pax_headers["LIBARCHIVE.xattr.security.selinux"]),
                b"u:object_r:adb_keys_file:s0")
            self.assertEqual(
                base64.b64decode(key_info.pax_headers["LIBARCHIVE.xattr.user.boot28.note"]),
                b"host-xattr")
            self.assertEqual(key_info.pax_headers["mtime"], "1765000000.123456789")
            self.assertEqual(
                base64.b64decode(link_info.pax_headers["LIBARCHIVE.xattr.security.selinux"]),
                b"u:object_r:system_file:s0")


class ProductExtentTests(unittest.TestCase):
    def test_product_extent_is_read_from_lpdump(self):
        output = SimpleNamespace(stdout=(
            "super: 2048 .. 2216256: system_a (2214208 sectors)\n"
            "super: 11583488 .. 15434112: product_a (3850624 sectors)\n"))
        with mock.patch.object(ASSEMBLER, "run", return_value=output):
            start_sector, size = ASSEMBLER.logical_partition_range("lpdump", "super.img", "product_a")
        self.assertEqual(start_sector, 11583488)
        self.assertEqual(size, 3850624 * 512)  # the 16452207 product_a extent in the fixture

    def test_product_extent_must_be_unambiguous_and_contiguous(self):
        output = SimpleNamespace(stdout="super: 1 .. 3: product_a (1 sectors)\n")
        with mock.patch.object(ASSEMBLER, "run", return_value=output):
            with self.assertRaisesRegex(SystemExit, "Inconsistent"):
                ASSEMBLER.logical_partition_range("lpdump", "super.img", "product_a")


if __name__ == "__main__":
    unittest.main()
