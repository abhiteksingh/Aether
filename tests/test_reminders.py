import os
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta
from unittest.mock import MagicMock, patch

os.environ["USERPROFILE"] = tempfile.mkdtemp()
os.environ["PYTHON_DOTENV_DISABLED"] = "1"
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PyQt5.QtWidgets import QApplication

import main
from memory import history
from tasks.reminder import friendly_time, reminder_times, set_reminder

patch("winsound.PlaySound").start()

qt_app = QApplication.instance() or QApplication([])
NOW = datetime(2027, 1, 7, 12, 0)


def oldest_due(now):
    return next(iter(history.get_due_reminders(now)), None)


class SavedReminderTests(unittest.TestCase):
    def setUp(self):
        history.clear_all_data()

    def test_due_reminders_come_back_oldest_first(self):
        history.add_reminder("later", NOW + timedelta(seconds=1))
        history.add_reminder("second", NOW)
        history.add_reminder("missed yesterday", NOW - timedelta(days=1), "From: fees.pdf")
        first = oldest_due(NOW)
        self.assertEqual((first["message"], first["details"], first["due_at"]),
                         ("missed yesterday", "From: fees.pdf", NOW - timedelta(days=1)))
        history.delete_reminder(first["id"])
        second = oldest_due(NOW)
        self.assertEqual(second["message"], "second")
        history.move_reminder(second["id"], NOW + timedelta(minutes=10))
        self.assertIsNone(oldest_due(NOW))

    def test_words_are_encrypted_on_disk(self):
        history.add_reminder("Visit the clinic", NOW, "Room 12")
        conn = history.get_connection()
        try:
            row = conn.execute("SELECT message, details FROM reminders").fetchone()
        finally:
            conn.close()
        self.assertNotIn(b"clinic", bytes(row["message"]))
        self.assertNotIn(b"Room", bytes(row["details"]))

    def test_an_older_database_keeps_its_rows(self):
        history.add_task_log("open_app", "open notepad", "ok")
        conn = history.get_connection()
        conn.execute("DROP TABLE reminders")
        conn.commit()
        conn.close()
        history.add_reminder("Fees", NOW)
        self.assertEqual(history.get_recent_tasks(3)[0]["query"], "open notepad")
        self.assertEqual(oldest_due(NOW)["message"], "Fees")

    def test_typed_reminder_is_saved(self):
        when = datetime.now() + timedelta(minutes=10)
        self.assertIn("stretch", set_reminder(when, "stretch"))
        self.assertIsNone(oldest_due(datetime.now()))
        self.assertEqual(oldest_due(datetime.now() + timedelta(minutes=11))["message"], "stretch")

    def test_unclear_reminder_keeps_the_typed_text(self):
        app = MagicMock(snipping=False)
        text = "remind me at 5 to pay"
        main.AetherCoordinator.on_command_finished(
            app, {"status": "FAILED", "task_type": "set_reminder", "query": text, "response": "Is that 5 am or 5 pm?"})
        app.panel.input_field.setText.assert_called_with(text)


class ReminderTimeTests(unittest.TestCase):
    def labels(self, day, now=NOW):
        return [label for label, _ in reminder_times(day, now)]

    def test_only_future_times_are_offered(self):
        self.assertEqual(self.labels(date(2027, 2, 1)), ["1 day before, 9:00 am", "On the day, 9:00 am", "1 week before, 9:00 am"])
        self.assertEqual(self.labels(date(2027, 1, 8)), ["On the day, 9:00 am"])
        self.assertEqual(self.labels(NOW.date()), ["In 1 hour"])
        self.assertEqual(self.labels(date(2027, 1, 6)), [])

    def test_friendly_time(self):
        self.assertEqual(friendly_time(datetime(2027, 1, 7, 15, 45), NOW), "at 3:45 pm")
        self.assertEqual(friendly_time(datetime(2027, 1, 7, 10, 5), NOW), "at 10:05 am")
        self.assertEqual(friendly_time(datetime(2027, 1, 8, 9, 0), NOW), "tomorrow at 9:00 am")
        self.assertEqual(friendly_time(datetime(2027, 1, 14, 9, 0), NOW), "on Thu 14 Jan 2027 at 9:00 am")


class ReminderWindowTests(unittest.TestCase):
    def setUp(self):
        history.clear_all_data()
        self.app = MagicMock(reminder_window=None, snipping=False)
        self.app.on_reminder_answered = lambda: main.AetherCoordinator.on_reminder_answered(self.app)

    def check(self):
        main.AetherCoordinator.show_due_reminder(self.app)
        return self.app.reminder_window

    def test_done_forgets_it_and_the_next_one_follows(self):
        history.add_reminder("first", NOW - timedelta(days=9999))
        history.add_reminder("second", NOW - timedelta(days=9998))
        first = self.check()
        self.assertIs(self.check(), first)
        first.done_button.click()
        self.assertIsNone(self.app.reminder_window)
        self.check().done_button.click()
        self.assertIsNone(oldest_due(datetime.max))

    def test_closing_the_window_means_later_not_done(self):
        history.add_reminder("first", datetime.now() - timedelta(minutes=1))
        self.check().close()
        self.assertIsNone(oldest_due(datetime.now()))
        self.assertEqual(oldest_due(datetime.now() + timedelta(minutes=11))["message"], "first")

    def test_a_second_reminder_is_mentioned_while_the_first_is_open(self):
        history.add_reminder("first", datetime.now() - timedelta(minutes=2))
        window = self.check()
        self.assertTrue(window.waiting_note.isHidden())
        history.add_reminder("second", datetime.now() - timedelta(minutes=1))
        self.check()
        self.assertIn("1 more", window.waiting_note.text())

    def test_window_stays_and_says_so_if_the_answer_cannot_be_saved(self):
        history.add_reminder("first", datetime.now() - timedelta(minutes=1))
        window = self.check()
        with patch("ui.card.delete_reminder", side_effect=OSError("disk full")), \
                patch("ui.card.move_reminder", side_effect=OSError("disk full")):
            window.done_button.click()
            window.close()
        self.assertTrue(window.isVisible())
        history.add_reminder("second", datetime.now() - timedelta(minutes=1))
        self.check()
        self.assertIn("couldn't save", window.problem.text())
        self.assertFalse(window.problem.isHidden())
        window.done_button.click()
        self.assertFalse(window.isVisible())
        self.assertEqual(oldest_due(datetime.max)["message"], "second")

    def test_old_window_cannot_change_a_reminder_made_after_clearing(self):
        history.add_reminder("old", datetime.now() - timedelta(minutes=1))
        window = self.check()
        history.clear_all_data()
        history.add_reminder("new", datetime.now() - timedelta(minutes=1))
        window.done_button.click()
        self.assertEqual(oldest_due(datetime.now())["message"], "new")


if __name__ == "__main__":
    unittest.main()
