import hashlib
import runpy
import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
runner = runpy.run_path(str(ROOT / "scripts/run-boot28-g01.py"))


class SourceLockInventoryTests(unittest.TestCase):
    def test_vendor_ramdisk_fstab_is_locked(self):
        relative = "device/sony/ps4/fstab/fstab.android-desktop"
        entries = {
            line.split(None, 1)[1]: line.split(None, 1)[0]
            for line in runner["lock_contents"]().splitlines()
        }

        self.assertEqual(
            entries[relative],
            hashlib.sha256((ROOT / relative).read_bytes()).hexdigest(),
        )


if __name__ == "__main__":
    unittest.main()
