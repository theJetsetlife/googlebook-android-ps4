"""The ISA audit must cover every executable byte, and must classify by exact encoding."""
import importlib.util
from pathlib import Path
import unittest

import capstone

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/boot28-isa-audit.py"
spec = importlib.util.spec_from_file_location("isa_audit", SCRIPT)
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)

NOP = b"\x90"
BAD = b"\x06"  # PUSH ES: not a 64-bit instruction, so capstone refuses it
VPADDQ_YMM = bytes.fromhex("c5fdd4c1")


def decoder():
    md = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_64)
    md.detail = True
    return md


class ResyncTests(unittest.TestCase):
    def test_decoding_continues_after_undecodable_bytes(self):
        blob = NOP + BAD + BAD + VPADDQ_YMM + NOP
        stats = {}
        insns = list(audit.disasm_resync(decoder(), blob, 0x1000, stats))
        self.assertEqual([i.address for i in insns], [0x1000, 0x1003, 0x1007])
        self.assertEqual(stats["undecodable_bytes"], 2)

    def test_every_byte_is_either_decoded_or_counted(self):
        blob = (NOP + BAD) * 5 + VPADDQ_YMM * 3
        stats = {}
        insns = list(audit.disasm_resync(decoder(), blob, 0, stats))
        covered = sum(i.size for i in insns) + stats.get("undecodable_bytes", 0)
        self.assertEqual(covered, len(blob))

    def test_window_boundary_does_not_split_or_lose_instructions(self):
        old = audit.DISASM_WINDOW
        audit.DISASM_WINDOW = 8
        try:
            blob = VPADDQ_YMM * 11 + BAD + VPADDQ_YMM * 5
            stats = {}
            insns = list(audit.disasm_resync(decoder(), blob, 0x2000, stats))
        finally:
            audit.DISASM_WINDOW = old
        self.assertEqual(len(insns), 16)
        self.assertEqual(stats["undecodable_bytes"], 1)
        self.assertEqual([i.address for i in insns][:3], [0x2000, 0x2004, 0x2008])


class InventoryTests(unittest.TestCase):
    def record(self):
        def finding(raw, profile="unsupported_by_profile"):
            return {"category": "uncertain_reachability_requires_runtime_validation",
                    "encoding": {"bytes": raw}, "profile_status": profile}
        return {"findings": [finding("c5fdd4c1"), finding("c5fdd4c2"),
                             finding("aa", "feature_support_unverified")]}

    def test_only_the_exact_encoding_is_blessed(self):
        record = self.record()
        audit.apply_emulator_inventory(record, {"encodings": {"c5fdd4c1": {"status": "validated"}}})
        self.assertEqual(record["emulator_supported_count"], 1)
        self.assertEqual(record["unsupported_count"], 1)
        self.assertEqual(record["unverified_count"], 1)
        self.assertEqual(record["findings"][0]["category"], "supported_by_existing_kernel_isa_emulator")
        self.assertEqual(record["findings"][1]["emulator_status"], "not_listed")

    def test_removing_an_encoding_from_the_inventory_unblesses_it(self):
        record = self.record()
        audit.apply_emulator_inventory(record, {"encodings": {"c5fdd4c1": {"status": "validated"}}})
        audit.apply_emulator_inventory(record, {"encodings": {}})
        self.assertEqual(record["emulator_supported_count"], 0)
        self.assertEqual(record["findings"][0]["category"], "uncertain_reachability_requires_runtime_validation")


if __name__ == "__main__":
    unittest.main()
