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
from ui.screen_snip import SCRATCH, ScreenSnipOverlay

Aether = main.AetherCoordinator


def dummy_file(name):
    path = Path(tempfile.mkdtemp()) / name
    path.write_text("dummy")
    return path


class SnipCleanupTests(unittest.TestCase):
    def setUp(self):
        self.app = MagicMock(reading=False, snipping=False)
        self.app.brain.read_document.return_value = {"status": "SUCCESS", "summary": "ok", "dates": [], "left_out": 0, "missed": []}
        self.app.read_file = lambda *args, **kwargs: Aether.read_file(self.app, *args, **kwargs)
        self.app.start_worker = lambda worker: worker.run()

    def test_dropped_file_is_always_kept(self):
        for name in ["family_crop_photo.png", "crop_1.png", "notes.txt", "notes.zip"]:
            with self.subTest(name=name):
                self.app.reading = False
                photo = dummy_file(name)
                Aether.read_file(self.app, str(photo))
                self.assertTrue(photo.exists())

    def test_own_snip_is_deleted_after_reading(self):
        for error in [None, OSError("OCR failed")]:
            with self.subTest(error=error), patch.object(
                    main, "extract_text_from_file", side_effect=error, return_value=(True, "words")):
                self.app.reading = False
                snip = dummy_file("crop_123.png")
                Aether.on_snip_taken(self.app, str(snip))
                self.assertFalse(snip.exists())

    def test_snip_is_deleted_even_if_windows_is_using_it_at_first(self):
        snip = dummy_file("snip_1.png")
        with patch("ui.screen_snip.os.remove", side_effect=[PermissionError(), None]) as remove, \
                patch("ui.screen_snip.time.sleep"):
            main.delete_snip(str(snip))
        self.assertEqual(remove.call_count, 2)

    def test_snips_left_by_an_exit_are_deleted_and_nothing_else(self):
        SCRATCH.mkdir(parents=True, exist_ok=True)
        names = ["aether_snip_abc.png", "snip_receipt.png", "aether_snip_notes.txt", "photo.png"]
        for name in names:
            (SCRATCH / name).write_text("dummy")
        main.delete_old_snips()
        self.assertEqual([(SCRATCH / name).exists() for name in names], [False, True, True, True])
        overlay = MagicMock()
        overlay.screenshot.copy.return_value.save.return_value = True
        taken = Path(ScreenSnipOverlay.save_crop_to_disk(overlay))
        main.delete_old_snips()
        self.assertFalse(taken.exists())

    def test_every_snip_gets_its_own_new_file(self):
        overlay = MagicMock()
        overlay.screenshot.copy.return_value.save.return_value = True
        first, second = (ScreenSnipOverlay.save_crop_to_disk(overlay) for _ in range(2))
        self.assertNotEqual(first, second)
        overlay.screenshot.copy.return_value.save.return_value = False
        before = set(Path(first).parent.iterdir())
        self.assertEqual(ScreenSnipOverlay.save_crop_to_disk(overlay), "")
        self.assertEqual(set(Path(first).parent.iterdir()), before)
        with patch("ui.screen_snip.tempfile.mkstemp", side_effect=OSError("disk full")):
            self.assertEqual(ScreenSnipOverlay.save_crop_to_disk(overlay), "")
        self.assertEqual(overlay.save_failed.emit.call_count, 2)

    def test_while_busy_a_snip_is_deleted_and_a_dropped_file_is_kept(self):
        self.app.reading = True
        snip, photo = dummy_file("crop_123.png"), dummy_file("photo.png")
        Aether.on_snip_taken(self.app, str(snip))
        Aether.read_file(self.app, str(photo))
        self.assertFalse(snip.exists())
        self.assertTrue(photo.exists())


if __name__ == "__main__":
    unittest.main()
