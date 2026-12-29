import ctypes
import os
import sys
import tempfile
import unittest
from ctypes import wintypes
from unittest.mock import MagicMock, patch

os.environ["USERPROFILE"] = tempfile.mkdtemp()
os.environ["PYTHON_DOTENV_DISABLED"] = "1"
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PyQt5.QtCore import QPoint, QSize, Qt
from PyQt5.QtGui import QPixmap
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication, QWidget

import main
from ui.card import ResultCard, SnipCard
from ui.screen_snip import ScreenSnipOverlay
from utils.hotkeys import Hotkeys, WM_HOTKEY

patch("winsound.PlaySound").start()

qt_app = QApplication.instance() or QApplication([])
Aether = main.AetherCoordinator
SNIP = {"status": "SUCCESS", "title": "Your snip", "text": "Fees are due on 8 January 2027."}
READ = {"status": "SUCCESS", "summary": "Fees.", "dates": [], "left_out": 0, "missed": []}


class FakeAether(QWidget):
    asleep = False

    def relax(self):
        pass

    def change_state(self, state):
        pass

    def appear(self):
        self.show()

    def home_area(self):
        return self.geometry()

    def step_aside(self, spot):
        pass

    def go_home(self):
        pass


def coordinator():
    app = MagicMock(reading=False, snipping=False, card=None, hidden_card=None, reminder_window=None, waiting_result=None)
    app.brain.read_document.return_value = dict(READ)
    app.panel.isVisible.return_value = False
    app.start_worker = lambda worker: worker.run()
    for name in ("start_screen_snip", "launch_screen_snip", "end_screen_snip", "read_file", "on_read", "summarize_snip", "on_summary",
                 "result_card", "replace_card", "is_blocked",
                 "show_due_reminder", "align_panel", "open_last_card",
                 "on_command_finished", "show_outcome", "settle", "show_panel"):
        setattr(app, name, getattr(Aether, name).__get__(app))
    return app


class HotkeyTests(unittest.TestCase):
    def setUp(self):
        self.windows = MagicMock()
        self.snip, self.panel = MagicMock(), MagicMock()

    def start(self):
        with patch("utils.hotkeys.user32", self.windows):
            return Hotkeys({"Alt + Shift + S": self.snip, "Alt + Shift + Q": self.panel})

    def press(self, keys, number, kind=b"windows_generic_MSG"):
        message = wintypes.MSG(message=WM_HOTKEY, wParam=number)
        result = keys.nativeEventFilter(kind, ctypes.addressof(message))
        qt_app.processEvents()
        return result

    def test_each_shortcut_runs_its_own_action_once(self):
        keys = self.start()
        self.assertEqual(keys.taken, [])
        self.press(keys, 2)
        self.press(keys, 2, b"windows_dispatcher_MSG")
        self.assertEqual((self.snip.call_count, self.panel.call_count), (0, 1))

    def test_a_taken_shortcut_is_reported_and_the_other_works(self):
        self.windows.RegisterHotKey.side_effect = [0, 1]
        keys = self.start()
        self.assertEqual(keys.taken, ["Alt + Shift + S"])
        self.press(keys, 2)
        self.panel.assert_called_once()

    def test_other_messages_are_left_alone(self):
        keys = self.start()
        message = wintypes.MSG(message=0x0100, wParam=1)
        self.assertFalse(keys.nativeEventFilter(b"windows_generic_MSG", ctypes.addressof(message))[0])
        self.snip.assert_not_called()

    def test_release_gives_the_shortcuts_back(self):
        keys = self.start()
        with patch("utils.hotkeys.user32", self.windows):
            keys.release()
        self.assertEqual(self.windows.UnregisterHotKey.call_count, 2)


class StartupTests(unittest.TestCase):
    def test_aether_starts_and_closes_without_an_error(self):
        with patch.object(main, "AetherWidget") as aether, patch.object(main, "Hotkeys") as hotkeys, patch.object(main, "SleepDetector"), \
                patch.object(main.AetherPanel, "align_to_widget"), patch.object(main.QTimer, "singleShot") as later:
            aether.return_value.pos.return_value, aether.return_value.size.return_value = QPoint(300, 300), QSize(200, 200)
            hotkeys.return_value.taken = []
            app = main.AetherCoordinator()
            app.reminder_timer.stop()
            later.assert_called_once_with(1000, app.greet)
            app.greet()
            self.assertTrue(app.speech_bubble.isVisible())
            aether.return_value.file_dropped.connect.assert_called_once_with(app.read_file)
            self.assertEqual(hotkeys.call_args[0][0], {main.SNIP_KEYS: app.start_screen_snip, main.PANEL_KEYS: app.on_panel_shortcut})
            app.clean_up()
        self.assertIsNone(app.card)


class StartSnipTests(unittest.TestCase):
    def test_shortcut_is_ignored_when_it_could_leave_the_screen_stuck(self):
        for name, app in [("already snipping", coordinator()), ("settings open", coordinator()), ("menu open", coordinator())]:
            app.snipping = name == "already snipping"
            with self.subTest(name), patch.object(main, "QTimer") as timer, patch.object(main, "QApplication") as qt:
                qt.activeModalWidget.return_value = object() if name == "settings open" else None
                qt.activePopupWidget.return_value = object() if name == "menu open" else None
                app.start_screen_snip()
                Aether.on_panel_shortcut(app)
                timer.singleShot.assert_not_called()
                app.toggle_panel.assert_not_called()

    def test_snipping_again_right_away_works(self):
        app = coordinator()
        with patch.object(main, "QTimer") as timer:
            for _ in range(2):
                app.start_screen_snip()
                app.end_screen_snip()
        self.assertEqual(timer.singleShot.call_count, 2)

    def test_aether_and_the_old_card_come_back_after_a_cancel(self):
        app = coordinator()
        app.card = MagicMock()
        with patch.object(main, "QTimer"):
            app.start_screen_snip()
        app.card.hide.assert_called_once()
        app.end_screen_snip()
        app.card.show.assert_called_once()
        app.widget.appear.assert_called_once()
        self.assertFalse(app.snipping)

    def test_a_card_the_user_closed_does_not_come_back(self):
        app = coordinator()
        app.card = MagicMock()
        app.card.isVisible.return_value = False
        with patch.object(main, "QTimer"):
            app.start_screen_snip()
        app.end_screen_snip()
        app.card.show.assert_not_called()

    def test_aether_does_not_mistake_its_own_snip_for_a_fullscreen_app(self):
        app = coordinator()
        app.snipping = True
        Aether.handle_sleep_changed(app, True)
        app.widget.change_state.assert_not_called()
        app.snipping = False
        Aether.handle_sleep_changed(app, True)
        app.widget.change_state.assert_called_once_with("sleep")

    def test_reminders_stay_out_of_the_picture_and_come_back(self):
        app = coordinator()
        app.reminder_window = window = MagicMock(reminder_id=1)
        with patch.object(main, "QTimer"):
            app.start_screen_snip()
        window.hide.assert_called_once()
        app.end_screen_snip()
        window.show.assert_called_once()

    def test_a_reminder_that_becomes_due_waits_for_the_snip(self):
        app = coordinator()
        app.snipping = True
        with patch.object(main, "get_due_reminders", return_value=[{"id": 1}]), patch.object(main, "ReminderWindow") as window, \
                patch.object(main, "QApplication"):
            app.show_due_reminder()
            window.assert_not_called()
            app.end_screen_snip()
            app.show_due_reminder()
            window.assert_called_once()

    def test_an_answer_that_arrives_during_a_snip_waits_for_it(self):
        app = coordinator()
        app.snipping = True
        app.on_command_finished({"status": "FAILED", "task_type": "set_reminder", "query": "remind me at 5 to pay",
                                 "response": "Is that 5 am or 5 pm?"})
        app.widget.change_state.assert_not_called()
        app.show_speech_bubble.assert_not_called()
        app.end_screen_snip()
        app.panel.show.assert_called_once()
        app.panel.set_response.assert_called_once_with("Is that 5 am or 5 pm?")
        app.end_screen_snip()
        app.panel.set_response.assert_called_once()

    def test_aether_does_not_pop_up_in_a_snip_soon_after_an_answer(self):
        app = coordinator()
        with patch.object(main, "QTimer") as timer:
            app.on_command_finished({"status": "SUCCESS", "task_type": "unknown", "response": "Hi"})
            settle = timer.singleShot.call_args[0][1]
            app.widget.current_state = "ready"
            app.widget.change_state.reset_mock()
            app.start_screen_snip()
            settle()
            app.widget.change_state.assert_not_called()
            app.end_screen_snip()
            app.widget.change_state.assert_called_once_with("idle")

    def test_a_failed_start_brings_aether_back(self):
        app = coordinator()
        with patch.object(main, "QTimer"), patch.object(main, "ScreenSnipOverlay", side_effect=RuntimeError("no screen")):
            app.start_screen_snip()
            app.launch_screen_snip()
        self.assertFalse(app.snipping)
        app.widget.appear.assert_called_once()


class OverlayTests(unittest.TestCase):
    def setUp(self):
        self.taken = []
        self.overlay = ScreenSnipOverlay(self.taken.append)
        self.overlay.screenshot = QPixmap(800, 600)
        self.closed = MagicMock()
        self.overlay.closed.connect(self.closed)
        self.overlay.show()
        self.addCleanup(self.overlay.close)

    def drag(self, start, end):
        QTest.mousePress(self.overlay, Qt.LeftButton, pos=start)
        QTest.mouseMove(self.overlay, end)
        QTest.mouseRelease(self.overlay, Qt.LeftButton, pos=end)

    def test_selecting_an_area_finishes_the_snip(self):
        self.drag(QPoint(20, 20), QPoint(200, 120))
        self.assertEqual(len(self.taken), 1)
        self.assertTrue(os.path.exists(self.taken[0]))
        self.closed.assert_called_once()

    def test_tiny_selection_keeps_waiting_and_escape_cancels(self):
        self.drag(QPoint(20, 20), QPoint(22, 22))
        self.closed.assert_not_called()
        QTest.keyClick(self.overlay, Qt.Key_Escape)
        self.assertEqual(self.taken, [])
        self.closed.assert_called_once()


class SnipCardTests(unittest.TestCase):
    def test_copy_text_sends_nothing(self):
        app = coordinator()
        app.widget = FakeAether()
        app.on_read(dict(SNIP))
        self.assertIsInstance(app.card, SnipCard)
        app.card.copy_button.click()
        self.assertEqual(QApplication.clipboard().text(), SNIP["text"])
        app.brain.read_document.assert_not_called()

    def test_reading_a_snip_never_summarizes_or_saves_the_text(self):
        app = coordinator()
        app.widget = FakeAether()
        with patch.object(main, "extract_text_from_file", return_value=(True, SNIP["text"])), patch.object(main, "add_task_log") as log, \
                patch.object(main, "delete_snip") as delete:
            app.read_file("snip_1.png", is_own_snip=True)
        delete.assert_called_once_with("snip_1.png")
        self.assertIsInstance(app.card, SnipCard)
        app.brain.read_document.assert_not_called()
        log.assert_not_called()

    def test_summarize_replaces_the_card_in_the_same_place(self):
        app = coordinator()
        app.widget = FakeAether()
        app.on_read(dict(SNIP))
        old = app.card
        old.show()
        old.move(33, 44)
        with patch.object(main, "add_task_log"):
            old.summarize_button.click()
        self.assertIsInstance(app.card, ResultCard)
        self.assertEqual(app.card.pos(), QPoint(33, 44))
        self.assertFalse(old.isVisible())
        app.brain.read_document.assert_called_once_with(SNIP["text"])

    def test_failed_summary_keeps_the_text_and_says_why(self):
        app = coordinator()
        app.widget = FakeAether()
        app.brain.read_document.return_value = {"status": "FAILED", "response": "No internet"}
        app.on_read(dict(SNIP))
        app.card.show()
        with patch.object(main, "add_task_log"):
            app.card.summarize_button.click()
        self.assertIsInstance(app.card, SnipCard)
        self.assertEqual(app.card.note.text(), "No internet")
        self.assertTrue(app.card.summarize_button.isEnabled())

    def test_summary_never_pops_up_if_the_card_was_closed_or_replaced(self):
        app = coordinator()
        app.widget = FakeAether()
        app.on_read(dict(SNIP))
        old = app.card
        old.show()
        old.close()
        app.on_summary(old, dict(READ, title="Your snip", text="x", cut_short=False))
        self.assertFalse(old.isVisible())
        self.assertFalse(app.card.isVisible())
        self.assertIsInstance(app.card, ResultCard)
        app.on_read(dict(SNIP))
        newer = app.card
        self.addCleanup(newer.close)
        app.on_summary(old, dict(READ, title="Your snip", text="x", cut_short=False))
        self.assertIs(app.card, newer)

    def test_summary_that_arrives_during_a_new_snip_waits_for_it(self):
        app = coordinator()
        app.widget = FakeAether()
        app.on_read(dict(SNIP))
        app.card.show()
        old = app.card
        with patch.object(main, "QTimer"):
            app.start_screen_snip()
        app.on_summary(old, dict(READ, title="Your snip", text="x", cut_short=False))
        self.assertIsInstance(app.card, ResultCard)
        self.assertFalse(app.card.isVisible())
        app.end_screen_snip()
        self.assertTrue(app.card.isVisible())
        app.card.close()

    def test_file_that_finishes_during_a_snip_replaces_the_old_card(self):
        app = coordinator()
        app.widget = FakeAether()
        app.on_read(dict(SNIP))
        old = app.card
        with patch.object(main, "QTimer"):
            app.start_screen_snip()
        app.on_read(dict(READ, title="report.pdf", text="x", cut_short=False))
        self.assertFalse(app.card.isVisible())
        app.end_screen_snip()
        self.assertTrue(app.card.isVisible())
        self.assertFalse(old.isVisible())
        app.card.close()

    def test_the_start_card_and_the_snip_card_are_never_open_together(self):
        app = coordinator()
        app.widget = FakeAether()
        app.panel = main.AetherPanel()
        self.addCleanup(app.panel.close)
        app.show_panel()
        app.on_read(dict(SNIP))
        self.addCleanup(app.card.close)
        self.assertEqual((app.panel.isVisible(), app.card.isVisible()), (False, True))
        app.align_panel()
        self.assertEqual((app.panel.isVisible(), app.card.isVisible()), (False, True))
        app.show_panel()
        self.assertEqual((app.panel.isVisible(), app.card.isVisible()), (True, False))

    def test_words_on_the_screen_are_never_treated_as_html(self):
        card = SnipCard("<b>hi</b> <img src='http://example.com/x.png'>")
        self.assertIn("<b>hi</b>", card.text.toPlainText())


if __name__ == "__main__":
    unittest.main()
