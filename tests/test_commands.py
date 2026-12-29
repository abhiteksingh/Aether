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

import main
from brain.agent import AetherBrain


def offline_task(text):
    parsed = AetherBrain().read_basics(text)
    return parsed["task"] if parsed else None


class CommandTests(unittest.TestCase):
    def setUp(self):
        apps = patch("tasks.open_app.read_app_list", return_value={"Notepad": "id:Notepad", "Sound Recorder": "id:Recorder"})
        apps.start()
        self.addCleanup(apps.stop)

    def test_kept_commands_still_work_offline(self):
        folder = Path(tempfile.mkdtemp())
        (folder / "report.pdf").write_text("dummy")
        folders = patch("tasks.file_manager.user_folders", return_value={"documents": folder})
        folders.start()
        self.addCleanup(folders.stop)
        cases = {
            "open notepad": "open_app",
            "open github.com": "open_url",
            "open report.pdf": "open_item",
            "hi": "unknown",
        }
        for text, task in cases.items():
            with self.subTest(text=text):
                self.assertEqual(offline_task(text), task)

    def test_removed_commands_run_nothing_offline(self):
        for text in ["mute", "volume up", "start recording", "stop recording", "start screen recording",
                     "delete notes.txt", "email john about the meeting", "show clipboard history",
                     "launch workspace coding", "open timeline", "open recent activity", "open recent tasks",
                     "open activity log", "open working memory",
                     "open notes.txt and delete it"]:
            with self.subTest(text=text):
                self.assertIsNone(offline_task(text))

    def test_made_up_task_from_groq_is_not_reported_as_done(self):
        brain = MagicMock()
        brain.process_command.return_value = {"task": "delete_file", "params": {}, "response": "Deleted it!"}
        worker = main.CommandProcessorWorker(brain, "delete notes.txt")
        results = []
        worker.done.connect(results.append)
        with patch("main.add_task_log"):
            worker.run()
        self.assertEqual(results[0]["status"], "FAILED")
        self.assertNotIn("Deleted", results[0]["response"])

    def test_prompt_lists_only_kept_tasks(self):
        prompt = AetherBrain().get_system_prompt()
        for name in ["delete_file", "volume_control", "draft_text", "open_timeline"]:
            self.assertNotIn(name, prompt)


if __name__ == "__main__":
    unittest.main()
