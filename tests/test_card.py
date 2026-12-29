import os
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest.mock import MagicMock, patch

os.environ["USERPROFILE"] = tempfile.mkdtemp()
os.environ["PYTHON_DOTENV_DISABLED"] = "1"
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PyQt5.QtCore import QDate, Qt
from PyQt5.QtWidgets import QApplication, QLabel

import main
from memory import history
from ui.card import DateRow, ResultCard

qt_app = QApplication.instance() or QApplication([])
SOON = date.today() + timedelta(days=30)


def row(*days):
    return DateRow({"what": "Fees", "quote": "Fees are due", "when": "03/02", "days": list(days)}, "fees.pdf")


def saved():
    return next(iter(history.get_due_reminders(datetime.max)), None)


def card(**changes):
    return ResultCard({"title": "fees.pdf", "summary": "Pay.", "dates": [], "left_out": 0, "missed": [], "cut_short": False, **changes})


class PictureTests(unittest.TestCase):
    def test_dates_from_a_picture_come_with_a_warning(self):
        date_found = {"what": "Fees", "quote": "Fees are due", "when": "soon", "days": [SOON]}
        brain = MagicMock()
        for title, task, dates, warned in [("Your snip", "screen_snip", [date_found], True), ("notice.PNG", "summarize_file", [date_found], True),
                                           ("notice.pdf", "summarize_file", [date_found], False), ("Your snip", "screen_snip", [], False)]:
            with self.subTest(title=title, dates=len(dates)):
                brain.read_document.return_value = {"status": "SUCCESS", "summary": "Pay.", "dates": dates, "left_out": 0, "missed": []}
                shown = ResultCard(main.summarize_text(brain, title, "text", task))
                self.addCleanup(shown.close)
                self.assertEqual(any("wrong" in label.text() for label in shown.findChildren(QLabel)), warned)


class DateRowTests(unittest.TestCase):
    def setUp(self):
        history.clear_all_data()

    def test_clear_date_saves_and_undoes(self):
        r = row(SOON)
        self.assertIsNone(saved())
        r.button.click()
        reminder = saved()
        self.assertEqual((reminder["message"], reminder["due_at"].date()), ("Fees", SOON - timedelta(days=1)))
        self.assertIn("fees.pdf", reminder["details"])
        r.button.click()
        self.assertIsNone(saved())
        self.assertEqual(r.button.text(), "Remind me")

    def test_undo_on_an_old_card_keeps_a_reminder_made_after_clearing(self):
        r = row(SOON)
        r.button.click()
        history.clear_all_data()
        history.add_reminder("new", datetime.now())
        r.button.click()
        self.assertEqual(saved()["message"], "new")

    def test_two_way_date_needs_a_choice(self):
        other = SOON + timedelta(days=27)
        r = row(SOON, other)
        self.assertFalse(r.button.isEnabled())
        r.day_choice.setCurrentIndex(2)
        r.button.click()
        self.assertEqual(saved()["due_at"].date(), other - timedelta(days=1))
        r.button.click()
        r.day_choice.setCurrentIndex(0)
        self.assertFalse(r.button.isEnabled())

    def test_unknown_date_needs_a_picked_day(self):
        r = row()
        self.assertFalse(r.button.isEnabled())
        r.day_picker.setDate(QDate(SOON.year, SOON.month, SOON.day))
        r.button.click()
        self.assertEqual(saved()["due_at"].date(), SOON - timedelta(days=1))

    def test_past_date_cannot_be_saved(self):
        r = row(date.today() - timedelta(days=2))
        self.assertFalse(r.button.isEnabled())
        self.assertIn("already passed", r.day_label.text())

    def test_failed_save_is_not_shown_as_saved(self):
        r = row(SOON)
        with patch("ui.card.add_reminder", side_effect=OSError("disk full")):
            r.button.click()
        self.assertEqual(r.button.text(), "Remind me")
        self.assertIn("couldn't save", r.day_label.text())


class ResultCardTests(unittest.TestCase):
    def text(self, c):
        return "\n".join(label.text() for label in c.findChildren(QLabel))

    def test_notes_tell_the_user_what_may_be_missing(self):
        self.assertIn("didn't find any dates", self.text(card()))
        self.assertIn("left out", self.text(card(left_out=1)))
        self.assertIn("3 March 2027", self.text(card(missed=["3 March 2027"])))
        many = self.text(card(missed=[f"{day} March 2027" for day in range(1, 11)]))
        self.assertIn("8 March 2027\nand 2 more", many)
        self.assertIn("only read the first part", self.text(card(cut_short=True)))

    def test_document_words_are_never_treated_as_html(self):
        c = card(summary="<img src='http://example.com/x.png'>")
        self.assertTrue(all(label.textFormat() == Qt.PlainText for label in c.findChildren(QLabel)))

    def test_one_question_at_a_time(self):
        c, asked = card(), []
        c.asked.connect(asked.append)
        c.question.setText("How much?")
        c.on_ask()
        c.on_ask()
        self.assertEqual(asked, ["How much?"])
        c.show_answer("4,500")
        self.assertEqual(c.answer.text(), "4,500")
        self.assertTrue(c.ask_button.isEnabled())


class ReadWorkerTests(unittest.TestCase):
    def read(self, text, reply=None):
        path = Path(tempfile.mkdtemp()) / "notes.txt"
        path.write_text(text)
        brain, results = MagicMock(), []
        brain.read_document.return_value = reply or {"status": "SUCCESS", "summary": "s", "dates": [], "left_out": 0, "missed": []}
        worker = main.ReadWorker(brain, str(path), False)
        worker.done.connect(results.append)
        worker.run()
        return brain, results[0]

    def test_long_files_say_they_were_cut_short(self):
        self.assertFalse(self.read("x" * main.READ_LIMIT)[1]["cut_short"])
        brain, result = self.read("x" * (main.READ_LIMIT + 1))
        self.assertTrue(result["cut_short"])
        self.assertEqual(len(brain.read_document.call_args[0][0]), main.READ_LIMIT)

    def test_failure_opens_no_card(self):
        result = self.read("hello", {"status": "FAILED", "response": "No internet"})[1]
        app = MagicMock(card=None)
        main.AetherCoordinator.on_read(app, result)
        self.assertIsNone(app.card)
        app.panel.show_problem.assert_called_with("No internet")


class AskWorkerTests(unittest.TestCase):
    def test_a_crash_becomes_an_answer(self):
        brain, answers = MagicMock(), []
        brain.answer_about.side_effect = OSError("database is locked")
        worker = main.AskWorker(brain, "text", "question")
        worker.done.connect(lambda *answer: answers.append(answer))
        worker.run()
        self.assertIn("ask again", answers[0][0])
        self.assertFalse(answers[0][1])


if __name__ == "__main__":
    unittest.main()
