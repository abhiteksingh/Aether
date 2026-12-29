import ctypes
from ctypes import wintypes

from PyQt5.QtCore import QAbstractNativeEventFilter, QCoreApplication, QTimer

SNIP_KEYS = "Alt + Shift + S"
PANEL_KEYS = "Alt + Shift + Q"

WM_HOTKEY = 0x0312
MOD_ALT, MOD_SHIFT, MOD_NOREPEAT = 0x0001, 0x0004, 0x4000

user32 = ctypes.WinDLL("user32", use_last_error=True)
user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]


class Hotkeys(QAbstractNativeEventFilter):
    def __init__(self, actions: dict):
        super().__init__()
        self.taken = []
        self.actions = {}
        for number, (keys, action) in enumerate(actions.items(), 1):
            if user32.RegisterHotKey(None, number, MOD_ALT | MOD_SHIFT | MOD_NOREPEAT, ord(keys[-1])):
                self.actions[number] = action
            else:
                self.taken.append(keys)
        QCoreApplication.instance().installNativeEventFilter(self)

    def nativeEventFilter(self, event_type, message):
        if event_type == b"windows_generic_MSG":
            msg = wintypes.MSG.from_address(int(message))
            if msg.message == WM_HOTKEY and msg.wParam in self.actions:
                QTimer.singleShot(0, self.actions[msg.wParam])
                return True, 0
        return False, 0

    def release(self):
        for number in self.actions:
            user32.UnregisterHotKey(None, number)
        self.actions = {}
        QCoreApplication.instance().removeNativeEventFilter(self)
