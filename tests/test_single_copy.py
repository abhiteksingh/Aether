import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ["USERPROFILE"] = tempfile.mkdtemp()
os.environ["PYTHON_DOTENV_DISABLED"] = "1"
os.environ["QT_QPA_PLATFORM"] = "offscreen"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import main

TEST_LOCK = f"AetherCompanionTest{os.getpid()}"


class SingleCopyTests(unittest.TestCase):
    def test_second_copy_sees_the_first(self):
        with patch.object(main, "MUTEX_NAME", TEST_LOCK):
            self.assertFalse(main.already_running())
            code = f"import main; main.MUTEX_NAME = {TEST_LOCK!r}; print(main.already_running())"
            second = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(second.stdout.strip(), "True", second.stderr)

    def test_installer_looks_for_the_same_lock(self):
        self.assertIn(f"\nAppMutex={main.MUTEX_NAME}\n", Path(ROOT, "setup.iss").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
