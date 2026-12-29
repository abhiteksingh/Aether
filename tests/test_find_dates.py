import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from datetime import date
from unittest.mock import MagicMock, patch

os.environ["USERPROFILE"] = tempfile.mkdtemp()
os.environ["PYTHON_DOTENV_DISABLED"] = "1"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import groq
import httpx

from brain.agent import AetherBrain
from tasks.find_dates import FIND_DATES_PROMPT, _places, check_dates, missed_dates, one_row_per_day, without_dates


def days_for(when):
    dates, _ = check_dates([{"what": "Exam", "quote": f"Exam: {when}", "when": when}], f"Exam: {when}")
    return dates[0]["days"]


class CheckDatesTests(unittest.TestCase):
    def test_a_range_copied_whole_gives_both_days(self):
        text = "Exams run 10\u201312 May 2027 in Hall B."
        dates, left_out = check_dates([{"what": "Exams", "quote": text, "when": "10\u201312 May 2027"}], text)
        self.assertEqual((dates[0]["days"], left_out, missed_dates(text, dates)), ([date(2027, 5, 10), date(2027, 5, 12)], 0, []))
        self.assertIn('copy the whole range as one date', FIND_DATES_PROMPT)

    def test_each_day_of_a_range_gets_its_own_reminder(self):
        def rows(when):
            text = f"Exams: {when}"
            return [(d["what"], d["days"]) for d in one_row_per_day(check_dates([{"what": "Exams", "quote": text, "when": when}], text)[0])]
        first, last = date(2027, 5, 10), date(2027, 5, 12)
        for when in ["10\u201312 May 2027", "10-12 May 2027", "May 10 to 12, 2027", "10 May 2027 to 12 May 2027"]:
            with self.subTest(when):
                self.assertEqual(rows(when), [("Exams (first day)", [first]), ("Exams (last day)", [last])])
        self.assertEqual(rows("10 and 12 May 2027"), [("Exams", [first]), ("Exams", [last])])
        self.assertEqual(rows("10 or 12 May 2027"), [("Exams", [first, last])])
        self.assertEqual(rows("03/04/2027"), [("Exams", [date(2027, 4, 3), date(2027, 3, 4)])])
        self.assertEqual(rows("10 May 2027"), [("Exams", [first])])
        self.assertEqual(rows("28 April to 3 May 2027"), [("Exams", [])])

    def test_the_whole_line_from_the_document_is_shown(self):
        def shown(text, quote, when="8 March 2027"):
            return check_dates([{"what": "Exam", "quote": quote, "when": when}], text)[0][0]["quote"]
        moved = "Dear all. The exam on 8 March 2027\nis cancelled. The new exam is on 12 March 2027."
        for quote in ("8 March 2027", "exam on 8 march 2027", "The exam on 8 March 2027 is cancelled."):
            self.assertEqual(shown(moved, quote), "The exam on 8 March 2027 is cancelled.")
        self.assertEqual(shown("Fees: 1 March 2027\nExam: 8 March 2027\nTrip: 9 May 2027", "8 March 2027"), "Exam: 8 March 2027")
        self.assertEqual(shown("Exam cancelled\n8 March 2027\nNew exam\n12 March 2027", "8 March 2027"),
                         "Exam cancelled\n8 March 2027\nNew exam")
        self.assertEqual(shown("Exam cancelled\n8 March 2027.\nNew exam", "8 March 2027"), "Exam cancelled\n8 March 2027.\nNew exam")
        self.assertEqual(shown("Fees are due on 8 March 2027. The exam is on 8 March 2027.", "8 March 2027"),
                         "Fees are due on 8 March 2027.\nThe exam is on 8 March 2027.")
        self.assertEqual(shown("Trip on 18 March 2027. Exam on 8 March 2027.", "8 March 2027"), "Exam on 8 March 2027.")
        self.assertEqual(shown("words " * 100 + "8 March 2027 " + "words " * 100, "words 8 March 2027"), "words 8 March 2027")

    def test_a_long_schedule_is_checked_quickly(self):
        lines = [f"Item {i} is on {i % 28 + 1} May 2027 in the main hall" for i in range(280)]
        found = [{"what": str(i), "quote": lines[i], "when": f"{i % 28 + 1} May 2027"} for i in range(30)]
        with patch("tasks.find_dates._places", side_effect=_places) as places:
            self.assertEqual(len(check_dates(found, "\n".join(lines))[0]), 30)
        self.assertLessEqual(places.call_count, 3 * 30)

    def test_clear_dates_have_one_day(self):
        for when in ["3 February 2027", "Feb 3rd, 2027", "3rd of Feb. 2027", "3 February, 2027 at 10:30 AM", "2027-02-03",
                     "Wed 3 Feb 2027, 5 pm", "3FEB2027"]:
            with self.subTest(when=when):
                self.assertEqual(days_for(when), [date(2027, 2, 3)])
        self.assertEqual(days_for("25/02/2027"), [date(2027, 2, 25)])
        self.assertEqual(days_for("25/02/27"), [date(2027, 2, 25)])
        self.assertEqual(days_for("05/05/2027"), [date(2027, 5, 5)])

    def test_unclear_dates_make_the_user_choose(self):
        for when, days in [
            ("03/02/2027", [date(2027, 2, 3), date(2027, 3, 2)]),
            ("3.2.27", [date(2027, 2, 3), date(2027, 3, 2)]),
            ("25/02/2027 or 8 March 2027", [date(2027, 2, 25), date(2027, 3, 8)]),
            ("8 March 2027 or 17 April 2027", [date(2027, 3, 8), date(2027, 4, 17)]),
            ("8 or 9 March 2027", [date(2027, 3, 8), date(2027, 3, 9)]),
            ("10-21 May 2027", [date(2027, 5, 10), date(2027, 5, 21)]),
            ("May 10 to 21, 2027", [date(2027, 5, 10), date(2027, 5, 21)]),
            ("13/02/2027 - 15/02/2027", [date(2027, 2, 13), date(2027, 2, 15)]),
        ]:
            with self.subTest(when=when):
                self.assertEqual(days_for(when), days)

    def test_unknown_dates_are_not_filled_in(self):
        for when in ["next Friday", "12 March", "31/02/2027", "February 30, 2027", "25/02/99", "28 April to 3 May 2027",
                     "Registration 10 March; exam 5 April 2027", "3, 5 and 7 May 2027"]:
            with self.subTest(when=when):
                self.assertEqual(days_for(when), [])

    def test_part_of_a_longer_date_is_left_out(self):
        for when, text in [("1 May 2027", "Due on 21 May 2027"), ("3/2/2027", "Due on 13/2/2027")]:
            for quote in (when, text):
                with self.subTest(when=when, quote=quote):
                    self.assertEqual(check_dates([{"quote": quote, "when": when, "date": "2027-05-01"}], text), ([], 1))

    def test_a_missed_date_is_shown_with_its_line(self):
        text = "The exam on 8 March 2027 is cancelled.\nThe new exam is on 12 March 2027 at 8:00 am."
        new = {"what": "New exam", "quote": "The new exam is on 12 March 2027", "when": "12 March 2027"}
        self.assertEqual(missed_dates(text, check_dates([new], text)[0]), ["The exam on 8 March 2027 is cancelled."])
        self.assertEqual(missed_dates("Hall open 1 May 2027 and 9 May 2027.", []), ["Hall open 1 May 2027 and 9 May 2027."])

    def test_dates_groq_missed_are_listed(self):
        text = "Fees 8 January 2027. Register by 3 March\n2027. Exam 03/04/2027. Leave 10-21 May 2027."
        fees = {"days": [date(2027, 1, 8)]}
        self.assertEqual(missed_dates("Install version 2.1.12", []), [])
        self.assertEqual(missed_dates(text, [fees]), ["Register by 3 March\n2027.", "Leave 10-21 May 2027.", "Exam 03/04/2027."])
        found = [fees, {"days": [date(2027, 3, 3)]}, {"days": [date(2027, 4, 3), date(2027, 3, 4)]},
                 {"days": [date(2027, 5, 10)]}, {"days": [date(2027, 5, 21)]}]
        self.assertEqual(missed_dates(text, found), [])

    def test_summary_never_states_a_date(self):
        for dated in ["Fees are due 1 May.", "Pay by February 30, 2027.", "The exam is on 03/02/2027.", "Due on the 8th of June!"]:
            with self.subTest(dated=dated):
                self.assertEqual(without_dates(f"This is a fee notice. {dated} Bring 2 photos."), "This is a fee notice. Bring 2 photos.")
        self.assertEqual(without_dates("You may bring 10 marks sheets."), "You may bring 10 marks sheets.")

    def test_dates_not_in_the_document_are_left_out(self):
        text = "Fees are due on 8\nJanuary 2027."
        real = {"what": "Fees", "quote": "Fees are due on 8 January 2027.", "when": "8 January 2027", "date": "2027-01-08"}
        made_up = {"what": "Party", "quote": "Party on 9 May 2027", "when": "9 May 2027", "date": "2027-05-09"}
        dates, left_out = check_dates([real, made_up, dict(real), {}], text)
        self.assertEqual([d["what"] for d in dates], ["Fees"])
        self.assertEqual(left_out, 2)


class ReadDocumentTests(unittest.TestCase):
    def read(self, reply):
        brain = AetherBrain()
        brain.groq_client = object()
        with patch.object(brain, "_ask_groq", side_effect=reply if isinstance(reply, Exception) else [reply, reply]):
            return brain.read_document("Fees are due on 8 January 2027.")

    def test_good_reply(self):
        result = self.read(json.dumps({"summary": "Pay the fees.", "dates": [
            {"what": "Fees", "quote": "Fees are due on 8 January 2027.", "when": "8 January 2027", "date": "2027-01-08"}]}))
        self.assertEqual((result["status"], result["summary"], result["dates"][0]["days"]),
                         ("SUCCESS", "Pay the fees.", [date(2027, 1, 8)]))

    def test_wrong_summary_is_dropped_and_missed_dates_are_named(self):
        result = self.read('{"summary": "Pay by 9 May 2027.", "dates": []}')
        self.assertNotIn("9 May", result["summary"])
        self.assertEqual(result["missed"], ["Fees are due on 8 January 2027."])

    def test_failures_are_never_shown_as_a_summary(self):
        for reply in [ConnectionError("offline"), "", "not json", "{}", '{"summary": "x", "dates": null}', '{"summary": "x", "dates": ["y"]}']:
            with self.subTest(reply=reply):
                result = self.read(reply)
                self.assertEqual(result["status"], "FAILED")
                self.assertNotIn("summary", result)

    def test_an_answer_that_was_cut_off_is_never_shown(self):
        def reply(words, reason):
            made = MagicMock(usage=None)
            made.choices[0].message.content, made.choices[0].finish_reason = words, reason
            return made
        cut, whole = reply("The fee is 2", "length"), reply("The fee is 200.", "stop")
        for replies, expected in [([cut, whole], (True, "The fee is 200.")), ([cut, cut], (False, "Sorry, I couldn't get an answer. Please try again in a minute."))]:
            brain = AetherBrain()
            brain.groq_client = MagicMock()
            brain.groq_client.chat.completions.create.side_effect = replies
            with patch("brain.agent.add_daily_cost"):
                self.assertEqual(brain.answer_about("The fee is 200.", "How much?"), expected)

    def test_a_bad_answer_is_asked_for_once_more(self):
        request = httpx.Request("POST", "https://example.com")
        rejected = groq.BadRequestError("private words", response=httpx.Response(400, request=request), body=None)
        busy = groq.RateLimitError("busy", response=httpx.Response(429, request=request), body=None)
        offline = groq.APIConnectionError(request=request)
        wrong_key = groq.AuthenticationError("bad key", response=httpx.Response(401, request=request), body=None)
        good = '{"summary": "Pay the fees.", "dates": []}'
        text = "Fees are due on 8 January 2027."
        brain = AetherBrain()
        brain.groq_client = object()

        def ask(use, *replies):
            printed = io.StringIO()
            with patch.object(brain, "_ask_groq", side_effect=replies) as groq_call, contextlib.redirect_stdout(printed):
                result = use()
            self.assertNotIn("private words", printed.getvalue())
            return result, groq_call.call_count

        def read():
            result = brain.read_document(text)
            return result["status"] == "SUCCESS", result.get("summary") or result["response"]

        def answer():
            return brain.answer_about(text, "When?")

        for use, bad, right in [(read, ["", "{}", '{"summary": null, "dates": []}', '{"summary": " ", "dates": []}',
                                          '{"summary": "x", "dates": {}}', '{"summary": "x", "dates": ""}', '{"summary": "x", "dates": ["y"]}', rejected], good), (answer, ["", rejected], "Pay the fees.")]:
            for first in bad:
                with self.subTest(use=use.__name__, first=first):
                    self.assertEqual(ask(use, first, right), ((True, "Pay the fees."), 2))
                    (worked, words), asked = ask(use, first, first, right)
                    self.assertEqual((worked, asked), (False, 2))
                    self.assertIn("try again", words)
                    self.assertNotIn("internet", words)
            for error, calls, expected in [(offline, 2, "internet"), (wrong_key, 1, "API key"), (busy, 1, "my limit")]:
                with self.subTest(use=use.__name__, error=error):
                    (worked, words), asked = ask(use, *[error] * calls)
                    self.assertEqual((worked, asked), (False, calls))
                    self.assertIn(expected, words)


if __name__ == "__main__":
    unittest.main()
