import json
import os
import re
import subprocess
import time

_apps = {}
_read_at = 0

def read_app_list() -> dict:
    command = "[Console]::OutputEncoding = [Text.Encoding]::UTF8; ConvertTo-Json -Compress @(Get-StartApps)"
    result = subprocess.run(["powershell.exe", "-NoProfile", "-Command", command], capture_output=True, timeout=30,
                            creationflags=subprocess.CREATE_NO_WINDOW)
    return {app["Name"]: app["AppID"] for app in json.loads(result.stdout.decode("utf-8-sig"))}

def _load_apps():
    global _apps, _read_at
    try:
        apps = read_app_list()
        _apps = {name: app_id for name, app_id in apps.items() if "uninstall" not in name.lower()}
    except Exception as e:
        print(f"Reading the app list failed: {e}")
    _read_at = time.time()

def _words(text: str) -> list[str]:
    return re.findall(r"\w+", text.lower())

def _get_apps() -> dict:
    if not _apps:
        _load_apps()
    return _apps

def _fitting(name: str) -> list[str]:
    wanted = set(_words(name))
    if not wanted:
        return []
    return [app for app in _apps if app.lower() == name.lower()] \
        or sorted(app for app in _apps if wanted == set(_words(app))) \
        or sorted(app for app, app_id in _apps.items() if app_id.lower().endswith(f"\\{name.lower()}.exe")) \
        or sorted(app for app in _apps if wanted <= set(_words(app)))

def find_apps(name: str) -> list[str] | None:
    name = name.strip()
    _get_apps()
    found = _fitting(name)
    if not found and time.time() - _read_at > 60:
        _load_apps()
        found = _fitting(name)
    return found if _apps else None

def closest_apps(name: str) -> list[str]:
    wanted = set(_words(name))
    whole = [app for app in _get_apps() if _words(app) and set(_words(app)) <= wanted]
    shared = whole or [app for app in _apps if wanted & set(_words(app))]
    return sorted(shared, key=lambda app: (-len(wanted & set(_words(app))), len(_words(app)), app))[:5]

def start_app(app: str) -> tuple[bool, str]:
    try:
        os.startfile(f"shell:AppsFolder\\{_apps[app]}")
        return True, f"Opened {app}."
    except (OSError, KeyError) as e:
        print(f"Starting {app} failed: {type(e).__name__}")
        return False, f"Windows couldn't start {app}. Try it from the Start menu."
