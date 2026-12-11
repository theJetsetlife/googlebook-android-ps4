
import sys as _sys
from pathlib import Path as _Path
for _dir in (_Path(__file__).resolve().parents[1] / "scripts", _Path(__file__).resolve().parent):
    if str(_dir) not in _sys.path:
        _sys.path.insert(0, str(_dir))
import tempfile
import unittest
from pathlib import Path, PurePosixPath

from boot28_eng_elf_closure import (
    ROOTS,
    INTERPRETER,
)

from boot28_eng_efi_archive import (
    encode_archive,
    compress_efi_archive,
)

from boot28_eng_efi_packager import (
    PRODUCT,
    resolve_verified_elf,
    verify_packaged_elf,
)

from test_boot28_eng_elf_closure import elf

from test_boot28_eng_efi_packager import SyntheticEvidence

from test_boot28_eng_efi_archive import (
    directory,
    regular,
)


class EfiClosureIntegrationTests(unittest.TestCase):

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()

        self.addCleanup(self.temp.cleanup)

        self.root = Path(self.temp.name)
        self.evidence = SyntheticEvidence(self.root)

        self.files = {
            ROOTS[0]: elf(),

            ROOTS[1]: elf(
                needed=("liba.so",),
                interpreter=INTERPRETER,
            ),

            ROOTS[2]: elf(
                needed=("libb.so",),
                interpreter=INTERPRETER,
            ),

            "system/lib64/liba.so": elf(
                needed=("libb.so",),
                soname="liba.so",
            ),

            "system/lib64/libb.so": elf(
                soname="libb.so",
            ),
        }

        for name, payload in self.files.items():
            self.evidence.add(
                PRODUCT + "vendor_ramdisk/" + name,
                payload,
            )

    def archive(self):
        entries = {}

        for name, payload in self.files.items():
            path = PurePosixPath(
                "first_stage_ramdisk/" + name
            )

            for parent in path.parents:
                if parent.as_posix() != ".":
                    entries[parent.as_posix()] = directory()

            entries[path.as_posix()] = regular(payload)

        return compress_efi_archive(
            encode_archive(entries)
        )

    def test_verified_recursive_resolution(self):
        closure = resolve_verified_elf(self.evidence)

        self.assertEqual(closure["elf_count"], 5)

        self.assertEqual(
            closure["libraries"],
            [
                "system/lib64/liba.so",
                "system/lib64/libb.so",
            ],
        )

    def test_unrecorded_dependency_rejected(self):
        relative = (
            PRODUCT
            + "vendor_ramdisk/system/lib64/libb.so"
        )

        del self.evidence.hashes[relative]

        with self.assertRaises(ValueError):
            resolve_verified_elf(self.evidence)

    def test_modified_dependency_rejected(self):
        relative = (
            PRODUCT
            + "vendor_ramdisk/system/lib64/libb.so"
        )

        path = self.evidence.out_dir / relative

        path.write_bytes(b"modified")

        with self.assertRaises(ValueError):
            resolve_verified_elf(self.evidence)

    def test_archive_roundtrip_closure(self):
        expected = resolve_verified_elf(self.evidence)

        actual = verify_packaged_elf(
            self.archive(),
            expected,
        )

        self.assertEqual(actual, expected)

    def test_archive_missing_library(self):
        expected = resolve_verified_elf(self.evidence)

        del self.files["system/lib64/libb.so"]

        with self.assertRaises(ValueError):
            verify_packaged_elf(
                self.archive(),
                expected,
            )

    def test_archive_unexpected_library(self):
        expected = resolve_verified_elf(self.evidence)

        self.files["system/lib64/libextra.so"] = elf(
            soname="libextra.so"
        )

        with self.assertRaises(ValueError):
            verify_packaged_elf(
                self.archive(),
                expected,
            )

    def test_archive_modified_library(self):
        expected = resolve_verified_elf(self.evidence)

        name = "system/lib64/libb.so"

        payload = bytearray(self.files[name])

        payload[-1] = 1

        self.files[name] = bytes(payload)

        with self.assertRaises(ValueError):
            verify_packaged_elf(
                self.archive(),
                expected,
            )


if __name__ == "__main__":
    unittest.main()
