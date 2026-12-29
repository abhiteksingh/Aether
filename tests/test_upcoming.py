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

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QApplication

import main
from memory import history
from ui.card import DateRow, ReminderWindow, ResultCard
from ui.panel import AetherPanel

patch("winsound.PlaySound").start()

qt_app = QApplication.instance() or QApplication([])


def soon(minutes):
    return datetime.now() + timedelta(minutes=minutes)


def saved():
    return [r["message"] for r in history.get_upcoming_reminders(datetime.now())]


class UpcomingTests(unittest.TestCase):
    def setUp(self):
        history.clear_all_data()
        self.panel = AetherPanel()
        self.addCleanup(self.panel.close)

    def rows(self):
        self.panel.reload_reminders()
        return self.panel.reminder_rows

    def test_only_coming_reminders_soonest_first(self):
        history.add_reminder("later", soon(60 * 48))
        history.add_reminder("sooner", soon(30))
        history.add_reminder("already due", soon(-1))
        self.assertEqual([row.title.text() for row in self.rows()], ["sooner", "later"])
        self.assertRegex(self.rows()[0].detail.text(), "^(At|Tomorrow at) ")

    def test_empty_list_says_so(self):
        self.assertEqual(self.rows(), [])
        self.assertFalse(self.panel.no_reminders.isHidden())
        history.add_reminder("stretch", soon(30))
        self.rows()
        self.assertTrue(self.panel.no_reminders.isHidden())

    def test_cancel_and_undo(self):
        when = soon(30).replace(microsecond=0)
        history.add_reminder("stretch", when, "From: notes.txt")
        history.add_reminder("other", soon(40))
        self.rows()[0].button.click()
        self.assertEqual(saved(), ["other"])
        row = self.rows()[0]
        self.assertEqual((row.detail.text(), row.button.text()), ("Cancelled", "Undo"))
        row.button.click()
        back = history.get_upcoming_reminders(datetime.now())[0]
        self.assertEqual((back["message"], back["due_at"], back["details"]), ("stretch", when, "From: notes.txt"))
        self.assertEqual(self.rows()[0].button.text(), "Cancel")

    def test_cancelling_in_the_list_also_changes_the_card(self):
        day = (datetime.now() + timedelta(days=3)).date()
        found = {"what": "Fees", "quote": "Fees are due.", "when": "soon", "days": [day]}
        app = MagicMock(panel=self.panel, card=ResultCard({"title": "a.pdf", "summary": "Fees.", "dates": [found, dict(found, what="Exam")],
                                                           "left_out": 0, "missed": [], "cut_short": False}))
        self.panel.reminder_changed.connect(lambda *a: main.AetherCoordinator.on_reminder_changed(app, *a))
        fees, exam = app.card.rows
        fees.button.click()
        exam.button.click()

        def click_in_list():
            next(row for row in self.rows() if row.title.text() == "Fees").button.click()

        click_in_list()
        self.assertEqual((fees.button.text(), exam.button.text()), ("Remind me", "Undo"))
        self.assertNotIn("I'll remind you", fees.day_label.text())
        click_in_list()
        self.assertEqual(fees.button.text(), "Undo")
        self.assertIn("I'll remind you", fees.day_label.text())
        fees.button.click()
        self.assertEqual(saved(), ["Exam"])

    def test_cancelled_ones_are_gone_when_the_panel_opens_again(self):
        history.add_reminder("stretch", soon(30))
        self.rows()[0].button.click()
        self.panel.show()
        self.assertEqual(self.panel.reminder_rows, [])

    def test_nothing_can_be_undone_after_clearing_all_data(self):
        history.add_reminder("private", soon(30))
        self.rows()[0].button.click()
        history.clear_all_data()
        app = MagicMock(panel=self.panel)
        with patch("ui.dialogs.AetherSettingsDialog"):
            main.AetherCoordinator.open_settings(app)
        self.assertEqual(self.panel.reminder_rows, [])

    def test_undo_keeps_a_card_connected_to_its_reminder(self):
        reminder_id = history.add_reminder("fees", soon(30))
        self.rows()[0].button.click()
        self.rows()[0].button.click()
        self.assertEqual(history.get_upcoming_reminders(datetime.now())[0]["id"], reminder_id)

    def test_card_and_panel_together_never_save_a_reminder_twice(self):
        tomorrow = (datetime.now() + timedelta(days=1)).date()
        card = DateRow({"what": "fees", "when": "tomorrow", "quote": "Fees are due.", "days": [tomorrow]}, "notes.txt")
        for order in (["panel", "card", "panel", "card"], ["panel", "card", "card", "panel"]):
            with self.subTest(order=order):
                history.clear_all_data()
                self.panel.forget_cancelled()
                if card.button.text() == "Undo":
                    card.button.click()
                card.button.click()
                for place in order:
                    rows = self.rows()
                    if place == "card":
                        card.button.click()
                    elif rows:
                        rows[0].button.click()
                self.assertLessEqual(len(saved()), 1)
                self.assertLessEqual(len(self.rows()), 1)

    def test_card_and_panel_never_cover_each_other(self):
        card = ResultCard({"title": "a.pdf", "summary": "Fees.", "dates": [], "left_out": 0, "missed": [], "cut_short": False})
        self.addCleanup(card.close)
        app = MagicMock(panel=self.panel, card=card, snipping=False)
        app.widget.asleep = False
        self.panel.show()
        main.AetherCoordinator.replace_card(app, card)
        self.assertEqual((self.panel.isVisible(), card.isVisible()), (False, True))
        app.align_panel = lambda: None
        main.AetherCoordinator.show_panel(app)
        self.assertEqual((self.panel.isVisible(), card.isVisible()), (True, False))

    def test_an_old_undo_never_changes_a_newer_time(self):
        reminder_id = history.add_reminder("fees", soon(30))
        self.rows()[0].button.click()
        newer = soon(90).replace(microsecond=0)
        history.add_reminder("fees", newer, "", reminder_id)
        self.panel.reminder_rows[0].button.click()
        self.assertEqual(history.get_upcoming_reminders(datetime.now())[0]["due_at"], newer)

    def test_due_window_goes_away_with_its_reminder(self):
        app = MagicMock(reminder_window=None, snipping=False, panel=self.panel)
        with patch.object(ReminderWindow, "show_in_corner"):
            history.add_reminder("private", soon(-1))
            main.AetherCoordinator.show_due_reminder(app)
            history.clear_all_data()
            history.add_reminder("new", soon(-1))
            new_id = history.get_due_reminders(datetime.now())[0]["id"]
            old_window = app.reminder_window
            main.AetherCoordinator.show_due_reminder(app)
        self.assertTrue(old_window.has_answer)
        self.assertEqual(app.reminder_window.reminder_id, new_id)
        self.assertEqual(len(history.get_due_reminders(datetime.now())), 1)

    def test_cancel_never_removes_a_reminder_that_just_became_due(self):
        reminder_id = history.add_reminder("stretch", soon(30))
        row = self.rows()[0]
        history.move_reminder(reminder_id, soon(-1))
        row.button.click()
        self.assertEqual(self.panel.reminder_rows, [])
        self.assertEqual(len(history.get_due_reminders(datetime.now())), 1)

    def test_failed_cancel_is_not_shown_as_cancelled(self):
        history.add_reminder("stretch", soon(30))
        row = self.rows()[0]
        with patch("ui.panel.cancel_reminder", side_effect=OSError("disk full")):
            row.button.click()
        self.assertEqual(self.rows()[0].button.text(), "Cancel")
        self.assertIn("couldn't cancel", self.panel.response_label.text())

    def test_unchanged_list_is_not_rebuilt(self):
        history.add_reminder("stretch", soon(60 * 48))
        self.assertIs(self.rows()[0], self.rows()[0])

    def test_message_is_never_treated_as_html(self):
        history.add_reminder("<img src='http://example.com/x.png'>", soon(30))
        row = self.rows()[0]
        self.assertEqual(row.title.textFormat(), Qt.PlainText)
        self.assertNotIn("<img", row.toolTip())

    def test_open_panel_is_kept_up_to_date(self):
        app = MagicMock(reminder_window=None, snipping=False, panel=self.panel)
        self.panel.show()
        history.add_reminder("fees", soon(30))
        main.AetherCoordinator.show_due_reminder(app)
        self.assertEqual([row.title.text() for row in self.panel.reminder_rows], ["fees"])


if __name__ == "__main__":
    unittest.main()
