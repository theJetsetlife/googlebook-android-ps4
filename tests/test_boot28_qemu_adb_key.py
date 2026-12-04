import base64
import importlib.util
from pathlib import Path
import struct
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/run-boot28-qemu-probe.py"
SPEC = importlib.util.spec_from_file_location("boot28_qemu_probe", SCRIPT)
PROBE = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(PROBE)


class ADBKeyTests(unittest.TestCase):
    def test_android_adb_public_key_payload_is_accepted(self):
        android_key = bytearray(524)
        struct.pack_into("<I", android_key, 0, 64)
        struct.pack_into("<I", android_key, 4, 1)
        android_key[8:264] = b"\x01" * 256
        android_key[264:520] = b"\x02" * 256
        struct.pack_into("<I", android_key, 520, 65537)
        payload = base64.b64encode(android_key).decode("ascii")
        with tempfile.TemporaryDirectory() as temporary:
            public_key = Path(temporary) / "adbkey.pub"
            public_key.write_text(payload + " test-key\n", encoding="ascii")
            self.assertEqual(PROBE.read_adb_key(public_key), payload)

    def test_openssh_key_is_rejected_as_adb_authorization_input(self):
        with tempfile.TemporaryDirectory() as temporary:
            public_key = Path(temporary) / "id_rsa.pub"
            public_key.write_text("ssh-rsa AAAAB3NzaC1yc2E= test\n", encoding="ascii")
            with self.assertRaisesRegex(ValueError, "Android adbkey.pub"):
                PROBE.read_adb_key(public_key)

    def test_invalid_base64_is_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            public_key = Path(temporary) / "adbkey.pub"
            public_key.write_text("not a base64 token!\n", encoding="ascii")
            with self.assertRaisesRegex(ValueError, "valid base64"):
                PROBE.read_adb_key(public_key)

    def test_non_android_rsa_payload_is_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            public_key = Path(temporary) / "adbkey.pub"
            public_key.write_text(base64.b64encode(b"bad key").decode("ascii"), encoding="ascii")
            with self.assertRaisesRegex(ValueError, "2048-bit Android RSA"):
                PROBE.read_adb_key(public_key)

    def test_unsupported_exponent_is_rejected(self):
        android_key = bytearray(524)
        struct.pack_into("<I", android_key, 0, 64)
        struct.pack_into("<I", android_key, 520, 17)
        with tempfile.TemporaryDirectory() as temporary:
            public_key = Path(temporary) / "adbkey.pub"
            public_key.write_text(base64.b64encode(android_key).decode("ascii"), encoding="ascii")
            with self.assertRaisesRegex(ValueError, "unsupported RSA exponent"):
                PROBE.read_adb_key(public_key)

    def test_adb_client_uses_matching_local_private_key_without_kernel_injection(self):
        private_key = Path("/local-only/adbkey")
        environment = PROBE.adb_client_environment(private_key)
        self.assertEqual(environment["ADB_VENDOR_KEYS"], str(private_key))
        source = SCRIPT.read_text(encoding="utf-8")
        self.assertNotIn('words.append(f"androidboot.qemu.adb.pubkey=', source)


if __name__ == "__main__":
    unittest.main()
