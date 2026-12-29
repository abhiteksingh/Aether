import os
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, MagicMock, patch
from pathlib import Path

os.environ["USERPROFILE"] = tempfile.mkdtemp()
os.environ["PYTHON_DOTENV_DISABLED"] = "1"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import docx

from tasks.summarize_file import extract_text_from_file
from utils.ocr import NoTextRecognition, perform_ocr

FOLDER = Path(tempfile.mkdtemp())
NOTICE = "Café fees are due on 8 January 2027"


def read(path):
    success, text = extract_text_from_file(str(path))
    assert success, text
    return text


class ReadFileTests(unittest.TestCase):
    def test_text_files_saved_in_different_ways(self):
        for encoding in ["utf-8", "utf-8-sig", "utf-16", "cp1252"]:
            with self.subTest(encoding=encoding):
                path = FOLDER / f"{encoding}.txt"
                path.write_text(NOTICE, encoding=encoding)
                self.assertEqual(read(path), NOTICE)

    def test_word_tables_are_read_in_order(self):
        document = docx.Document()
        document.add_paragraph("Course plan")
        table = document.add_table(rows=2, cols=2)
        for cell, text in zip([c for row in table.rows for c in row.cells],
                              ["Mid-term", "3 February 2027", "Project", "9 April 2027"]):
            cell.text = text
        document.add_paragraph("Bring your ID card")
        path = FOLDER / "plan.docx"
        document.save(path)
        self.assertEqual(read(path).splitlines(), [
            "Course plan", "Mid-term | 3 February 2027", "Project | 9 April 2027", "Bring your ID card"])

    def test_word_merged_and_nested_cells_appear_once(self):
        document = docx.Document()
        table = document.add_table(rows=2, cols=2)
        table.cell(0, 0).merge(table.cell(0, 1)).text = "Exams"
        table.cell(1, 0).text = "Algebra"
        table.cell(1, 1).add_table(rows=1, cols=1).cell(0, 0).text = "22 January 2027"
        path = FOLDER / "merged.docx"
        document.save(path)
        self.assertEqual(read(path).splitlines(), ["Exams", "Algebra | 22 January 2027"])


class PictureTests(unittest.TestCase):
    def test_line_breaks_are_kept(self):
        lines = [MagicMock(text="- milk"), MagicMock(text="- eggs")]
        engine = MagicMock(recognize_async=AsyncMock(return_value=MagicMock(lines=lines, text="- milk - eggs")))
        file = MagicMock(open_async=AsyncMock())
        decoder = MagicMock(get_software_bitmap_async=AsyncMock())
        with patch("utils.ocr.storage") as storage, patch("utils.ocr.imaging") as imaging, patch("utils.ocr.ocr") as ocr:
            storage.StorageFile.get_file_from_path_async = AsyncMock(return_value=file)
            imaging.BitmapDecoder.create_async = AsyncMock(return_value=decoder)
            ocr.OcrEngine.try_create_from_user_profile_languages.return_value = engine
            self.assertEqual(perform_ocr(__file__), "- milk\n- eggs")

    def test_a_problem_is_not_called_a_picture_without_words(self):
        path = FOLDER / "photo.png"
        path.write_bytes(b"dummy")
        for error, words in [(NoTextRecognition(), "Add a language"), (OSError("damaged"), "couldn't open that file")]:
            with self.subTest(words), patch("tasks.summarize_file.perform_ocr", side_effect=error):
                success, message = extract_text_from_file(str(path))
                self.assertFalse(success)
                self.assertIn(words, message)

    def test_windows_without_text_recognition_is_noticed(self):
        with patch("utils.ocr.storage") as storage, patch("utils.ocr.imaging") as imaging, patch("utils.ocr.ocr") as ocr:
            storage.StorageFile.get_file_from_path_async = AsyncMock(return_value=MagicMock(open_async=AsyncMock()))
            imaging.BitmapDecoder.create_async = AsyncMock(return_value=MagicMock(get_software_bitmap_async=AsyncMock()))
            ocr.OcrEngine.try_create_from_user_profile_languages.return_value = None
            with self.assertRaises(NoTextRecognition):
                perform_ocr(__file__)


if __name__ == "__main__":
    unittest.main()
