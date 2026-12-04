"""Ensure tool failures cannot approve an uninspected runtime component."""
import importlib.util
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

SPEC = importlib.util.spec_from_file_location(
    "closure_audit", Path(__file__).resolve().parents[1] / "scripts/boot28-elf-closure-audit.py")
AUDIT = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(AUDIT)


class InspectionFailureTest(unittest.TestCase):
    def test_symbol_reader_failure_rejects_component(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            binary = root / "init"
            binary.write_bytes(b"test fixture")
            report = root / "report.json"
            def tool_output(*args):
                if args[0] == "llvm-nm":
                    raise subprocess.CalledProcessError(1, args, stderr="invalid symbol table")
                return ""
            argv = ["audit", "--root", directory, "--binary", str(binary),
                    "--search-dir", "/lib64", "--json-out", str(report)]
            with patch("sys.argv", argv), patch.object(AUDIT, "output", side_effect=tool_output):
                self.assertEqual(AUDIT.main(), 1)
            result = json.loads(report.read_text())
            self.assertEqual(result["status"], "fail")
            self.assertIn("symbol inspection failed", result["unresolved_dt_needed"][0]["error"])


if __name__ == "__main__":
    unittest.main()
