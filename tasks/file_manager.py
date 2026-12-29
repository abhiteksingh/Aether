import ctypes
import os
import re
import subprocess
from pathlib import Path
from uuid import UUID

EXCLUDE_DIRS = {"node_modules", "venv", "build", "dist", "__pycache__", "appdata", "local settings"}
OPENS = {".pdf", ".doc", ".docx", ".odt", ".rtf", ".txt", ".md", ".log", ".epub", ".csv", ".xls", ".xlsx", ".ods", ".ppt", ".pptx", ".odp",
         ".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".heic", ".tif", ".tiff", ".svg", ".psd",
         ".mp3", ".wav", ".m4a", ".flac", ".ogg", ".aac", ".wma", ".mp4", ".mov", ".mkv", ".avi", ".webm", ".wmv", ".m4v",
         ".zip", ".rar", ".7z", ".html", ".htm", ".json", ".xml", ".css", ".sql", ".ipynb"}
PROGRAMS = {".exe", ".bat", ".cmd", ".msi", ".msix", ".appx", ".msixbundle", ".appxbundle", ".appinstaller", ".iso", ".ps1", ".vbs", ".vbe", ".js", ".jse", ".wsf", ".wsh",
            ".scr", ".pif", ".cpl", ".hta", ".reg", ".jar", ".lnk", ".url", ".py", ".pyw", ".msc", ".application"}
MAX_FILES = 5
FOLDER_IDS = {
    "profile": "{5E6C858F-0E22-4760-9AFE-EA3317B67173}",
    "desktop": "{B4BFCC3A-DB2C-424C-B029-7FE99A87C641}",
    "documents": "{FDD39AD0-238F-46AF-ADB4-6C85480369C7}",
    "downloads": "{374DE290-123F-4565-9164-39C4925E467B}",
    "pictures": "{33E28130-4E1E-4676-835A-98395C3BC3BB}"
}
def _known_folder(name: str) -> Path:
    path = ctypes.c_wchar_p()
    folder_id = (ctypes.c_byte * 16).from_buffer_copy(UUID(FOLDER_IDS[name]).bytes_le)
    try:
        if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(folder_id), 0, None, ctypes.byref(path)):
            raise OSError(f"Windows doesn't know the {name} folder")
        return Path(path.value)
    finally:
        ctypes.windll.ole32.CoTaskMemFree(path)

def user_folders() -> dict[str, Path]:
    folders = {name: Path.home() / name.title() for name in FOLDER_IDS if name != "profile"}
    try:
        if _known_folder("profile") != Path.home():
            return folders
    except OSError:
        return folders
    for name in folders:
        try:
            folders[name] = _known_folder(name)
        except OSError as e:
            print(e)
    return folders

def _all_files(folders: list[Path]):
    seen = set()
    for folder in folders:
        for root, dirs, files in os.walk(folder):
            if root in seen:
                dirs.clear()
                continue
            seen.add(root)
            dirs[:] = [d for d in dirs if d.lower() not in EXCLUDE_DIRS and not d.startswith(".")]
            for name in files:
                yield name, os.path.join(root, name)

def _closeness(name: str, wanted: str) -> int | None:
    name, wanted = name.lower(), wanted.lower()
    if name == wanted:
        return 0
    if Path(name).stem == wanted:
        return 1
    if name.startswith(wanted):
        return 2
    if wanted in name:
        return 3
    return 4 if all(word in name for word in wanted.split()) else None

def _details(found: list[tuple[str, str]]) -> list[dict]:
    files = []
    for name, path in found:
        try:
            files.append({"name": name, "path": path, "modified_time": os.path.getmtime(path)})
        except OSError:
            continue
    return files

def find_files(query: str) -> list[dict]:
    query = query.strip()
    if not query:
        return []
    found = []
    for file, path in _all_files(list(user_folders().values())):
        closeness = _closeness(file, query)
        if closeness is not None:
            found.append((closeness, len(file), file, path))
    return _details([(file, path) for _, _, file, path in sorted(found)[:MAX_FILES]])

def closest_files(query: str) -> list[dict]:
    wanted = {word for word in re.findall(r"[^\W_]+", Path(query.lower()).stem) if len(word) > 2}
    found = []
    for file, path in _all_files(list(user_folders().values())):
        shared = len(wanted & set(re.findall(r"[^\W_]+", Path(file.lower()).stem)))
        if shared:
            found.append((-shared, len(file), file, path))
    most = min(found)[0] if found else 0
    return _details([(file, path) for shared, _, file, path in sorted(found)[:MAX_FILES] if shared == most])

def files_named(name: str) -> list[dict]:
    if Path(name).is_absolute():
        return _details([(Path(name).name, name)]) if os.path.isfile(name) else []
    files = list(_all_files(list(user_folders().values())))
    for level in (0, 1):
        found = [file for file in files if _closeness(file[0], name) == level]
        if found:
            return _details(found[:MAX_FILES])
    return []

def folder_named(name: str) -> Path | None:
    return user_folders().get(name.strip().lower())

def can_open(path: str) -> bool:
    return Path(path).suffix.lower() in OPENS

def open_file(path: str) -> tuple[bool, str]:
    if not os.path.exists(path):
        return False, "That file isn't there any more."
    try:
        if not can_open(path):
            subprocess.Popen(["explorer.exe", "/select,", path])
            return True, "Here it is in its folder."
        os.startfile(path)
        return True, f"Opened {Path(path).name}."
    except OSError as e:
        print(f"Opening the file failed: {type(e).__name__}")
        return False, "Windows couldn't open that file."

def open_by_name(name: str) -> tuple[bool, str, list[dict]]:
    folder = folder_named(name)
    if folder:
        try:
            os.startfile(str(folder))
            return True, f"Opened {folder.name}.", []
        except OSError as e:
            print(f"Opening the folder failed: {type(e).__name__}")
            return False, "Windows couldn't open that folder.", []
    files = files_named(name)
    if not files:
        return False, f"I can't find {name} in your Desktop, Documents, Downloads or Pictures.", []
    if len(files) > 1:
        return True, "I found more than one. Which one?", files
    if not can_open(files[0]["path"]):
        return True, "I don't open that kind of file myself, but here it is.", files
    return (*open_file(files[0]["path"]), [])
