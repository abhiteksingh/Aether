import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from unittest.mock import MagicMock, patch

os.environ["USERPROFILE"] = tempfile.mkdtemp()
os.environ["PYTHON_DOTENV_DISABLED"] = "1"
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PyQt5.QtCore import QRect, Qt
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication, QDialog, QWidget

import main
from memory import history
from ui.card import ResultCard, SnipCard
from ui.dialogs import AetherSettingsDialog, ClearDataCard
from ui.panel import AetherPanel

patch("winsound.PlaySound").start()

qt_app = QApplication.instance() or QApplication([])
Aether = main.AetherCoordinator
FILE = {"status": "SUCCESS", "title": "fees.pdf", "text": "Fees", "summary": "Pay.", "dates": [], "left_out": 0, "missed": [], "cut_short": False}


class FakeAether(QWidget):
    asleep = False
    current_state = "idle"

    def __init__(self):
        super().__init__()
        self.setGeometry(QRect(560, 380, 200, 200))

    def change_state(self, state):
        pass

    def appear(self):
        pass

    def home_area(self):
        return self.geometry()

    def step_aside(self, spot):
        pass

    def go_home(self):
        pass


class StartCardTests(unittest.TestCase):
    def setUp(self):
        history.clear_all_data()
        self.panel = AetherPanel()
        self.addCleanup(self.panel.close)
        self.app = app = MagicMock(panel=self.panel, widget=FakeAether(), reading=False, snipping=False, card=None,
                                   hidden_card=None, reminder_window=None, waiting_result=None)
        for name in ("toggle_panel", "show_panel", "align_panel", "open_last_card", "replace_card", "result_card", "on_read", "read_file",
                     "on_snip_taken", "on_summary", "on_command_finished", "show_outcome", "start_screen_snip", "end_screen_snip", "open_settings", "settle",
                     "handle_sleep_changed", "show_due_reminder", "on_reminder_answered", "on_reminder_changed", "is_blocked"):
            setattr(app, name, getattr(Aether, name).__get__(app))
        self.panel.last_clicked.connect(app.open_last_card)

    def open_file(self):
        self.app.on_read(dict(FILE))
        self.addCleanup(self.app.card.close)
        return self.app.card

    def test_clicking_aether_closes_the_file_then_opens_the_start_with_a_way_back(self):
        card = self.open_file()
        self.assertTrue(card.isVisible())
        self.app.toggle_panel()
        self.assertEqual((card.isVisible(), self.panel.isVisible()), (False, False))
        self.app.toggle_panel()
        self.assertEqual((card.isVisible(), self.panel.isVisible(), self.panel.page), (False, True, "start"))
        self.assertEqual((self.panel.last_row.isVisible(), self.panel.last_row.text()), (True, "fees.pdf"))
        self.panel.last_row.click()
        self.assertEqual((card.isVisible(), self.panel.isVisible()), (True, False))
        self.app.brain.read_document.assert_not_called()

    def test_there_is_no_way_back_before_the_first_file(self):
        self.app.toggle_panel()
        self.assertFalse(self.panel.last_row.isVisible())

    def test_big_buttons(self):
        clicks = []
        self.panel.choose_clicked.connect(lambda: clicks.append("file"))
        self.panel.snip_clicked.connect(lambda: clicks.append("snip"))
        self.panel.file_tile.click()
        self.panel.snip_tile.click()
        self.assertEqual(clicks, ["file", "snip"])

    def test_the_start_shows_the_next_reminder_and_opens_the_list(self):
        self.app.toggle_panel()
        self.assertEqual(self.panel.next_row.text(), "Nothing coming up")
        for minutes, message in ((90, "later"), (30, "sooner")):
            history.add_reminder(message, datetime.now() + timedelta(minutes=minutes))
        self.panel.reload_reminders()
        self.assertEqual(self.panel.next_row.text(), "sooner")
        self.assertIn("and 1 more", self.panel.next_row.detail)
        self.panel.next_row.click()
        self.assertEqual([row.isVisible() for row in self.panel.reminder_rows], [True, True])
        self.panel.reminder_rows[0].button.click()
        self.assertEqual(self.panel.next_row.text(), "later")
        self.panel.back_button.click()
        self.assertTrue(self.panel.start.isVisible())

    def test_a_failed_cancel_can_be_seen_on_the_list(self):
        history.add_reminder("fees", datetime.now() + timedelta(minutes=30))
        self.app.toggle_panel()
        self.panel.show_coming_up()
        with patch("ui.panel.cancel_reminder", side_effect=OSError("disk full")):
            self.panel.reminder_rows[0].button.click()
        self.assertTrue(self.panel.response_label.isVisible())
        self.assertTrue(self.panel.reminder_rows[0].isVisible())
        self.panel.reminder_rows[0].button.click()
        self.assertFalse(self.panel.response_label.isVisible())

    def test_an_answer_that_came_while_closed_waits_but_a_seen_one_does_not(self):
        self.panel.set_response("Because.")
        self.app.toggle_panel()
        self.assertEqual((self.panel.page, self.panel.response_label.text()), ("answer", "Because."))
        self.app.toggle_panel()
        self.app.toggle_panel()
        self.assertEqual(self.panel.page, "start")

    def test_an_unsaved_reminder_stays_until_the_user_leaves_it(self):
        self.app.toggle_panel()
        self.panel.set_response("Is this right?")
        self.panel.show_reminder({"when": datetime.now() + timedelta(hours=1), "message": "call mom"})
        self.open_file()
        self.app.toggle_panel()
        self.app.toggle_panel()
        self.assertTrue(self.panel.answer_rows[0].isVisible())
        self.panel.back_button.click()
        self.assertEqual((self.panel.answer_rows, self.panel.page), ([], "start"))

    def test_every_answer_shows_its_buttons(self):
        self.app.toggle_panel()
        file = {"name": "a.txt", "path": "C:/x/a.txt", "modified_time": 0}
        for extra in ({"files": [file]}, {"offers": [{"app": "Notepad"}]}, {"choose_file": True},
                      {"reminder": {"when": datetime.now() + timedelta(hours=1), "message": "call mom"}}):
            with self.subTest(extra), patch.object(main, "QTimer"):
                self.app.on_command_finished({"status": "SUCCESS", "task_type": "unknown", "query": "x", "response": "Here.", **extra})
                button = self.panel.answer_rows[0].button if self.panel.answer_rows else self.panel.choose_button
                self.assertTrue(button.isVisible())
                self.assertTrue(self.panel.rect().contains(button.mapTo(self.panel, button.rect().center())))

    def test_the_start_card_comes_back_after_a_cancelled_snip_but_not_over_a_new_one(self):
        self.app.toggle_panel()
        with patch.object(main, "QTimer"):
            self.app.start_screen_snip()
            self.assertFalse(self.panel.isVisible())
            self.app.end_screen_snip()
            self.assertTrue(self.panel.isVisible())
            self.app.start_screen_snip()
            self.app.end_screen_snip()
            with patch.object(main, "ReadWorker"):
                self.app.on_snip_taken("snip_1.png")
        self.assertFalse(self.panel.isVisible())

    def test_a_summary_for_a_closed_snip_waits_behind_the_way_back(self):
        self.app.on_read({"status": "SUCCESS", "text": "Fees"})
        snip = self.app.card
        self.assertIsInstance(snip, SnipCard)
        self.app.toggle_panel()
        self.app.toggle_panel()
        self.app.on_summary(snip, dict(FILE, title="Your snip"))
        self.assertTrue(self.panel.isVisible())
        self.panel.last_row.click()
        self.assertIsInstance(self.app.card, ResultCard)
        self.assertTrue(self.app.card.isVisible())
        self.app.card.close()

    def test_clearing_all_data_also_forgets_the_last_file_and_answer(self):
        self.open_file()
        self.app.toggle_panel()
        self.app.toggle_panel()
        self.panel.set_response("Private answer")

        def clear(dialog):
            with patch.object(ClearDataCard, "exec_", return_value=QDialog.Accepted):
                dialog.clear_all_data()
            return QDialog.Rejected

        self.app.active_workers = []
        with patch.object(AetherSettingsDialog, "exec_", clear):
            self.app.open_settings()
        self.assertIsNone(self.app.card)
        self.assertEqual((self.panel.last_row.isVisible(), self.panel.response_label.text()), (False, ""))

    def test_aether_thinks_and_then_shows_how_it_went(self):
        app, moods = self.app, []
        app.widget.change_state = moods.append
        app.widget.relax = lambda: moods.append("relax")
        app.summarize_snip, app.ask_about = Aether.summarize_snip.__get__(app), Aether.ask_about.__get__(app)
        for ok, after in ((True, "ready"), (False, "error")):
            with self.subTest(ok=ok), patch.object(main, "QTimer"), patch.object(main, "SummarizeWorker"), patch.object(main, "AskWorker") as ask:
                result = FILE if ok else {"status": "FAILED", "response": "No internet."}
                app.on_read({"status": "SUCCESS", "text": "Fees"})
                self.addCleanup(app.card.close)
                moods.clear()
                app.summarize_snip(app.card, "Fees")
                app.on_summary(app.card, dict(result))
                self.assertEqual(moods, ["active", after])
                moods.clear()
                app.on_read(dict(result))
                self.assertEqual(moods, [after])
                moods.clear()
                app.ask_about(MagicMock(), "Fees", "When?")
                finish = ask.return_value.done.connect.call_args[0][0]
                finish("On Monday.", ok)
                self.assertEqual(moods, ["active", after])
                app.reading = True
                finish("On Monday.", ok)
                app.reading, app.snipping = False, True
                finish("On Monday.", ok)
                self.assertEqual(moods, ["active", after, "relax"])
                app.snipping = False

    def test_aether_says_it_himself_and_never_with_a_windows_notification(self):
        self.app.widget.tray_icon = MagicMock()
        with patch.object(self.app, "show_speech_bubble") as say:
            self.app.on_command_finished({"status": "SUCCESS", "task_type": "open_app", "query": "open paint", "response": "Opened Paint."})
        self.app.widget.tray_icon.showMessage.assert_not_called()
        self.assertEqual(say.call_args[0][0], "Opened Paint.")

    def test_clearing_all_data_also_empties_the_typing_box(self):
        self.panel.input_field.setText("private draft")
        self.app.active_workers = []
        with patch("ui.dialogs.AetherSettingsDialog") as dialog:
            dialog.return_value.cleared = True
            self.app.open_settings()
        self.assertEqual(self.panel.input_field.text(), "")

    def test_an_answer_that_a_file_replaced_is_still_there(self):
        self.app.toggle_panel()
        self.panel.set_response("Because.")
        self.open_file()
        self.app.toggle_panel()
        self.app.toggle_panel()
        self.assertEqual((self.panel.page, self.panel.response_label.text()), ("answer", "Because."))
        self.app.toggle_panel()
        self.app.toggle_panel()
        self.assertEqual(self.panel.page, "start")

    def test_a_file_card_stays_away_from_a_fullscreen_app(self):
        card = self.open_file()
        self.app.handle_sleep_changed(True)
        self.app.widget.asleep = True
        self.assertFalse(card.isVisible())
        late = self.open_file()
        self.assertFalse(late.isVisible())
        self.app.on_read({"status": "SUCCESS", "text": "Fees"})
        self.assertTrue(self.app.card.isVisible())
        self.app.card.close()
        late = self.open_file()
        self.assertFalse(late.isVisible())
        self.app.widget.asleep = False
        self.app.handle_sleep_changed(False)
        self.assertTrue(late.isVisible())

    def test_after_a_snip_only_an_unseen_answer_comes_back(self):
        answer = {"status": "SUCCESS", "task_type": "unknown", "query": "why", "response": "Because."}
        self.app.toggle_panel()
        self.panel.set_response("Select the part you want me to read.")
        for waiting, page in ((None, "start"), (answer, "answer")):
            with self.subTest(waiting=waiting), patch.object(main, "QTimer"), patch.object(main, "ReadWorker"):
                self.app.start_screen_snip()
                self.app.waiting_result = waiting
                self.app.end_screen_snip()
                self.app.on_snip_taken("snip_1.png")
                self.app.reading = False
                self.app.toggle_panel()
                self.assertEqual(self.panel.page, page)

    def test_later_and_done_also_change_the_file_card(self):
        day = (datetime.now() + timedelta(days=3)).date()
        self.app.on_read(dict(FILE, dates=[{"what": "Fees", "quote": "Fees are due.", "when": "soon", "days": [day]}]))
        row = self.app.card.rows[0]
        self.addCleanup(self.app.card.close)
        row.button.click()
        for number, button in ((1, "Undo"), (None, "Remind me")):
            history.move_reminder(row.reminder_id, datetime.now() - timedelta(minutes=1))
            old = row.day_label.text()
            self.app.show_due_reminder()
            window = self.app.reminder_window
            window.done_button.click() if number is None else window.later_button.menu().actions()[number].trigger()
            self.assertNotEqual(row.day_label.text(), old)
            self.assertEqual(row.button.text(), button)
        self.assertEqual(history.get_upcoming_reminders(datetime.now()), [])

    def test_a_snip_never_starts_over_an_open_window(self):
        dialog = QDialog()
        dialog.setModal(True)
        dialog.show()
        self.addCleanup(dialog.close)
        with patch.object(main, "QTimer") as timer:
            self.app.start_screen_snip()
            timer.singleShot.assert_not_called()
            dialog.close()
            self.app.start_screen_snip()
            timer.singleShot.assert_called_once()

    def test_many_rows_scroll_and_the_card_stays_on_the_screen(self):
        for number in range(20):
            history.add_reminder(f"reminder {number}", datetime.now() + timedelta(hours=number + 1))
        self.app.toggle_panel()
        self.panel.show_coming_up()
        qt_app.processEvents()
        self.assertGreater(self.panel.reminders_scroll.verticalScrollBar().maximum(), 0)
        self.assertTrue(QApplication.desktop().availableGeometry().contains(self.panel.card_area()))
        self.assertEqual(self.panel.card_area().width(), self.panel.WIDTH)

    def test_words_are_never_treated_as_html(self):
        self.panel.set_response("<img src='http://example.com/x.png'>")
        self.assertEqual(self.panel.response_label.textFormat(), Qt.PlainText)

    def test_typing_and_escape(self):
        sent = []
        self.panel.submitted.connect(sent.append)
        self.app.toggle_panel()
        QTest.keyClicks(self.panel.input_field, "open notepad")
        QTest.keyClick(self.panel.input_field, Qt.Key_Return)
        self.assertEqual(sent, ["open notepad"])
        QTest.keyClick(self.panel.input_field, Qt.Key_Escape)
        self.assertFalse(self.panel.isVisible())


if __name__ == "__main__":
    unittest.main()
