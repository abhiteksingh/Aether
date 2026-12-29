import os
import sys
import tempfile
import unittest
import winreg
from datetime import datetime, timedelta
from unittest.mock import MagicMock, patch

os.environ["USERPROFILE"] = tempfile.mkdtemp()
os.environ["PYTHON_DOTENV_DISABLED"] = "1"
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import groq
import httpx
from PyQt5.QtCore import Qt
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication, QDialog, QLabel

import main
from memory import history
from ui.dialogs import AetherSettingsDialog, ClearDataCard
from ui.panel import AetherPanel
from ui.widget import AetherWidget
from utils import startup

qt_app = QApplication.instance() or QApplication([])
TEST_KEY = rf"Software\AetherTest{os.getpid()}"


class SettingsTests(unittest.TestCase):
    def setUp(self):
        history.clear_all_data()
        for change in (patch.object(startup, "RUN_KEY", TEST_KEY), patch.object(sys, "frozen", True, create=True),
                       patch.object(sys, "executable", r"C:\Apps\Aether Companion\AetherCompanion.exe")):
            change.start()
            self.addCleanup(change.stop)
        self.addCleanup(self.remove_key)
        self.dialog = self.open()

    def remove_key(self):
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, TEST_KEY)
        except FileNotFoundError:
            pass

    def open(self):
        dialog = AetherSettingsDialog()
        self.addCleanup(dialog.close)
        dialog.show()
        return dialog

    def entry(self):
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, TEST_KEY) as key:
                return winreg.QueryValueEx(key, "AetherCompanion")[0]
        except FileNotFoundError:
            return None

    def test_start_with_windows_is_off_until_it_is_saved(self):
        self.assertFalse(self.dialog.startup_box.isChecked())
        self.dialog.startup_box.setChecked(True)
        self.assertIsNone(self.entry())
        self.dialog.btn_save_config.click()
        self.assertEqual(self.entry(), r'"C:\Apps\Aether Companion\AetherCompanion.exe"')
        again = self.open()
        self.assertTrue(again.startup_box.isChecked())
        again.startup_box.setChecked(False)
        again.btn_save_config.click()
        self.assertIsNone(self.entry())
        self.open().btn_save_config.click()

    def test_an_entry_for_another_copy_counts_as_off(self):
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, TEST_KEY) as key:
            winreg.SetValueEx(key, "AetherCompanion", 0, winreg.REG_SZ, r'"C:\Old\AetherCompanion.exe"')
        self.assertFalse(self.open().startup_box.isChecked())

    def test_it_is_offered_only_in_the_installed_app(self):
        with patch.object(sys, "frozen", False):
            dialog = self.open()
            self.assertTrue(dialog.startup_box.isHidden())
            dialog.btn_save_config.click()
        self.assertIsNone(self.entry())

    def test_a_refused_startup_change_is_shown(self):
        self.dialog.startup_box.setChecked(True)
        with patch.object(startup.winreg, "CreateKey", side_effect=PermissionError("blocked")):
            self.dialog.btn_save_config.click()
        self.assertTrue(self.dialog.isVisible())
        self.assertIn("Windows", self.dialog.problem.text())

    def test_a_bad_spending_limit_is_not_saved(self):
        for bad in ("abc", "0", "-5", "nan", "inf", "5 cents"):
            with self.subTest(bad):
                self.dialog.budget_input.setText(bad)
                self.dialog.btn_save_config.click()
                self.assertTrue(self.dialog.isVisible())
                self.assertIn("above 0", self.dialog.problem.text())
                self.assertEqual(history.get_setting("daily_token_budget_cents", "none"), "none")
        for good, saved in (("12.5", "12.5"), ("", "50")):
            dialog = self.open()
            dialog.budget_input.setText(good)
            dialog.btn_save_config.click()
            self.assertEqual((dialog.result(), history.get_setting("daily_token_budget_cents")), (QDialog.Accepted, saved))

    def test_only_save_says_saved(self):
        for button, said in (("btn_close", False), ("btn_save_config", True)):
            with self.subTest(button):
                app = MagicMock()
                app.panel = AetherPanel()
                self.addCleanup(app.panel.close)
                with patch.object(AetherSettingsDialog, "exec_", lambda dialog: (getattr(dialog, button).click(), dialog.result())[1]):
                    main.AetherCoordinator.open_settings(app)
                self.assertEqual(app.show_speech_bubble.called, said)
                app.brain.reload_client.assert_called_once()

    def test_enter_saves(self):
        self.dialog.groq_input.setText("dummy")
        with patch.object(ClearDataCard, "exec_", return_value=QDialog.Rejected) as ask:
            QTest.keyClick(self.dialog.groq_input, Qt.Key_Return)
            ask.assert_not_called()
        self.assertEqual((self.dialog.result(), history.get_setting("groq_api_key")), (QDialog.Accepted, "dummy"))

    def test_enter_on_dismiss_does_not_save(self):
        self.dialog.groq_input.setText("dummy")
        self.dialog.btn_close.setFocus()
        QTest.keyClick(self.dialog.btn_close, Qt.Key_Return)
        self.assertEqual((self.dialog.result(), history.get_setting("groq_api_key", "none")), (QDialog.Rejected, "none"))
        self.assertFalse(self.dialog.isVisible())

    def test_a_failed_save_leaves_startup_alone(self):
        self.dialog.startup_box.setChecked(True)
        with patch.object(history, "set_setting", side_effect=OSError("disk full")):
            self.dialog.btn_save_config.click()
        self.assertIsNone(self.entry())
        self.assertIn("couldn't save", self.dialog.problem.text())

    def test_nothing_is_cleared_while_aether_is_working(self):
        history.add_task_log("unknown", "private words", "ok")
        workers = [MagicMock()]
        dialog = AetherSettingsDialog(is_busy=lambda: any(worker.isRunning() for worker in workers))
        self.addCleanup(dialog.close)
        with patch.object(ClearDataCard, "exec_", return_value=QDialog.Accepted) as ask:
            dialog.btn_clear_db.click()
            ask.assert_not_called()
            self.assertIn("still working", dialog.problem.text())
            self.assertEqual(len(history.get_recent_tasks(5)), 1)
            workers[0].isRunning.return_value = False
            dialog.btn_clear_db.click()
        self.assertEqual((history.get_recent_tasks(5), dialog.problem.text()), ([], ""))

    def test_settings_knows_when_aether_is_working(self):
        app = MagicMock(active_workers=[MagicMock()])
        with patch("ui.dialogs.AetherSettingsDialog") as dialog:
            main.AetherCoordinator.open_settings(app)
        is_busy = dialog.call_args.kwargs["is_busy"]
        self.assertTrue(is_busy())
        app.active_workers[0].isRunning.return_value = False
        self.assertFalse(is_busy())

    def test_cleared_history_leaves_the_panel_too(self):
        history.add_task_log("unknown", "private words", "ok")
        app = MagicMock(panel=AetherPanel())
        self.addCleanup(app.panel.close)
        private = lambda: [item for row in range(app.panel.history_list.count())
                           for item in [app.panel.history_list.itemWidget(app.panel.history_list.item(row))]
                           if "private words" in str([label.text() for label in item.findChildren(QLabel)] + [item.toolTip()] + [getattr(item, "text", str)()])]
        self.assertTrue(private())
        with patch.object(AetherSettingsDialog, "exec_", lambda dialog: (history.clear_all_data(), QDialog.Rejected)[1]):
            main.AetherCoordinator.open_settings(app)
        self.assertFalse(private())

    def test_an_empty_key_box_keeps_the_key_from_env(self):
        with patch("utils.config.GROQ_API_KEY", "from-env"), patch("brain.agent.Groq") as groq:
            self.dialog.btn_save_config.click()
            main.AetherBrain()
            self.assertEqual(groq.call_args.kwargs["api_key"], "from-env")


class SmallFixesTests(unittest.TestCase):
    def setUp(self):
        history.clear_all_data()

    def test_newest_task_is_first_even_in_the_same_second(self):
        for number in range(3):
            history.add_task_log("unknown", f"task {number}", "ok")
        self.assertEqual([task["query"] for task in history.get_recent_tasks(3)], ["task 2", "task 1", "task 0"])

    def test_an_old_error_goes_when_the_retry_works(self):
        history.add_reminder("call mom", datetime.now() + timedelta(hours=1))
        panel = AetherPanel()
        self.addCleanup(panel.close)
        panel.set_response("Opened Notepad.")
        for change, target in (("I couldn't cancel", "cancel_reminder"), ("I couldn't bring", "restore_reminder")):
            with self.subTest(target):
                for _ in range(2):
                    with patch(f"ui.panel.{target}", side_effect=OSError("disk full")):
                        panel.reminder_rows[0].button.click()
                    self.assertIn(change, panel.response_label.text())
                panel.reminder_rows[0].button.click()
                self.assertEqual(panel.response_label.text(), "Opened Notepad.")

    def test_nothing_appears_over_a_fullscreen_app(self):
        with patch("ui.widget.play_sound"), patch("ui.widget.AnimationCacheLoader.start"):
            widget = AetherWidget()
            self.addCleanup(widget.close)
            widget.show()
            app = MagicMock(widget=widget, snipping=False, hidden_card=None, reminder_window=None, waiting_result=None)
            main.AetherCoordinator.handle_sleep_changed(app, True)
            for state in ("active", "ready", "error", "idle"):
                widget.change_state(state)
                self.assertFalse(widget.isVisible(), state)
            main.AetherCoordinator.end_screen_snip(app)
            self.assertFalse(widget.isVisible())
            app.show_speech_bubble.reset_mock()
            answer = {"status": "SUCCESS", "task_type": "unknown", "query": "why", "response": "Because."}
            with patch.object(main, "QTimer"):
                main.AetherCoordinator.on_command_finished(app, dict(answer))
                app.show_speech_bubble.assert_not_called()
                app.panel.set_response.assert_called_with("Because.")
                main.AetherCoordinator.handle_sleep_changed(app, False)
                self.assertTrue(widget.isVisible())
                main.AetherCoordinator.on_command_finished(app, dict(answer))
                app.show_speech_bubble.assert_called_once()

    def test_a_slow_groq_is_not_waited_for_long(self):
        with patch("brain.agent.config.GROQ_API_KEY", "dummy"):
            brain = main.AetherBrain()
        self.assertEqual((brain.groq_client.timeout, brain.groq_client.max_retries), (20, 0))
        slow = groq.APITimeoutError(request=httpx.Request("POST", "https://example.com"))
        brain.groq_client = MagicMock()
        create = brain.groq_client.chat.completions.create
        create.side_effect = slow
        for ask in (lambda: brain.process_command("why is the sky blue")["response"], lambda: brain.read_document("Fees")["response"],
                    lambda: brain.answer_about("Fees", "When?")[1]):
            create.reset_mock()
            self.assertIn("too long", ask())
            self.assertEqual(create.call_count, 2)

    def test_a_usage_limit_is_said_at_once(self):
        calls = []
        def answer(request):
            calls.append(request)
            return httpx.Response(429, headers={"retry-after": "60"}, json={"error": {"message": "limit"}})
        with patch("brain.agent.config.GROQ_API_KEY", "dummy"):
            brain = main.AetherBrain()
        brain.groq_client = brain.groq_client.with_options(http_client=httpx.Client(transport=httpx.MockTransport(answer)))
        with patch("time.sleep") as sleep:
            self.assertIn("my limit", brain.process_command("why is the sky blue")["response"])
        self.assertEqual((len(calls), sleep.call_count), (1, 0))

    def test_an_old_reading_message_never_comes_back(self):
        panel = AetherPanel()
        self.addCleanup(panel.close)
        app = MagicMock(panel=panel, reading=False)
        panel.show_files([], choose=True)
        main.AetherCoordinator.read_file(app, "C:/x/first.txt")
        main.AetherCoordinator.on_read(app, {"status": "FAILED", "response": "I couldn't open that file."})
        with patch.object(main, "SnipCard"):
            main.AetherCoordinator.on_read(app, {"status": "SUCCESS", "text": "Fees"})
        self.assertNotIn("first.txt", panel.response_label.text())
        self.assertNotIn("couldn't", panel.response_label.text())


if __name__ == "__main__":
    unittest.main()
