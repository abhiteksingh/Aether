import os
import sys
import tempfile
import unittest
from unittest.mock import patch

os.environ["USERPROFILE"] = tempfile.mkdtemp()
os.environ["PYTHON_DOTENV_DISABLED"] = "1"
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PyQt5.QtWidgets import QApplication, QDialog

from memory import history
from ui.dialogs import AetherSettingsDialog, ClearDataCard

qt_app = QApplication.instance() or QApplication([])


def table_names():
    conn = history.get_connection()
    try:
        return {r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")} - {"sqlite_sequence"}
    finally:
        conn.close()


class HistoryTests(unittest.TestCase):
    def setUp(self):
        history.clear_all_data()
        history.init_db()
        conn = history.get_connection()
        conn.execute("CREATE TABLE clipboard_history (id INTEGER PRIMARY KEY, content BLOB)")
        conn.commit()
        conn.close()

    def test_recent_list_hides_removed_features(self):
        history.add_task_log("open_app", "open notepad", "ok")
        for kind in history.REMOVED_TASK_TYPES:
            history.add_task_log(kind, "private text", "private text")
        self.assertEqual([t["query"] for t in history.get_recent_tasks(3)], ["open notepad"])

    def clear_from_settings(self, answer):
        dialog = AetherSettingsDialog()
        with patch.object(ClearDataCard, "exec_", return_value=answer):
            dialog.clear_all_data()

    def test_clear_all_data_removes_every_table(self):
        self.clear_from_settings(QDialog.Accepted)
        self.assertEqual(table_names(), set())
        history.add_task_log("open_app", "open notepad", "ok")
        self.assertEqual(len(history.get_recent_tasks(3)), 1)

    def test_clear_all_data_can_be_cancelled(self):
        before = table_names()
        self.clear_from_settings(QDialog.Rejected)
        self.assertEqual(table_names(), before)


if __name__ == "__main__":
    unittest.main()
