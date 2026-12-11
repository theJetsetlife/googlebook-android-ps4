import sys as _sys
from pathlib import Path as _Path
for _dir in (_Path(__file__).resolve().parents[1] / "scripts", _Path(__file__).resolve().parent):
    if str(_dir) not in _sys.path:
        _sys.path.insert(0, str(_dir))
import os
import tempfile
import unittest
from pathlib import Path

from boot28_eng_apex_integration import readback_directory


class ReadbackDirectoryTests(unittest.TestCase):

    def test_writable_parent_is_used(self):
        with tempfile.TemporaryDirectory() as tmp:
            image = Path(tmp) / "system" / "system-a.erofs"
            image.parent.mkdir()

            self.assertEqual(readback_directory(image), image.parent)

    @unittest.skipIf(os.geteuid() == 0, "root can write everywhere")
    def test_unwritable_parent_falls_back_to_a_writable_ancestor(self):
        with tempfile.TemporaryDirectory() as tmp:
            outer = Path(tmp)
            locked = outer / "system"
            locked.mkdir()
            image = locked / "system-a.erofs"
            locked.chmod(0o555)

            try:
                self.assertEqual(readback_directory(image), outer)
            finally:
                locked.chmod(0o755)


if __name__ == "__main__":
    unittest.main()
