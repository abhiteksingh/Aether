import json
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

import groq
import httpx
from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QApplication

import main
from brain import agent
from memory import history
from tasks.reminder import exact_time
from ui.panel import AetherPanel
from utils import config

qt_app = QApplication.instance() or QApplication([])


def soon(minutes=60):
    return (datetime.now() + timedelta(minutes=minutes)).replace(second=0, microsecond=0)


def saved():
    return [(r["message"], r["due_at"]) for r in history.get_upcoming_reminders(datetime.now())]


class TypedReminderTests(unittest.TestCase):
    def setUp(self):
        history.clear_all_data()
        self.panel = AetherPanel()
        self.addCleanup(self.panel.close)

    def run_command(self, text, when, query="call mom", reply=""):
        brain = main.AetherBrain()
        brain.groq_client = self.groq = MagicMock()
        answer = self.groq.chat.completions.create.return_value
        answer.usage = None
        answer.choices[0].message.content = json.dumps({"action": "reminder", "query": query, "site": "", "reply": reply, "when": when})
        worker, results = main.CommandProcessorWorker(brain, text), []
        worker.done.connect(results.append)
        worker.run()
        return results[0]

    def show(self, result):
        app = MagicMock(panel=self.panel, snipping=False, reading=False)
        with patch.object(main, "QTimer"):
            app.show_outcome = main.AetherCoordinator.show_outcome.__get__(app)
            main.AetherCoordinator.on_command_finished(app, result)
        return app

    def offer(self, when, message="call mom"):
        self.panel.show_reminder({"when": when, "message": message})
        return self.panel.answer_rows[0]

    def test_any_wording_is_passed_on_whole(self):
        for text in ["remind me in a couple of hours to call mom", "Hey Aether, please remind me to call mom!", "remind me tomorrow at 5 pm to call mom",
                     "nudge me about calling mom tomorrow evening", "timer 10 minutes"]:
            with self.subTest(text):
                when = soon()
                self.assertEqual(self.run_command(text, when.isoformat(timespec="minutes"))["reminder"], {"when": when, "message": "call mom"})
                sent = self.groq.chat.completions.create.call_args.kwargs
                self.assertEqual(sent["messages"][1]["content"], text)
                self.assertIn("when", sent["response_format"]["json_schema"]["schema"]["required"])

    def test_nothing_is_saved_until_the_click(self):
        when = soon()
        app = self.show(self.run_command("remind me in an hour to call mom", when.isoformat(timespec="minutes")))
        self.assertEqual(saved(), [])
        app.widget.tray_icon.showMessage.assert_not_called()
        row = self.panel.answer_rows[0]
        self.assertEqual((row.title.text(), row.detail.text(), row.button.text()), ("call mom", exact_time(when), "Save"))
        row.button.click()
        self.assertEqual(saved(), [("call mom", when)])
        self.assertEqual(self.panel.answer_rows, [])
        self.assertIn("call mom", self.panel.response_label.text())
        self.assertEqual([r.title.text() for r in self.panel.reminder_rows], ["call mom"])

    def test_a_time_that_cannot_be_used_is_asked_for(self):
        past = (datetime.now() - timedelta(days=1)).isoformat(timespec="minutes")
        for when in ["", None, 5, past, datetime.now().isoformat(timespec="minutes"), "tomorrow", "2027-02-30T09:00", "2027-01-05", "2027-01-05T09:00Z", "2027-01-05T25:00"]:
            with self.subTest(when=when):
                result = self.run_command("remind me to call mom", when, reply="Okay, I'll remind you!")
                self.assertEqual((result["status"], result["response"]), ("FAILED", agent.ASK_WHEN))
                app = self.show(result)
                self.assertEqual((self.panel.answer_rows, saved()), ([], []))
                self.assertEqual(self.panel.input_field.text(), "remind me to call mom")
                app.widget.change_state.assert_called_once_with("error")

    def test_a_timer_without_a_message(self):
        self.assertEqual(self.run_command("timer 10 minutes", soon().isoformat(timespec="minutes"), query="")["reminder"]["message"], "Time's up!")

    def test_a_row_left_open_too_long_saves_nothing(self):
        self.offer(datetime.now() - timedelta(seconds=1)).button.click()
        self.assertEqual((history.get_due_reminders(datetime.now()), saved()), ([], []))
        self.assertIn("passed", self.panel.response_label.text())

    def test_a_failed_save_can_be_tried_again(self):
        row = self.offer(soon())
        with patch("tasks.reminder.add_reminder", side_effect=OSError("disk full")):
            row.button.click()
        self.assertIn("couldn't save", self.panel.response_label.text())
        self.panel.answer_rows[0].button.click()
        self.assertEqual(saved(), [("call mom", soon())])

    def test_other_problems_keep_an_unsaved_reminder(self):
        history.add_reminder("rent", soon(120))
        self.panel.reload_reminders()
        self.offer(soon())
        with patch("ui.panel.cancel_reminder", side_effect=OSError("disk full")):
            self.panel.reminder_rows[0].button.click()
        self.assertIn("couldn't cancel", self.panel.response_label.text())
        app = MagicMock(panel=self.panel)
        main.AetherCoordinator.on_read(app, {"status": "FAILED", "response": "I can't read that file."})
        self.assertEqual(self.panel.response_label.text(), "I can't read that file.")
        self.panel.answer_rows[0].button.click()
        self.assertIn(("call mom", soon()), saved())

    def test_groq_is_told_the_time_zone(self):
        self.run_command("remind me tomorrow at 5 pm UTC to join the call", "")
        prompt = self.groq.chat.completions.create.call_args.kwargs["messages"][0]["content"]
        offset = f"{datetime.now().astimezone():%z}"
        self.assertTrue(prompt.endswith(f"in the user's time zone, UTC{offset[:3]}:{offset[3:5]}. Give when in that time zone."), prompt[-120:])

    def test_the_next_command_removes_an_unsaved_reminder(self):
        self.offer(soon())
        self.panel.set_status("thinking")
        self.assertEqual(self.panel.answer_rows, [])

    def test_the_whole_message_is_shown_as_plain_text(self):
        message = "<b>call</b> the bank about the loan papers and ask them when the branch opens on Saturday"
        row = self.offer(soon(), message)
        self.assertEqual((row.title.text(), row.title.textFormat(), row.title.wordWrap()), (message, Qt.PlainText, True))

    def test_the_day_is_always_written_out(self):
        now = datetime(2026, 12, 28, 11, 0)
        for when, shown in [(datetime(2026, 12, 28, 13, 0), "Today, Mon 28 Dec 2026, 1:00 pm"), (datetime(2026, 12, 29, 8, 0), "Tomorrow, Tue 29 Dec 2026, 8:00 am"),
                            (datetime(2027, 1, 13, 0, 30), "Wed 13 Jan 2027, 12:30 am"), (datetime(2027, 1, 13, 10, 5), "Wed 13 Jan 2027, 10:05 am")]:
            with self.subTest(shown):
                self.assertEqual(exact_time(when, now), shown)

    def test_a_short_timer_is_never_early(self):
        for now, told in [(datetime(2026, 12, 28, 11, 0, 50), "11:01 AM"), (datetime(2026, 12, 28, 11, 0, 0), "11:00 AM"),
                          (datetime(2026, 12, 28, 23, 59, 30), "Monday 28 December 2026, 11:59 PM")]:
            with self.subTest(now=now), patch.object(agent, "datetime", wraps=datetime) as clock:
                clock.now.return_value = now
                self.assertIn(told, main.AetherBrain().get_system_prompt())

    def test_commands_use_the_bigger_model_and_its_price(self):
        self.run_command("remind me", "")
        sent = self.groq.chat.completions.create.call_args.kwargs
        self.assertEqual((sent["model"], sent["reasoning_effort"]), (config.GROQ_COMMAND_MODEL, "medium"))
        self.assertNotEqual(config.GROQ_COMMAND_MODEL, config.GROQ_TEXT_MODEL)
        self.assertGreater(config.GROQ_PRICES[config.GROQ_COMMAND_MODEL], config.GROQ_PRICES[config.GROQ_TEXT_MODEL])

    def test_without_groq_it_says_so_and_keeps_the_text(self):
        brain = main.AetherBrain()
        brain.groq_client = MagicMock()
        brain.groq_client.chat.completions.create.side_effect = groq.APIConnectionError(request=httpx.Request("POST", "https://example.com"))
        worker, results = main.CommandProcessorWorker(brain, "remind me at 5 pm to pay"), []
        worker.done.connect(results.append)
        worker.run()
        self.assertEqual(results[0]["status"], "FAILED")
        self.assertIn("internet", results[0]["response"])
        self.show(results[0])
        self.assertEqual(self.panel.input_field.text(), "remind me at 5 pm to pay")


if __name__ == "__main__":
    unittest.main()
