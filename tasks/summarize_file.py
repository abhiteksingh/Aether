import codecs
from pathlib import Path
from pypdf import PdfReader
import docx
from docx.table import Table
from utils.ocr import NoTextRecognition, perform_ocr

IMAGE_TYPES = {'.png', '.jpg', '.jpeg', '.bmp', '.webp'}
CAN_READ = IMAGE_TYPES | {'.txt', '.pdf', '.docx'}

def _text_encoding(path: Path) -> str:
    with open(path, 'rb') as f:
        start = f.read(3)
    if start.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return 'utf-16'
    return 'utf-8-sig'

def _word_lines(container):
    for item in container.iter_inner_content():
        if isinstance(item, Table):
            for row in item.rows:
                cells = []
                for cell in dict.fromkeys(row.cells):
                    text = " ".join(_word_lines(cell))
                    if text:
                        cells.append(text)
                if cells:
                    yield " | ".join(cells)
        elif item.text.strip():
            yield item.text

def _join_until(parts, max_chars: int) -> str:
    kept, length = [], 0
    for part in parts:
        if part:
            kept.append(part)
            length += len(part)
            if length >= max_chars:
                break
    return "\n".join(kept)[:max_chars]

def extract_text_from_file(file_path_str: str, max_chars: int = 15000) -> tuple[bool, str]:
    path = Path(file_path_str)
    if not path.exists():
        return False, "I can't find that file any more."

    ext = path.suffix.lower()

    try:
        if ext == '.txt':
            try:
                with open(path, 'r', encoding=_text_encoding(path)) as f:
                    content = f.read(max_chars)
            except UnicodeDecodeError:
                with open(path, 'r', encoding='cp1252') as f:
                    content = f.read(max_chars)
            if not content.strip():
                return False, "This text file is empty."
            return True, content

        elif ext == '.pdf':
            full_text = _join_until((page.extract_text() for page in PdfReader(path).pages), max_chars)
            if not full_text.strip():
                return False, "I couldn't find any text in this PDF. If it's a scan, open it and snip the page instead."
            return True, full_text

        elif ext == '.docx':
            full_text = _join_until(_word_lines(docx.Document(path)), max_chars)
            if not full_text.strip():
                return False, "This Word document is empty."
            return True, full_text

        elif ext in IMAGE_TYPES:
            content = perform_ocr(str(path))[:max_chars]
            if not content.strip():
                return False, "I couldn't find any words in that picture."
            return True, content

        else:
            return False, "I can read PDF, Word, text and picture files, but not this one."

    except NoTextRecognition:
        return False, "Windows can't read words in pictures for your language yet. Add a language that supports text recognition in Windows Settings."
    except Exception as e:
        print(f"Reading the file failed: {type(e).__name__}")
        return False, "I couldn't open that file. It may be damaged, locked or in use."
