import ctypes
import time
import threading

class RECT(ctypes.Structure):
    _fields_ = [
        ('left', ctypes.c_long),
        ('top', ctypes.c_long),
        ('right', ctypes.c_long),
        ('bottom', ctypes.c_long)
    ]

class SleepDetector(threading.Thread):
    def __init__(self, callback, check_interval_sec: float = 1.5):
        super().__init__()
        self.callback = callback
        self.check_interval = check_interval_sec
        self.daemon = True
        self.is_fullscreen_active = False
        self._stop_event = threading.Event()
        self._consecutive_matches = 0

        self.user32 = ctypes.windll.user32

    def stop(self):
        self._stop_event.set()

    def run(self):
        while not self._stop_event.is_set():
            try:
                raw_state = self.check_fullscreen()
                if raw_state != self.is_fullscreen_active:
                    self._consecutive_matches += 1
                    if self._consecutive_matches >= 2:
                        self.is_fullscreen_active = raw_state
                        self._consecutive_matches = 0
                        self.callback(self.is_fullscreen_active)
                else:
                    self._consecutive_matches = 0
            except Exception as e:
                print(f"Error in SleepDetector: {str(e)}")
            time.sleep(self.check_interval)

    def check_fullscreen(self) -> bool:
        hwnd = self.user32.GetForegroundWindow()
        if not hwnd:
            return False

        buf = ctypes.create_unicode_buffer(256)
        self.user32.GetClassNameW(hwnd, buf, 256)
        class_name = buf.value

        if class_name in ("Progman", "WorkerW", "Shell_TrayWnd", "DV2ControlHost", "Windows.UI.Core.CoreWindow"):
            return False

        rect = RECT()
        if not self.user32.GetWindowRect(hwnd, ctypes.byref(rect)):
            return False

        MONITOR_DEFAULTTONEAREST = 2
        monitor = self.user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST)

        class MONITORINFO(ctypes.Structure):
            _fields_ = [
                ('cbSize', ctypes.c_ulong),
                ('rcMonitor', RECT),
                ('rcWork', RECT),
                ('dwFlags', ctypes.c_ulong)
            ]

        monitor_info = MONITORINFO()
        monitor_info.cbSize = ctypes.sizeof(MONITORINFO)

        if self.user32.GetMonitorInfoW(monitor, ctypes.byref(monitor_info)):
            m_rect = monitor_info.rcMonitor
            w_rect = monitor_info.rcWork

            GWL_STYLE = -16
            WS_MAXIMIZE = 0x01000000
            WS_CAPTION = 0x00C00000
            style = self.user32.GetWindowLongW(hwnd, GWL_STYLE)

            if style & WS_MAXIMIZE:
                return False

            if rect.bottom <= w_rect.bottom and rect.top >= w_rect.top:
                return False

            is_covering_width = rect.left <= m_rect.left and rect.right >= m_rect.right
            is_covering_height = rect.top <= m_rect.top and rect.bottom >= m_rect.bottom

            if is_covering_width and is_covering_height:
                if (style & WS_CAPTION) == 0:
                    return True

        return False
