import html
import json
import os
import re
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

os.environ["USERPROFILE"] = tempfile.mkdtemp()
os.environ["PYTHON_DOTENV_DISABLED"] = "1"
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PyQt5.QtWidgets import QApplication

import main
from memory.history import init_db
from tasks import file_manager, open_app
from ui.panel import AetherPanel

qt_app = QApplication.instance() or QApplication([])

APPS = ["Word", "WordPad", "Spotify", "Google Chrome", "Calculator", "Visual Studio Code", "Microsoft Teams", "Microsoft Edge",
        "Git CMD", "Git Bash", "Paint", "Paint.NET", "Notepad", "Uninstall Spotify"]
FILES = ["Documents/report.pdf", "Documents/setup_tool.exe", "Documents/budget.xlsx", "Downloads/budget.xlsx", "Documents/example.ai notes.txt"]


class BasicsTests(unittest.TestCase):
    def setUp(self):
        init_db()
        self.home = Path(tempfile.mkdtemp())
        for name in FILES:
            (self.home / name).parent.mkdir(parents=True, exist_ok=True)
            (self.home / name).write_text("dummy")
        self.did = []
        for change in (patch.object(file_manager, "user_folders", return_value={n: self.home / n.title() for n in ("documents", "downloads")}),
                       patch.object(open_app, "read_app_list", return_value={name: f"id:{name}" for name in APPS}),
                       patch.object(open_app, "_apps", {}),
                       patch("os.startfile", lambda path: self.did.append(self.short(str(path)))),
                       patch("webbrowser.open", lambda url: self.did.append(url) or True),
                       patch.object(main, "add_task_log")):
            change.start()
            self.addCleanup(change.stop)
        self.panel = AetherPanel()
        self.addCleanup(self.panel.close)

    def short(self, path):
        return path.split("id:")[1] if "id:" in path else Path(path).relative_to(self.home).as_posix()

    def run_command(self, text, action="chat", query="", reply="From Groq."):
        self.did.clear()
        with patch("brain.agent.Groq"):
            brain = main.AetherBrain()
        brain.groq_client = self.groq = MagicMock()
        answer = self.groq.chat.completions.create.return_value
        answer.usage = None
        answer.choices[0].message.content = json.dumps({"action": action, "query": query, "site": "", "reply": reply, "when": ""})
        worker, results = main.CommandProcessorWorker(brain, text), []
        worker.done.connect(results.append)
        worker.run()
        with patch.object(main, "QTimer"):
            self.app = MagicMock(panel=self.panel, snipping=False)
            main.AetherCoordinator.on_command_finished(self.app, results[0])
        return list(self.did), [self.full_name(row) for row in self.panel.answer_rows], results[0]

    def full_name(self, row):
        name = html.unescape(re.sub(r"<.*?>", "", row.toolTip()))
        return Path(name).name if "\\" in name else name

    def asked(self):
        return self.groq.chat.completions.create.call_count

    def test_the_basics_never_ask_groq(self):
        for text in ["hi", "Hello!", "hey", "How are you?", "who are you", "thanks", "Thank you.", "help"]:
            with self.subTest(text):
                self.assertNotEqual(self.run_command(text)[2]["response"], "From Groq.")
                self.assertEqual(self.asked(), 0)
        for text, opened in {"open chrome": "Google Chrome", "OPEN  Chrome!!": "Google Chrome", "open word": "Word", "open paint": "Paint",
                             "open paint.net": "Paint.NET", "open report.pdf": "Documents/report.pdf", "open report": "Documents/report.pdf",
                             "open downloads": "Downloads", "open bbc.co.uk": "https://bbc.co.uk", "open example.ai": "https://example.ai",
                             "open https://example.com/a?b=1": "https://example.com/a?b=1", "open http://localhost:3000": "http://localhost:3000"}.items():
            with self.subTest(text):
                self.assertEqual(self.run_command(text)[0], [opened])
                self.assertEqual(self.asked(), 0)

    def test_one_extra_word_makes_it_a_free_request(self):
        for text in ["hi, remind me to call mom at 5 pm", "hello find my resume", "thanks but where is my cv", "help me find my cv", "how are you supposed to boil eggs",
                     "open chrome please", "please open chrome", "don't open chrome", "open chrome and notepad", "launch chrome", "open zzqx", "find report.pdf",
                     "search for cats", "summarize report.pdf", "screenshot", "good morning"]:
            with self.subTest(text):
                opened, buttons, result = self.run_command(text)
                self.assertEqual((opened, buttons, result["response"], self.asked()), ([], [], "From Groq.", 1))
                self.assertEqual(self.groq.chat.completions.create.call_args.kwargs["messages"][1]["content"], text)

    def test_several_apps_that_fit_are_shown(self):
        self.assertEqual(self.run_command("open git")[:2], ([], ["Git Bash", "Git CMD"]))
        self.assertEqual(self.asked(), 0)
        self.app.widget.tray_icon.showMessage.assert_not_called()

    def test_an_app_groq_picks_always_gets_a_button(self):
        open_app.read_app_list.return_value = {name: f"id:{name}" for name in APPS + ["Remote Desktop Connection"]}
        for text, query, buttons in [
                ("open chrome please", "Google Chrome", ["Google Chrome"]), ("can you start notepad", "Notepad", ["Notepad"]),
                ("i need spotfy", "Spotify", ["Spotify"]), ("i want to draw something", "Paint", ["Paint"]),
                ("open the report on my desktop", "desktop", ["Remote Desktop Connection"]), ("start git", "git", ["Git Bash", "Git CMD"])]:
            with self.subTest(text):
                self.assertEqual(self.run_command(text, "open_app", query)[:2], ([], buttons))

    def test_an_app_can_be_opened_by_its_program_name(self):
        open_app.read_app_list.return_value = {"Git CMD": "Git\\git-cmd.exe", "Command Prompt": "{1AC1}\\cmd.exe", "Google Chrome": "Chrome"}
        with patch.object(open_app.os, "startfile", self.did.append):
            self.assertEqual(self.run_command("open cmd")[0], ["shell:AppsFolder\\{1AC1}\\cmd.exe"])

    def test_the_closest_apps_are_offered(self):
        opened, buttons, _ = self.run_command("get microsoft word up", "open_app", "Microsoft Word")
        self.assertEqual((opened, buttons), ([], ["Word"]))
        opened, buttons, result = self.run_command("give me photoshop", "open_app", "Photoshop")
        self.assertEqual((opened, buttons, result["status"]), ([], [], "FAILED"))
        self.assertIn("can't find an app called Photoshop", result["response"])

    def test_a_missing_app_list_is_not_called_a_missing_app(self):
        with patch.object(open_app, "read_app_list", side_effect=OSError("blocked")):
            self.assertIn("couldn't get the list of apps", self.run_command("open spotify", "open_app", "Spotify")[2]["response"])
            self.assertEqual(self.run_command("open report.pdf")[0], ["Documents/report.pdf"])

    def test_a_site_groq_picks_always_gets_a_button(self):
        for text, query, button in [
                ("go on bbc.co.uk please", "https://bbc.co.uk", "https://bbc.co.uk"), ("take me to wikipedia", "wikipedia.org", "https://wikipedia.org"),
                ("open youtube", "https://www.youtube.com/", "https://www.youtube.com/"), ("take me to my bank", "mybank.com", "https://mybank.com")]:
            with self.subTest(text):
                self.assertEqual(self.run_command(text, "open_website", query)[:2], ([], [button]))
        for query in ["file:///C:/Windows/System32/calc.exe", "javascript:alert(1)", "my bank", "https://bbc.co.uk@evil.com", "\\\\server\\share"]:
            with self.subTest(query):
                opened, buttons, result = self.run_command("take me to my bank", "open_website", query)
                self.assertEqual((opened, buttons, result["status"]), ([], [], "FAILED"))
                self.assertIn("address", result["response"])

    def test_a_button_opens_it(self):
        self.run_command("i need spotfy", "open_app", "Spotify")
        self.click()
        self.assertEqual(self.did, ["Spotify"])
        self.run_command("take me to wikipedia", "open_website", "wikipedia.org")
        self.click()
        self.assertEqual(self.did, ["https://wikipedia.org"])

    def test_a_search_opens_only_after_a_click(self):
        for query, shown in [("payroll notes", "payroll notes"), ("", "Find my payroll notes")]:
            with self.subTest(query):
                opened, buttons, _ = self.run_command("Find my payroll notes", "web_search", query)
                self.assertEqual((opened, buttons, self.panel.answer_rows[0].button.text()), ([], [shown], "Search"))
        self.run_command("find cats", "web_search", "cats & dogs")
        self.click()
        self.assertEqual(self.did, ["https://www.google.com/search?q=cats%20%26%20dogs"])

    def test_a_button_says_when_it_fails(self):
        self.run_command("i need spotfy", "open_app", "Spotify")
        with patch("os.startfile", side_effect=OSError("gone")):
            self.click(lambda: "couldn't start" in self.full_name(self.panel.answer_rows[0]))
        self.run_command("take me to wikipedia", "open_website", "wikipedia.org")
        with patch("webbrowser.open", return_value=False):
            self.click(lambda: "couldn't open your browser" in self.full_name(self.panel.answer_rows[0]))

    def click(self, done=lambda: False):
        done_or_opened = lambda: done() or self.did
        self.panel.answer_rows[0].button.click()
        end = time.time() + 5
        while not done_or_opened() and time.time() < end:
            qt_app.processEvents()
            time.sleep(0.01)
        self.assertTrue(done_or_opened())

    def test_files_and_folders_groq_picks(self):
        for text in ("get my downloads up", "open downloads.csv"):
            self.assertEqual(self.run_command(text, "open_file", "downloads")[:2], ([], ["downloads"]))
        for text, action in [("find report.pdf", "find_file"), ("get my report up", "open_file"), ("summarize report.pdf", "read_file")]:
            with self.subTest(text):
                opened, buttons, result = self.run_command(text, action, "report")
                self.assertEqual((opened, buttons, result["to_read"]), ([], ["report.pdf"], action == "read_file"))

    def test_programs_and_twins_are_shown_not_opened(self):
        self.assertEqual(self.run_command("open setup_tool.exe")[:2], ([], ["setup_tool.exe"]))
        self.assertEqual(self.run_command("open budget.xlsx")[:2], ([], ["budget.xlsx", "budget.xlsx"]))

    def test_a_file_name_that_does_not_exist_is_searched_for(self):
        opened, buttons, _ = self.run_command("open the report.pdf", "open_file", "report.pdf")
        self.assertEqual((opened, buttons, self.asked()), ([], ["report.pdf"], 1))
        opened, buttons, result = self.run_command("open missing.pdf", "open_file", "missing.pdf")
        self.assertEqual((opened, buttons, result["status"]), ([], [], "FAILED"))
        self.assertIn("couldn't find missing.pdf", result["response"])

    def test_spaces_in_a_file_name_are_kept(self):
        for name in ("Budget  2027.xlsx", "Budget 2027.xlsx"):
            (self.home / "Documents" / name).write_text("dummy")
        for name in ("Budget  2027.xlsx", "Budget 2027.xlsx"):
            self.assertEqual(self.run_command(f"open   {name} ")[0], [f"Documents/{name}"])

    def test_a_folder_opens_from_its_button(self):
        self.run_command("get my downloads up", "open_file", "downloads")
        self.click()
        self.assertEqual(self.did, ["Downloads"])

    def test_apps_with_the_same_words_are_all_shown(self):
        open_app.read_app_list.return_value = {"Git Bash": "id:1", "Git-Bash": "id:2"}
        self.assertEqual(self.run_command("open bash git")[:2], ([], ["Git Bash", "Git-Bash"]))

    def test_the_prompt_is_in_english_only(self):
        prompt = main.AetherBrain().get_system_prompt()
        for words in ("any language", "user's language", "yaar"):
            self.assertNotIn(words, prompt)


if __name__ == "__main__":
    unittest.main()
