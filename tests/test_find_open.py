import os
import sys
import tempfile
import threading
import time
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

os.environ["USERPROFILE"] = tempfile.mkdtemp()
os.environ["PYTHON_DOTENV_DISABLED"] = "1"
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PyQt5.QtWidgets import QApplication

import main
from memory.history import init_db
from tasks import file_manager, open_app
from tasks.search_scrapers import launch_search
from ui.panel import AetherPanel, FileRow, changed_on

qt_app = QApplication.instance() or QApplication([])

APPS = ["Word", "WordPad", "Spotify", "Settings", "Camera", "Paint", "Google Chrome", "Calculator", "Command Prompt", "Git CMD",
        "Git Bash", "Visual Studio Code", "Retention", "Free Download Manager", "Acer documents", "Uninstall Spotify", "Paint.NET",
        "Windows PowerShell", "Anaconda PowerShell Prompt"]
FILES = ["Documents/report.pdf", "Documents/flight in may.txt", "Documents/setup_tool.exe", "Documents/run me.bat",
         "Desktop/Resume 2026.docx", "Downloads/old/Resume 2025.docx", "Downloads/node_modules/hidden.txt",
         "Documents/budget.xlsx", "Downloads/budget.xlsx", "Documents/zz/plan.txt"]


class FindOpenTests(unittest.TestCase):
    def setUp(self):
        init_db()
        self.home = Path(tempfile.mkdtemp())
        for name in FILES + [f"Documents/bulk{n:02}/old plan.txt" for n in range(20)]:
            path = self.home / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("dummy")
        folders = {name: self.home / name.title() for name in ("desktop", "documents", "downloads")}
        self.did = []
        for change in (patch.object(file_manager, "user_folders", return_value=folders),
                       patch.object(open_app, "read_app_list", return_value={name: f"id:{name}" for name in APPS}),
                       patch.object(open_app, "_apps", {}),
                       patch("os.startfile", lambda path: self.did.append(self.short(path))),
                       patch("webbrowser.open", lambda url: self.did.append(url) or True),
                       patch("subprocess.Popen", lambda args, **_: self.did.append(args)),
                       patch.object(main, "add_task_log")):
            change.start()
            self.addCleanup(change.stop)

    def short(self, path):
        path = str(path)
        return path.split("id:")[1] if "id:" in path else Path(path).relative_to(self.home).as_posix()

    def run_command(self, text):
        self.did.clear()
        with patch("brain.agent.Groq"):
            brain = main.AetherBrain()
        brain.groq_client = None
        worker = main.CommandProcessorWorker(brain, text)
        results = []
        worker.done.connect(results.append)
        worker.run()
        return list(self.did), results[0]

    def check(self, cases):
        for text, opened in cases.items():
            with self.subTest(text):
                self.assertEqual(self.run_command(text)[0], opened)

    def test_open_starts_the_app_that_was_named(self):
        self.check({"open settings": ["Settings"], "open camera": ["Camera"], "open word": ["Word"], "OPEN  spotify!!": ["Spotify"],
                    '"open chrome"': ["Google Chrome"], "open calculator": ["Calculator"], "open paint": ["Paint"], "open command prompt": ["Command Prompt"],
                    "open visual studio code": ["Visual Studio Code"], "open paint.net": ["Paint.NET"]})

    def test_an_installed_app_comes_before_its_website(self):
        open_app.read_app_list.return_value = {"Instagram": "id:Instagram"}
        self.check({"open instagram": ["Instagram"]})

    def test_open_never_opens_a_guess(self):
        for text in ["open teams", "open the door", "open zzqx", "open my homework", "open pass", "open git", "open spotfy",
                     "open uninstall spotify", "open python tutorial", "don't open spotify", "open spotify and camera"]:
            with self.subTest(text):
                self.assertEqual(self.run_command(text)[0], [])

    def test_open_files_and_folders(self):
        self.check({"open report.pdf": ["Documents/report.pdf"], "open report": ["Documents/report.pdf"], "open downloads": ["Downloads"],
                    "open documents": ["Documents"]})

    def test_open_shows_programs_and_unclear_files_instead(self):
        for text, count in {"open setup_tool.exe": 1, "open budget.xlsx": 2}.items():
            with self.subTest(text):
                opened, result = self.run_command(text)
                self.assertEqual(opened, [])
                self.assertEqual(len(result["files"]), count)
        opened, result = self.run_command("open missing.pdf")
        self.assertEqual((opened, result["status"]), ([], "FAILED"))

    def test_only_known_file_types_are_opened(self):
        for name in ("kit.msixbundle", "kit.appinstaller", "help.chm", "odd.xyz1"):
            (self.home / "Documents" / name).write_text("dummy")
            with self.subTest(name):
                file_manager.open_file(str(self.home / "Documents" / name))
                self.assertEqual(self.did[-1][:2], ["explorer.exe", "/select,"])
                opened, result = self.run_command(f"open {Path(name).stem}")
                self.assertEqual((opened, [f["name"] for f in result["files"]][:1] != []), ([], True))
        (self.home / "Documents/song.m4a").write_text("dummy")
        self.check({"open song.m4a": ["Documents/song.m4a"], "open kit.msixbundle": [], "open example.ai": ["https://example.ai"]})

    def test_the_open_button_does_not_block_the_window(self):
        path = str(self.home / "Documents/report.pdf")
        row, started, release = FileRow({"name": "report.pdf", "path": path, "modified_time": 0}), threading.Event(), threading.Event()
        with patch("os.startfile", lambda _: (started.set(), release.wait(5))):
            before = time.time()
            row.button.click()
            self.assertTrue(started.wait(5))
            self.assertLess(time.time() - before, 2)
            release.set()

    def test_find_files(self):
        cases = {"setup_tool": ["setup_tool.exe"], "report.pdf": ["report.pdf"], "flight in may": ["flight in may.txt"],
                 "resume": ["Resume 2025.docx", "Resume 2026.docx"], "budget": ["budget.xlsx", "budget.xlsx"],
                 "resume docx": ["Resume 2025.docx", "Resume 2026.docx"], "": []}
        for query, names in cases.items():
            with self.subTest(query):
                self.assertEqual(sorted(f["name"] for f in file_manager.find_files(query)), names)
        self.assertEqual(self.did, [])

    def test_a_missing_path_or_a_file_beside_aether_is_not_taken(self):
        here = os.getcwd()
        self.addCleanup(os.chdir, here)
        os.chdir(tempfile.mkdtemp())
        Path("same.txt").write_text("dummy")
        self.assertEqual(file_manager.files_named("same.txt"), [])
        self.assertEqual(len(file_manager.files_named(str(Path("same.txt").resolve()))), 1)
        self.assertEqual(file_manager.files_named("D:/gone/report.pdf"), [])

    def test_exact_name_comes_first_however_many_others_there_are(self):
        self.assertEqual(file_manager.find_files("plan.txt")[0]["name"], "plan.txt")

    def test_skipped_folders_stay_skipped(self):
        self.assertEqual(file_manager.find_files("hidden.txt"), [])

    def test_search_goes_to_the_right_site_with_every_word(self):
        for query, site, address in [("hotels in delhi", "google", "https://www.google.com/search?q=hotels%20in%20delhi"),
                                     ("c++ & c#", "google", "https://www.google.com/search?q=c%2B%2B%20%26%20c%23"),
                                     ("how to live on mars", "youtube", "https://www.youtube.com/results?search_query=how%20to%20live%20on%20mars")]:
            with self.subTest(query):
                launch_search(query, site)
                self.assertEqual(self.did[-1], address)
        launch_search("headphones", "amazon")
        self.assertRegex(self.did[-1], r"^https://www\.amazon\.(com|in)/s\?k=headphones$")

    def test_open_websites(self):
        self.check({"open wikipedia.org": ["https://wikipedia.org"], "open bbc.co.uk": ["https://bbc.co.uk"],
                    "open example.com/page.html": ["https://example.com/page.html"], "open w3.org/a/style.css": ["https://w3.org/a/style.css"],
                    "open python.dev": ["https://python.dev"], "open www.irctc.co.in": ["https://www.irctc.co.in"],
                    "open https://example.com/a?b=1": ["https://example.com/a?b=1"]})

    def test_files_and_sites_open_without_an_app_list(self):
        with patch.object(open_app, "read_app_list", side_effect=OSError("blocked")):
            self.check({"open report.pdf": ["Documents/report.pdf"], "open bbc.co.uk": ["https://bbc.co.uk"]})

    def test_app_list_is_read_again_only_when_it_is_old(self):
        self.run_command("open spotify")
        open_app.read_app_list.return_value = {"New App": "id:New App"}
        self.assertEqual(self.run_command("open new app")[0], [])
        with patch.object(open_app, "_read_at", 0):
            self.assertEqual(self.run_command("open new app")[0], ["New App"])


class RealFolderTests(unittest.TestCase):
    def folders(self, known):
        with patch.object(file_manager, "_known_folder", side_effect=lambda name: Path(known[name])):
            return file_manager.user_folders()

    def test_onedrive_folders_are_used(self):
        home = str(Path.home())
        known = {"profile": home, "desktop": home + "/OneDrive/Desktop", "documents": home + "/OneDrive/Documents",
                 "downloads": home + "/Downloads", "pictures": home + "/OneDrive/Pictures"}
        self.assertEqual(self.folders(known), {name: Path(path) for name, path in known.items() if name != "profile"})

    def test_another_profile_never_reaches_the_real_folders(self):
        real = {name: f"C:/Users/someone/{name}" for name in ("profile", "desktop", "documents", "downloads", "pictures")}
        self.assertEqual({path.parent for path in self.folders(real).values()}, {Path.home()})


class FoundFilesTests(unittest.TestCase):
    def wait_until(self, done):
        end = time.time() + 5
        while not done() and time.time() < end:
            qt_app.processEvents()
            time.sleep(0.01)
        self.assertTrue(done())

    def test_panel_shows_a_button_for_each_file(self):
        folder = Path(tempfile.mkdtemp())
        files = [{"name": name, "path": str(folder / name), "modified_time": time.time()} for name in ("report.pdf", "setup.exe")]
        for file in files:
            Path(file["path"]).write_text("dummy")
        panel = AetherPanel()
        self.addCleanup(panel.close)
        panel.set_response("I found 2 files.")
        panel.show_files(files)
        self.assertEqual([row.button.text() for row in panel.answer_rows], ["Open", "Show in folder"])
        with patch("os.startfile") as start, patch("subprocess.Popen") as explorer:
            panel.answer_rows[0].button.click()
            self.wait_until(lambda: start.called)
            start.assert_called_once_with(files[0]["path"])
            panel.answer_rows[1].button.click()
            self.wait_until(lambda: explorer.called)
            start.assert_called_once()
            self.assertIn(files[1]["path"], explorer.call_args[0][0])
        os.remove(files[0]["path"])
        panel.answer_rows[0].button.click()
        self.wait_until(lambda: "isn't there any more" in panel.answer_rows[0].detail.text())
        panel.set_response("Something else")
        self.assertEqual(panel.answer_rows, [])

    def test_rows_show_when_a_file_was_changed(self):
        now = datetime(2026, 12, 28, 0, 30)
        for when, words in [(now, "Today"), (now - timedelta(hours=1), "Yesterday"), (datetime(2025, 3, 5), "5 Mar 2025"), (datetime(2027, 1, 2), "2 Jan 2027")]:
            self.assertEqual(changed_on(when.timestamp(), now), words)
        self.assertEqual(changed_on(-315619200, now), "Unknown date")
        row = FileRow({"name": "a.txt", "path": "C:/x/a.txt", "modified_time": datetime(2025, 3, 5).timestamp()})
        self.assertTrue(row.detail.text().startswith("5 Mar"))

    def test_summarize_button_reads_only_on_a_click(self):
        files = [{"name": name, "path": f"C:/x/{name}", "modified_time": 0} for name in ("notes.txt", "photo.PNG", "data.xlsx")]
        panel, read = AetherPanel(), []
        self.addCleanup(panel.close)
        panel.read_clicked.connect(read.append)
        panel.show_files(files, to_read=True)
        self.assertEqual([row.button.text() for row in panel.answer_rows], ["Summarize", "Summarize", "Open"])
        self.assertEqual(read, [])
        with patch("os.startfile") as start:
            panel.answer_rows[0].button.click()
            start.assert_not_called()
        self.assertEqual(read, ["C:/x/notes.txt"])

    def test_choose_button_shows_only_when_a_file_is_needed(self):
        panel, clicks = AetherPanel(), []
        self.addCleanup(panel.close)
        panel.choose_clicked.connect(lambda: clicks.append(1))
        self.assertTrue(panel.choose_button.isHidden())
        panel.show_files([], choose=True)
        self.assertFalse(panel.choose_button.isHidden())
        panel.choose_button.click()
        self.assertEqual(clicks, [1])
        panel.set_response("Something else")
        self.assertTrue(panel.choose_button.isHidden())


if __name__ == "__main__":
    unittest.main()
