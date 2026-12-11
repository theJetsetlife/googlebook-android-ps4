
import sys as _sys
from pathlib import Path as _Path
for _dir in (_Path(__file__).resolve().parents[1] / "scripts", _Path(__file__).resolve().parent):
    if str(_dir) not in _sys.path:
        _sys.path.insert(0, str(_dir))
import struct
import unittest

from boot28_eng_elf_closure import (
    INTERPRETER,
    ROOTS,
    parse_elf,
    resolve_closure,
)


def elf(
    needed=(),
    interpreter=None,
    soname=None,
    runpath=None,
    machine=62,
):
    data = bytearray(1536)
    address = 0x400000

    strings = bytearray(b"\0")
    tags = []

    def add_string(tag, value):
        tags.append((tag, len(strings)))
        strings.extend(value.encode("ascii") + b"\0")

    for name in needed:
        add_string(1, name)

    if soname is not None:
        add_string(14, soname)

    if runpath is not None:
        add_string(29, runpath)

    tags.extend([
        (5, address + 768),
        (10, len(strings)),
        (0, 0),
    ])

    dynamic = b"".join(
        struct.pack("<qQ", tag, value)
        for tag, value in tags
    )

    data[256:256 + len(dynamic)] = dynamic
    data[768:768 + len(strings)] = strings

    segments = [
        (1, 5, 0, address, 0, len(data), len(data), 4096),
        (2, 4, 256, address + 256, 0,
         len(dynamic), len(dynamic), 8),
    ]

    if interpreter is not None:
        value = interpreter.encode("ascii") + b"\0"

        data[1280:1280 + len(value)] = value

        segments.append(
            (3, 4, 1280, address + 1280, 0,
             len(value), len(value), 1)
        )

    ident = b"\x7fELF" + bytes((2, 1, 1)) + bytes(9)

    struct.pack_into(
        "<16sHHIQQQIHHHHHH",
        data, 0,
        ident, 3, machine, 1, address, 64,
        0, 0, 64, 56, len(segments), 0, 0, 0,
    )

    for index, segment in enumerate(segments):
        struct.pack_into(
            "<IIQQQQQQ",
            data,
            64 + index * 56,
            *segment,
        )

    return bytes(data)


class ElfClosureTests(unittest.TestCase):

    def setUp(self):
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

    def resolve(self):
        return resolve_closure(self.files.__getitem__)

    def test_recursive_closure(self):
        result = self.resolve()

        self.assertEqual(result["elf_count"], 5)
        self.assertEqual(
            result["libraries"],
            [
                "system/lib64/liba.so",
                "system/lib64/libb.so",
            ],
        )

    def test_dependency_cycle(self):
        self.files["system/lib64/libb.so"] = elf(
            needed=("liba.so",),
            soname="libb.so",
        )

        self.assertEqual(self.resolve()["elf_count"], 5)

    def test_missing_library(self):
        del self.files["system/lib64/libb.so"]

        with self.assertRaises(ValueError):
            self.resolve()

    def test_wrong_architecture(self):
        self.files[ROOTS[1]] = elf(machine=183)

        with self.assertRaises(ValueError):
            self.resolve()

    def test_wrong_interpreter(self):
        self.files[ROOTS[1]] = elf(
            interpreter="/lib64/ld-linux-x86-64.so.2"
        )

        with self.assertRaises(ValueError):
            self.resolve()

    def test_soname_mismatch(self):
        self.files["system/lib64/liba.so"] = elf(
            soname="incorrect.so"
        )

        with self.assertRaises(ValueError):
            self.resolve()

    def test_dependency_path_rejected(self):
        self.files[ROOTS[1]] = elf(
            needed=("../../liba.so",),
            interpreter=INTERPRETER,
        )

        with self.assertRaises(ValueError):
            self.resolve()

    def test_runpath_rejected(self):
        self.files["system/lib64/liba.so"] = elf(
            runpath="/tmp",
        )

        with self.assertRaises(ValueError):
            self.resolve()

    def test_truncated_elf(self):
        with self.assertRaises(ValueError):
            parse_elf(b"\x7fELF")

    def test_dynamic_executable_without_interpreter(self):
        self.files[ROOTS[1]] = elf(
            needed=("liba.so",),
        )

        with self.assertRaises(ValueError):
            self.resolve()


if __name__ == "__main__":
    unittest.main()
