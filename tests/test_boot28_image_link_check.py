import importlib.util
import json
import os
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "boot28_image_link_check.py"
SPEC = importlib.util.spec_from_file_location("boot28_image_link_check", SCRIPT)
LINK = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = LINK
SPEC.loader.exec_module(LINK)


def build_elf(path, *, needed=(), defines=(), undefines=(), weak_undefines=(), etype=3):
    """Write a minimal ELF64 object that carries only a dynamic symbol table."""
    dynstr = b"\0"
    offsets = {}

    def add(name):
        nonlocal dynstr
        if name not in offsets:
            offsets[name] = len(dynstr)
            dynstr += name.encode() + b"\0"
        return offsets[name]

    symbols = [struct.pack("<IBBHQQ", 0, 0, 0, 0, 0, 0)]
    for name in defines:
        symbols.append(struct.pack("<IBBHQQ", add(name), (1 << 4) | 2, 0, 1, 0x1000, 8))
    for name in undefines:
        symbols.append(struct.pack("<IBBHQQ", add(name), (1 << 4) | 2, 0, 0, 0, 0))
    for name in weak_undefines:
        symbols.append(struct.pack("<IBBHQQ", add(name), (2 << 4) | 2, 0, 0, 0, 0))
    dynsym = b"".join(symbols)
    dynamic = b"".join(struct.pack("<qQ", 1, add(name)) for name in needed)
    dynamic += struct.pack("<qQ", 0, 0)
    shstr = b"\0.dynsym\0.dynstr\0.dynamic\0.shstrtab\0"
    body = b""
    layout = {}
    base = 64
    for key, blob in (("dynsym", dynsym), ("dynstr", dynstr), ("dynamic", dynamic), ("shstr", shstr)):
        layout[key] = (base + len(body), len(blob))
        body += blob
    shoff = base + len(body)
    shoff += (-shoff) % 8
    pad = b"\0" * (shoff - base - len(body))

    def section(name, kind, key, link=0, entsize=0):
        offset, size = layout[key]
        return struct.pack("<IIQQQQIIQQ", name, kind, 0, 0, offset, size, link, 0, 8, entsize)

    sections = (
        b"\0" * 64
        + section(1, 11, "dynsym", link=2, entsize=24)
        + section(9, 3, "dynstr")
        + section(17, 6, "dynamic", link=2, entsize=16)
        + section(26, 3, "shstr")
    )
    header = (
        b"\x7fELF" + bytes([2, 1, 1, 0]) + b"\0" * 8
        + struct.pack("<HHIQQQIHHHHHH", etype, 62, 1, 0, 0, shoff, 0, 64, 0, 0, 64, 5, 4)
    )
    Path(path).write_bytes(header + body + pad + sections)


class ImageLinkCheckTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "lib64").mkdir()
        (self.root / "bin").mkdir()

    def tearDown(self):
        self.temp.cleanup()

    def run_check(self, **kwargs):
        return LINK.check({"system": str(self.root)}, **kwargs)

    def test_parser_reads_needed_defined_and_undefined_symbols(self):
        target = self.root / "lib64" / "liba.so"
        build_elf(target, needed=["libb.so"], defines=["alpha"], undefines=["beta"], weak_undefines=["gamma"])
        info = LINK.parse_elf(str(target))
        self.assertEqual(info.needed, ["libb.so"])
        self.assertEqual(info.defined, {"alpha"})
        self.assertEqual(info.undefined, {"beta"})

    def test_non_elf_files_are_ignored(self):
        (self.root / "bin" / "script").write_text("#!/bin/sh\n")
        self.assertIsNone(LINK.parse_elf(str(self.root / "bin" / "script")))
        self.assertEqual(self.run_check()["findings"], [])

    def test_resolved_symbol_is_clean(self):
        build_elf(self.root / "lib64" / "libdep.so", defines=["needed_fn"])
        build_elf(self.root / "bin" / "tool", needed=["libdep.so"], undefines=["needed_fn"], etype=2)
        self.assertEqual(self.run_check()["findings"], [])

    def test_missing_symbol_is_reported_against_the_target(self):
        build_elf(self.root / "lib64" / "libdep.so", defines=["other_fn"])
        build_elf(self.root / "bin" / "tool", needed=["libdep.so"], undefines=["needed_fn"], etype=2)
        findings = self.run_check()["findings"]
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0]["target"], "system:bin/tool")
        self.assertEqual(findings[0]["unresolved"], {"tool": ["needed_fn"]})
        self.assertTrue(findings[0]["complete_closure"])

    def test_symbol_unresolved_inside_a_dependency_is_reported_against_it(self):
        build_elf(self.root / "lib64" / "libdep.so", undefines=["gone"])
        build_elf(self.root / "bin" / "tool", needed=["libdep.so"], etype=2)
        findings = self.run_check()["findings"]
        self.assertEqual(findings[0]["unresolved"], {"libdep.so": ["gone"]})

    def test_missing_library_is_reported(self):
        build_elf(self.root / "bin" / "tool", needed=["libabsent.so"], etype=2)
        findings = self.run_check()["findings"]
        self.assertEqual(findings[0]["missing_libraries"], ["libabsent.so"])
        self.assertFalse(findings[0]["complete_closure"])

    def test_apex_libraries_satisfy_needed_entries(self):
        apex = self.root / "apexlib"
        apex.mkdir()
        build_elf(apex / "libapex.so", defines=["from_apex"])
        build_elf(self.root / "bin" / "tool", needed=["libapex.so"], undefines=["from_apex"], etype=2)
        report = self.run_check(apex_libraries={"libapex.so": str(apex / "libapex.so")})
        self.assertEqual(report["findings"], [])

    def test_weak_undefined_symbols_are_not_failures(self):
        build_elf(self.root / "bin" / "tool", weak_undefines=["optional_fn"], etype=2)
        self.assertEqual(self.run_check()["findings"], [])

    def test_partition_local_library_wins_over_other_partitions(self):
        other = self.root / "other"
        (other / "lib64").mkdir(parents=True)
        build_elf(other / "lib64" / "libdep.so", defines=["wrong_fn"])
        build_elf(self.root / "lib64" / "libdep.so", defines=["needed_fn"])
        build_elf(self.root / "bin" / "tool", needed=["libdep.so"], undefines=["needed_fn"], etype=2)
        report = LINK.check({"system": str(self.root), "other": str(other)})
        self.assertEqual(report["findings"], [])

    def test_command_line_baseline_and_failure_status(self):
        build_elf(self.root / "lib64" / "libdep.so", defines=["other_fn"])
        build_elf(self.root / "bin" / "tool", needed=["libdep.so"], undefines=["needed_fn"], etype=2)
        base = [sys.executable, "-I", str(SCRIPT), "--root", f"system={self.root}", "--fail-on-unresolved"]
        failing = subprocess.run(base, capture_output=True, text=True)
        self.assertEqual(failing.returncode, 1)
        self.assertIn("system:bin/tool", failing.stdout)
        baseline = self.root / "baseline.json"
        baseline.write_text(json.dumps({"accepted": [
            {"target": "system:bin/tool", "library": "tool", "reason": "documented donor issue"}]}))
        passing = subprocess.run(base + ["--baseline", str(baseline)], capture_output=True, text=True)
        self.assertEqual(passing.returncode, 0, passing.stdout + passing.stderr)

    def test_baseline_entry_without_reason_is_rejected(self):
        baseline = self.root / "baseline.json"
        baseline.write_text(json.dumps({"accepted": [{"target": "system:bin/tool", "library": "tool"}]}))
        result = subprocess.run(
            [sys.executable, "-I", str(SCRIPT), "--root", f"system={self.root}", "--baseline", str(baseline)],
            capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("reason", result.stderr)

    def test_shipped_baseline_is_well_formed(self):
        path = SCRIPT.parents[1] / "docs" / "BOOT28" / "image-link-baseline.json"
        entries = json.loads(path.read_text())["accepted"]
        self.assertTrue(entries)
        for entry in entries:
            self.assertTrue(entry["target"] and entry["library"] and entry["reason"])


if __name__ == "__main__":
    unittest.main()
