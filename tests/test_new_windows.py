import ast
import glob
import os
import re
import sys
import tempfile
import unittest
import winsound
from datetime import datetime, timedelta
from unittest.mock import MagicMock, patch

os.environ["USERPROFILE"] = tempfile.mkdtemp()
os.environ["PYTHON_DOTENV_DISABLED"] = "1"
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PyQt5.QtCore import QPoint, QRect, QSize, Qt, QTimer
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication, QDialog

import main
from memory import history
from ui.card import ReminderWindow
from ui.dialogs import AetherSettingsDialog, AetherSpeechBubble, ClearDataCard
from ui.panel import AetherPanel
from ui.sounds import play_sound
from ui.widget import AetherWidget
from utils import config

patch("winsound.PlaySound").start()

qt_app = QApplication.instance() or QApplication([])


def screen():
    return QApplication.primaryScreen().availableGeometry()


class ReminderTests(unittest.TestCase):
    def setUp(self):
        history.clear_all_data()

    def open(self, message="Pay the fees", details=""):
        history.add_reminder(message, datetime.now() - timedelta(minutes=1), details)
        window = ReminderWindow(history.get_due_reminders(datetime.now())[0])
        self.addCleanup(window.dismiss)
        window.show_in_corner()
        return window

    def test_a_note_never_pushes_it_down_over_aether(self):
        window = self.open()
        bottom = window.card_area().bottom()
        window.set_waiting(2)
        window.show_note(window.problem, "I couldn't save that. Please try again.")
        self.assertEqual(window.card_area().bottom(), bottom)

    def test_escape_and_enter_never_answer_it(self):
        window = self.open()
        for key in (Qt.Key_Escape, Qt.Key_Return):
            QTest.keyClick(window, key)
        self.assertTrue(window.isVisible())
        self.assertEqual(len(history.get_due_reminders(datetime.now())), 1)

    def test_every_later_choice_moves_it(self):
        for number, minutes in ((0, 10), (1, 60)):
            window = self.open()
            window.later_button.menu().actions()[number].trigger()
            self.assertFalse(window.isVisible())
            due = history.get_upcoming_reminders(datetime.now())[0]["due_at"]
            self.assertAlmostEqual((due - datetime.now()).total_seconds(), minutes * 60, delta=5)
            history.clear_all_data()
        window = self.open()
        window.later_button.menu().actions()[2].trigger()
        due = history.get_upcoming_reminders(datetime.now())[0]["due_at"]
        self.assertEqual((due.date(), due.hour), ((datetime.now() + timedelta(days=1)).date(), 9))

    def test_the_buttons_of_a_long_one_stay_on_the_screen(self):
        window = self.open("Pay the fees at the office. " * 40, "A long sentence from the file. " * 40)
        window.set_waiting(3)
        qt_app.processEvents()
        self.assertTrue(screen().contains(window.card_area()))
        for button in (window.done_button, window.later_button):
            self.assertTrue(window.rect().contains(button.mapTo(window, button.rect().bottomRight())))
        self.assertGreater(window.words_scroll.verticalScrollBar().maximum(), 0)


class SettingsWindowTests(unittest.TestCase):
    def setUp(self):
        history.clear_all_data()

    def test_it_covers_the_start_card_and_stays_on_the_screen(self):
        panel = AetherPanel()
        self.addCleanup(panel.close)
        panel.set_card_area(QRect(100, 60, panel.WIDTH, 500))
        panel.show()
        dialog = AetherSettingsDialog(panel)
        self.addCleanup(dialog.close)
        dialog.show()
        self.assertTrue(dialog.card_area().contains(panel.card_area()))
        self.assertTrue(screen().contains(dialog.card_area()))

    def test_a_problem_can_be_read_without_hiding_the_buttons(self):
        dialog = AetherSettingsDialog()
        self.addCleanup(dialog.close)
        dialog.show()
        before = dialog.card_area()
        dialog.budget_input.setText("abc")
        dialog.btn_save_config.click()
        qt_app.processEvents()
        self.assertTrue(dialog.problem.isVisible())
        self.assertEqual(dialog.card_area().bottom(), before.bottom())
        self.assertGreaterEqual(dialog.problem.height(), dialog.problem.heightForWidth(dialog.problem.width()))
        self.assertTrue(dialog.rect().contains(dialog.btn_save_config.geometry()))

    def test_escape_closes_without_saving(self):
        dialog = AetherSettingsDialog()
        dialog.show()
        dialog.groq_input.setText("dummy")
        QTest.keyClick(dialog.groq_input, Qt.Key_Escape)
        self.assertEqual((dialog.isVisible(), history.get_setting("groq_api_key", "none")), (False, "none"))

    def test_clearing_asks_first_and_no_is_the_default(self):
        history.add_task_log("unknown", "private", "ok")
        dialog = AetherSettingsDialog()
        self.addCleanup(dialog.close)
        def press(key):
            def answer():
                question = QApplication.activeModalWidget()
                self.assertIsInstance(question, ClearDataCard)
                QTest.keyClick(question.focusWidget() or question, key)
            QTimer.singleShot(50, answer)
            dialog.btn_clear_db.click()
        dialog.show()
        for key in (Qt.Key_Return, Qt.Key_Space, Qt.Key_Escape):
            press(key)
            self.assertEqual((dialog.cleared, dialog.isVisible(), len(history.get_recent_tasks(3))), (False, True, 1))
        QTimer.singleShot(50, lambda: QApplication.activeModalWidget().clear_button.click())
        dialog.btn_clear_db.click()
        self.assertEqual((dialog.cleared, dialog.isVisible(), history.get_recent_tasks(3)), (True, False, []))

    def test_a_failed_clear_says_so(self):
        dialog = AetherSettingsDialog()
        self.addCleanup(dialog.close)
        with patch.object(ClearDataCard, "exec_", return_value=QDialog.Accepted), patch.object(history, "clear_all_data", side_effect=OSError("locked")):
            dialog.btn_clear_db.click()
        self.assertFalse(dialog.cleared)
        self.assertIn("couldn't clear", dialog.problem.text())


class SoundTests(unittest.TestCase):
    def test_every_sound_is_our_own_file(self):
        names = set()
        for path in ("main.py", "ui/widget.py", "ui/card.py"):
            with open(path, encoding="utf-8") as code:
                names |= set(re.findall(r'play_sound\("(\w+)"\)', code.read()))
        self.assertEqual(names, {"thinking", "ready", "relax", "error", "reminder"})
        for name in names:
            with patch("winsound.PlaySound") as play:
                play_sound(name)
            path, how = play.call_args[0]
            self.assertTrue(os.path.isfile(path) and path.startswith(str(config.SOUNDS_DIR)), path)
            self.assertTrue(how & winsound.SND_NODEFAULT)

    def test_a_missing_sound_is_silent(self):
        with patch("winsound.PlaySound", side_effect=RuntimeError("Failed to play sound")):
            play_sound("ready")


class WordsTests(unittest.TestCase):
    def test_the_app_uses_no_technical_words(self):
        for path in ("main.py", "brain/agent.py", *glob.glob("ui/*.py"), *glob.glob("tasks/*.py")):
            with open(path, encoding="utf-8") as file:
                tree = ast.parse(file.read())
            hidden = set()
            for node in ast.walk(tree):
                is_print = isinstance(node, ast.Call) and getattr(node.func, "id", "") in ("print", "ValueError")
                if is_print or (isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant)):
                    hidden |= {id(part) for part in ast.walk(node)}
            words = [node.value for node in ast.walk(tree) if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in hidden]
            self.assertEqual([text for text in words if re.search(r"Groq|\bAI\b", text)], [], path)

    def test_a_crash_shows_a_simple_line_and_not_the_error(self):
        brain, results = MagicMock(), []
        brain.process_command.side_effect = RuntimeError("0x8007 private words")
        worker = main.CommandProcessorWorker(brain, "open notepad")
        worker.done.connect(results.append)
        with patch.object(main, "add_task_log"):
            worker.run()
        self.assertEqual(results[0]["status"], "FAILED")
        self.assertIn("try again", results[0]["response"])
        self.assertNotIn("0x8007", results[0]["response"])

    def test_the_mood_in_the_menu_is_what_a_click_does(self):
        with patch("ui.widget.play_sound"), patch("ui.widget.AnimationCacheLoader.start"):
            aether = AetherWidget()
            self.addCleanup(aether.close)
            for state, words, after in (("idle", "Look happy", "ready"), ("processing", "Look happy", "ready"), ("ready", "Relax", "idle")):
                aether.set_mood(state)
                with patch("ui.widget.new_menu") as menu:
                    aether.show_context_menu(QPoint(0, 0))
                next(slot for text, slot in (call.args for call in menu.return_value.addAction.call_args_list) if text == words)()
                self.assertEqual(aether.current_state, after)


class BubbleTests(unittest.TestCase):
    def setUp(self):
        self.bubble = AetherSpeechBubble()
        self.addCleanup(self.bubble.close)

    def say(self, text, x=300, y=300):
        self.bubble.show_text(text, QPoint(x, y), QSize(200, 200))
        return self.bubble.body().translated(self.bubble.pos())

    def test_words_are_never_treated_as_html_or_links(self):
        self.say("<a href='http://example.com'>Reading</a> <img src='http://example.com/x.png'>")
        self.assertEqual(self.bubble.label.textFormat(), Qt.PlainText)
        self.assertFalse(self.bubble.label.openExternalLinks())

    def test_it_never_covers_aether_or_the_card_beside_him(self):
        for x, y in ((300, 300), (0, 0), (600, 0), (600, 400), (0, 400)):
            for text in ("Hi.", "Another app already uses these keys, so that won't work here. Right-click me instead. " * 2):
                with self.subTest(x=x, y=y, text=text[:5]):
                    body = self.say(text, x, y)
                    self.assertFalse(body.intersects(QRect(x, y + AetherSpeechBubble.HEADROOM, 200, 200 - AetherSpeechBubble.HEADROOM)))
                    self.assertTrue(screen().contains(body))
                    if x == 300:
                        self.assertGreaterEqual(body.left(), x)
                        self.assertLessEqual(body.right(), x + 200)

    def test_all_the_words_fit(self):
        self.say("Reading Hostel_fee_notice_for_second_year_students_2026-27_final_version_signed.pdf.")
        label = self.bubble.label
        self.assertGreaterEqual(label.height(), label.heightForWidth(label.width()))

    def test_it_only_speaks_when_the_card_does_not_say_it(self):
        app = MagicMock(reminder_window=None)
        speak = lambda **more: main.AetherCoordinator.show_speech_bubble(app, "Hi", **more)
        app.panel.isVisible.return_value = True
        speak(on_card=True)
        app.speech_bubble.show_text.assert_not_called()
        speak()
        app.panel.isVisible.return_value = False
        speak(on_card=True)
        self.assertEqual(app.speech_bubble.show_text.call_count, 2)


if __name__ == "__main__":
    unittest.main()
