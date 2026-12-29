import sys
import winreg

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
NAME = "AetherCompanion"

def can_start_with_windows() -> bool:
    return getattr(sys, "frozen", False)

def _command() -> str:
    return f'"{sys.executable}"'

def starts_with_windows() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            return winreg.QueryValueEx(key, NAME)[0] == _command()
    except OSError:
        return False

def set_start_with_windows(is_on: bool):
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
        if is_on:
            winreg.SetValueEx(key, NAME, 0, winreg.REG_SZ, _command())
            return
        try:
            winreg.DeleteValue(key, NAME)
        except FileNotFoundError:
            pass
