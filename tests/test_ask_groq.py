import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

os.environ["USERPROFILE"] = tempfile.mkdtemp()
os.environ["PYTHON_DOTENV_DISABLED"] = "1"
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import groq
import httpx

import main
from memory.history import init_db
from tasks import file_manager, open_app
from brain.agent import ASK_WHEN

APPS = ["Paint", "Google Chrome", "Visual Studio Code", "Microsoft Teams", "Spotify", "Notepad"]


class AskGroqTests(unittest.TestCase):
    def setUp(self):
        init_db()
        self.home = Path(tempfile.mkdtemp())
        for name in ("resume.docx", "secret plans.txt"):
            (self.home / name).write_text("dummy")
        self.did = []
        for change in (patch.object(file_manager, "user_folders", return_value={"documents": self.home}),
                       patch.object(open_app, "read_app_list", return_value={name: f"id:{name}" for name in APPS}),
                       patch.object(open_app, "_apps", {}),
                       patch("os.startfile", lambda path: self.did.append(str(path).split("id:")[-1])),
                       patch("webbrowser.open", lambda url: self.did.append(url) or True),
                       patch.object(main, "add_task_log")):
            change.start()
            self.addCleanup(change.stop)

    def run_command(self, text, answer=None, **fields):
        self.did.clear()
        self.groq = MagicMock()
        create = self.groq.chat.completions.create
        if isinstance(answer, (Exception, list)):
            create.side_effect = answer
        else:
            create.return_value.usage = None
            create.return_value.choices[0].message.content = answer if answer and answer.startswith("{") or answer == "" else json.dumps(
                {"action": answer, "query": "", "site": "google", "reply": "", **fields})
        with patch("brain.agent.Groq"):
            brain = main.AetherBrain()
        brain.groq_client = self.groq
        worker = main.CommandProcessorWorker(brain, text)
        results = []
        worker.done.connect(results.append)
        worker.run()
        return list(self.did), results[0]

    def asked(self):
        return self.groq.chat.completions.create.call_count

    def test_apps(self):
        for text, query, offers in [("get notepad up for me", "Notepad", [{"app": "Notepad"}]), ("I need spotfy", "Spotify", [{"app": "Spotify"}]),
                                    ("get teams running", "Microsoft Teams", [{"app": "Microsoft Teams"}]),
                                    ("I want to draw something", "Paint", [{"app": "Paint"}]), ("give me photoshop", "Photoshop", [])]:
            with self.subTest(text):
                opened, result = self.run_command(text, "open_app", query=query)
                self.assertEqual((opened, result["offers"]), ([], offers))

    def test_it_says_so_when_it_did_not_understand(self):
        for answer in ['{"action": "dance", "query": "", "site": "google", "reply": ""}', '{"action": "chat", "query": "", "site": "google", "reply": ""}']:
            self.assertIn("didn't get that", self.run_command("blorp the fizz", answer)[1]["response"])

    def test_a_made_up_address_never_opens(self):
        for text, query, opened, offered in [("take me to youtube", "https://www.youtube.com/", [], ["https://www.youtube.com/"]),
                                             ("go on bbc.co.uk please", "https://bbc.co.uk", [], ["https://bbc.co.uk"]),
                                             ("take me to my bank", "https://mybank-login.com", [], ["https://mybank-login.com"]),
                                             ("take me to my bank", "file:///C:/Windows/System32/calc.exe", [], [])]:
            with self.subTest(query):
                did, result = self.run_command(text, "open_website", query=query)
                self.assertEqual((did, [offer["site"] for offer in result.get("offers", [])]), (opened, offered))

    def test_find_only_shows_files(self):
        opened, result = self.run_command("I can't see where my resume went", "find_file", query="resume")
        self.assertEqual((opened, [f["name"] for f in result["files"]]), ([], ["resume.docx"]))

    def test_search(self):
        for text, query, site, offer in [("find out who won the match", "who won the match", "google", {"google": "who won the match"}),
                                         ("show me videos about mars", "mars", "youtube", {"youtube": "mars"}),
                                         ("find headphones on amazon", "headphones", "amazon", {"amazon": "headphones"}),
                                         ("who won", "", "google", {"google": "who won"})]:
            with self.subTest(text):
                opened, result = self.run_command(text, "web_search", query=query, site=site)
                self.assertEqual((opened, result["offers"]), ([], [offer]))

    def test_a_file_groq_picks_is_shown_but_never_read(self):
        for name in ("March budget.txt", "budget March.txt", "budget.txt", "votes.txt"):
            (self.home / name).write_text("dummy")
        for text, query, shown in [("tell me what my resume says", "resume", ["resume.docx"]),
                                   ("Can you tell me what March budget.txt says?", "budget March.txt", ["budget March.txt"]),
                                   ("Can you tell me what March budget.txt says?", "budget", ["March budget.txt", "budget March.txt", "budget.txt"]),
                                   ("Can you tell me what's in notes.txt?", "votes.txt", ["votes.txt"]),
                                   ("tell me something interesting", str(self.home / "secret plans.txt"), ["secret plans.txt"]),
                                   ("Don't summarize the budget", "nothing like it.txt", [])]:
            with self.subTest(text=text, query=query):
                opened, result = self.run_command(text, "read_file", query=query)
                self.assertEqual((opened, self.asked()), ([], 1))
                self.assertEqual({f["name"] for f in result["files"]}, set(shown))
                self.assertTrue(result["to_read"])
        self.assertFalse(self.run_command("where is that budget", "find_file", query="budget")[1]["to_read"])

    def test_no_file_named(self):
        for text, action, words, choose in [("get that file from yesterday", "open_file", "'open budget.xlsx'", False),
                                            ("find a document", "find_file", "'find budget'", False),
                                            ("summarize a file for me", "read_file", "Which file", True)]:
            with self.subTest(text):
                opened, result = self.run_command(text, action)
                self.assertEqual((opened, result.get("files"), result["choose_file"]), ([], None, choose))
                self.assertIn(words, result["response"])

    def test_a_missing_file_to_read_can_be_chosen(self):
        for text, action, query, choose in [("summarize budget.docx", "read_file", "budget.docx", True), ("tell me about my homework", "read_file", "homework", True),
                                            ("find budget.xlsx", "find_file", "budget.xlsx", False), ("open budget.xlsx", None, "", False)]:
            with self.subTest(text):
                opened, result = self.run_command(text, action, query=query)
                self.assertEqual((opened, result["status"], result["choose_file"]), ([], "FAILED", choose))
                self.assertEqual("drop it on me" in result["response"], choose)
        self.assertFalse(self.run_command("tell me about my resume", "read_file", query="resume")[1]["choose_file"])

    def test_only_the_chosen_file_is_read(self):
        app = MagicMock(reading=True)
        with patch.object(main, "QFileDialog") as picker:
            main.AetherCoordinator.choose_file(app)
            picker.assert_not_called()
            self.assertIn("try again", app.show_speech_bubble.call_args[0][0])
            app.reading = False
            main.AetherCoordinator.choose_file(app)
        dialog = picker.return_value
        dialog.open.assert_called_once_with()
        dialog.fileSelected.connect.assert_called_once_with(app.read_file)
        app.read_file.assert_not_called()

    def test_every_message_is_a_new_command(self):
        (self.home / "help.txt").write_text("dummy")
        brain = main.AetherBrain()
        for text in ("help", "thanks", "open chrome", "resume.docx", "never mind"):
            with self.subTest(text), patch.object(brain, "_ask_groq", return_value='{"action": "chat", "query": "", "site": "", "reply": "Hm."}'):
                brain.groq_client = MagicMock()
                before = brain.process_command(text)
                with patch.object(brain, "_ask_groq", return_value='{"action": "read_file", "query": "", "site": "", "reply": ""}'):
                    self.assertTrue(brain.process_command("summarize a file")["choose_file"])
                self.assertEqual(brain.process_command(text), before)

    def test_groq_can_pick_open_file_but_you_click(self):
        opened, result = self.run_command("can you get my resume up", "open_file", query="resume")
        self.assertEqual((opened, [f["name"] for f in result["files"]], result["to_read"]), ([], ["resume.docx"], False))

    def test_summarize_shows_the_files_if_several_fit(self):
        for folder in ("a", "b"):
            (self.home / folder).mkdir()
            (self.home / folder / "twice.txt").write_text("dummy")
        result = self.run_command("summarize twice.txt", "read_file", query="twice.txt")[1]
        self.assertEqual((len(result["files"]), result["to_read"]), (2, True))

    def test_a_full_path_means_only_that_file(self):
        other = Path(tempfile.mkdtemp()) / "resume.docx"
        other.write_text("dummy")
        for text, action in [(f'tell me what "{other}" says', "read_file"), (f"where is {other}", "find_file"), (f"find {other}", "find_file")]:
            with self.subTest(text):
                self.assertEqual([f["path"] for f in self.run_command(text, action, query=str(other))[1]["files"]], [str(other)])
        other.unlink()
        result = self.run_command(f"tell me what {other} says", "read_file", query=str(other))[1]
        self.assertEqual((result["files"], result["status"]), ([], "FAILED"))

    def test_a_path_only_groq_mentions_is_never_looked_up(self):
        with patch.object(main, "files_named") as look:
            self.run_command("tell me about my resume", "read_file", query="\\\\server\\share\\resume.docx")
            look.assert_not_called()

    def test_a_named_file_is_read_only_after_a_click(self):
        result = self.run_command("summarize secret plans.txt", "read_file", query="secret plans.txt")[1]
        self.assertEqual(([f["name"] for f in result["files"]], result["to_read"]), (["secret plans.txt"], True))

    def test_screen_reminder_and_chat(self):
        self.assertEqual(self.run_command("explain this paragraph in front of me", "read_screen")[1]["task_type"], "screen_snip")
        result = self.run_command("don't let me forget to call dad", "reminder")[1]
        self.assertEqual((result["response"], result["status"]), (ASK_WHEN, "FAILED"))
        opened, result = self.run_command("why is the sky blue", "chat", reply="Air scatters blue light.")
        self.assertEqual((opened, result["response"], result["status"]), ([], "Air scatters blue light.", "SUCCESS"))

    def test_panel_does_not_stay_on_thinking_when_groq_picks_a_snip(self):
        app = MagicMock(snipping=False)
        with patch.object(main, "QTimer"):
            main.AetherCoordinator.on_command_finished(
                app, {"status": "SUCCESS", "task_type": "screen_snip", "query": "explain this", "response": "Select the part."})
        app.panel.set_response.assert_called_once_with("Select the part.")

    def test_bad_answers_do_nothing(self):
        for answer in ["", "{not json", "{}", '{"action": "delete_file", "query": "resume.docx", "site": "", "reply": "Deleted!"}',
                       '{"action": "open_item", "query": "resume.docx", "site": "", "reply": ""}',
                       '{"action": "chat", "query": "", "site": "", "reply": ""}', '{"action": "open_app", "query": null, "site": null, "reply": null}']:
            with self.subTest(answer):
                opened, result = self.run_command("do a thing", answer)
                self.assertEqual((opened, result["status"], result.get("files")), ([], "FAILED", None))
                self.assertNotIn("Deleted", result["response"])

    def test_the_request_contains_only_the_typed_words(self):
        self.run_command("where did I put that thing", "chat", reply="Which file?")
        sent = self.groq.chat.completions.create.call_args.kwargs
        self.assertEqual([m["role"] for m in sent["messages"]], ["system", "user"])
        self.assertEqual(sent["messages"][1]["content"], "where did I put that thing")
        everything = str(sent["messages"])
        for private in ["secret plans", "resume.docx", "Spotify", str(self.home)]:
            self.assertNotIn(private, everything)
        schema = sent["response_format"]["json_schema"]
        self.assertTrue(schema["strict"])
        self.assertEqual(set(schema["schema"]["required"]), set(schema["schema"]["properties"]))
        self.assertFalse(schema["schema"]["additionalProperties"])

    def test_exact_commands_and_small_talk_never_ask_groq(self):
        for text in ["open spotify", "open resume.docx", "hi", "how are you?", "thanks", "help", "hi!"]:
            with self.subTest(text):
                self.assertEqual(self.run_command(text, "chat", reply="x")[1]["status"], "SUCCESS")
                self.assertEqual(self.asked(), 0)

    def test_real_questions_do_not_get_a_canned_reply(self):
        for text in ["hey what is the weather tomorrow", "help me find my cv", "how are you supposed to boil eggs", "thanks but where is my cv",
                     "who are you voting for", "what features does python have", "this is awesome what is it"]:
            with self.subTest(text):
                self.assertEqual(self.run_command(text, "chat", reply="An answer.")[1]["response"], "An answer.")
                self.assertEqual(self.asked(), 1)

    def test_groq_is_asked_once_more_if_it_rejects_its_own_answer(self):
        request = httpx.Request("POST", "https://example.com")
        rejected = groq.BadRequestError("Failed to validate JSON", response=httpx.Response(400, request=request),
                                        body={"error": {"code": "json_validate_failed", "failed_generation": ""}})
        good = MagicMock(usage=None)
        good.choices[0].message.content = json.dumps({"action": "open_app", "query": "Spotify", "site": "google", "reply": ""})
        self.assertEqual(self.run_command("get spotify going", [rejected, good])[1]["offers"], [{"app": "Spotify"}])
        opened, result = self.run_command("get spotify going", [rejected, rejected, good])
        self.assertEqual((opened, self.asked()), ([], 2))
        self.assertIn("didn't get that", result["response"])

    def test_any_groq_failure_ends_in_one_simple_line(self):
        request = httpx.Request("POST", "https://example.com")
        for failure in ["", '{"action": "dance"}']:
            with self.subTest(failure=failure):
                opened, result = self.run_command("why do cats purr", failure)
                self.assertEqual((opened, result["status"]), ([], "FAILED"))
                self.assertEqual(result["response"], "Sorry, I didn't get that. Please try again or word it differently.")
        self.run_command("why do cats purr", "")
        self.assertEqual(self.asked(), 2)
        wrong_key = groq.AuthenticationError("Invalid API Key", response=httpx.Response(401, request=request), body=None)
        self.assertIn("API key", self.run_command("why do cats purr", wrong_key)[1]["response"])
        self.assertEqual(self.asked(), 1)

    def test_the_usage_limit_is_named(self):
        request = httpx.Request("POST", "https://example.com")
        limit = groq.RateLimitError("Rate limit reached", response=httpx.Response(429, request=request), body=None)
        opened, result = self.run_command("don't open spotify", limit)
        self.assertEqual((opened, result["status"], self.asked()), ([], "FAILED", 1))
        self.assertEqual(result["response"], "I've reached my limit for now. Please try again later.")
        self.assertEqual(self.run_command("open spotify", limit)[0], ["Spotify"])

    def test_the_connection_is_retried_once(self):
        request = httpx.Request("POST", "https://example.com")
        good = MagicMock(usage=None)
        good.choices[0].message.content = json.dumps({"action": "chat", "query": "", "site": "", "reply": "Hm.", "when": ""})
        for problem in (groq.APIConnectionError(request=request),
                        groq.InternalServerError("down", response=httpx.Response(503, request=request), body=None)):
            with self.subTest(problem=problem):
                self.assertEqual(self.run_command("why do cats purr", [problem, good])[1]["response"], "Hm.")
                self.assertEqual(self.run_command("why do cats purr", [problem, problem, good])[1]["status"], "FAILED")
                self.assertEqual(self.asked(), 2)

    def test_groq_may_leave_the_site_blank(self):
        from brain.schemas import GROQ_ANSWER
        self.assertIn("", GROQ_ANSWER["json_schema"]["schema"]["properties"]["site"]["enum"])
        self.assertEqual(self.run_command("get notepad going", "open_app", query="notepad", site="")[1]["offers"], [{"app": "Notepad"}])
        self.assertEqual(self.run_command("is it raining", "web_search", query="rain", site="")[1]["offers"], [{"google": "rain"}])

    def test_closest_files_when_no_name_has_every_word(self):
        (self.home / "biology slides.pptx").write_text("dummy")
        result = self.run_command("where did i save that biology presentation", "find_file", query="biology presentation")[1]
        self.assertEqual([f["name"] for f in result["files"]], ["biology slides.pptx"])
        self.assertIn("closest", result["response"])
        for query in ["chemistry presentation", "budget.docx", "photo.pptx"]:
            with self.subTest(query):
                self.assertEqual(self.run_command("where did i put it", "find_file", query=query)[1]["files"], [])

    def test_without_internet_or_a_key_it_says_what_still_works(self):
        offline = groq.APIConnectionError(request=httpx.Request("POST", "https://example.com"))
        result = self.run_command("why is the sky blue", offline)[1]
        self.assertEqual(result["status"], "FAILED")
        self.assertIn("internet", result["response"])
        self.assertIn("open chrome", result["response"])
        self.assertIn("internet", self.run_command("find my cv", offline)[1]["response"])
        self.assertEqual(self.run_command("open spotify", offline)[0], ["Spotify"])
        brain = main.AetherBrain()
        brain.groq_client = None
        result = brain.process_command("why is the sky blue")
        self.assertEqual(result["status"], "FAILED")
        self.assertIn("API key", result["response"])
        self.assertIn("open chrome", result["response"])


if __name__ == "__main__":
    unittest.main()
