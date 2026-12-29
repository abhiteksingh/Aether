import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

CHECK = """
import ctypes
from PyQt5.QtWidgets import QApplication
from ui.widget import AetherWidget

app = QApplication([])
aether = AetherWidget()
aether.move(-3000, -3000)
aether.show()
app.processEvents()
get_prop = ctypes.windll.user32.GetPropW
get_prop.argtypes, get_prop.restype = [ctypes.c_void_p, ctypes.c_wchar_p], ctypes.c_void_p
print("accepts files:", bool(get_prop(int(aether.winId()), "OleDropTargetInterface")), flush=True)
aether.release_video()
aether.tray_icon.hide()
import os
os._exit(0)
"""


class DropFileTests(unittest.TestCase):
    def test_windows_lets_files_be_dropped_on_aether(self):
        env = dict(os.environ, USERPROFILE=tempfile.mkdtemp(), PYTHON_DOTENV_DISABLED="1", QT_QPA_PLATFORM="windows")
        result = subprocess.run([sys.executable, "-c", CHECK], cwd=ROOT, env=env, capture_output=True, text=True, timeout=60)
        self.assertIn("accepts files: True", result.stdout, result.stderr)


if __name__ == "__main__":
    unittest.main()
