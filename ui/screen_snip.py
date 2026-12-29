import os
import tempfile
import time
from pathlib import Path
from PyQt5.QtCore import Qt, QPoint, QRect, pyqtSignal
from PyQt5.QtGui import QColor, QPainter, QPen, QPixmap, QGuiApplication
from PyQt5.QtWidgets import QWidget

SCRATCH = Path.home() / ".aether" / "scratch"
SNIP_NAME = "aether_snip_"

def delete_old_snips():
    for path in SCRATCH.glob(f"{SNIP_NAME}*.png"):
        delete_snip(str(path))

def delete_snip(path: str):
    for attempt in range(5):
        try:
            os.remove(path)
            return
        except FileNotFoundError:
            return
        except OSError as e:
            if attempt == 4:
                print(f"Deleting the snip failed: {type(e).__name__}")
            time.sleep(0.2)

class ScreenSnipOverlay(QWidget):
    closed = pyqtSignal()
    save_failed = pyqtSignal()

    def __init__(self, taken_callback, parent=None):
        super().__init__(parent)
        self.taken_callback = taken_callback

        self.setWindowFlags(
            Qt.FramelessWindowHint |
            Qt.WindowStaysOnTopHint |
            Qt.Tool |
            Qt.SubWindow
        )
        self.setAttribute(Qt.WA_TranslucentBackground, True)

        screen = QGuiApplication.primaryScreen()
        self.screenshot = screen.grabWindow(0)

        self.setGeometry(screen.geometry())

        self.start_pos = QPoint()
        self.dragging = False
        self.cropped_rect = QRect()

        self.setCursor(Qt.CrossCursor)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        painter.drawPixmap(0, 0, self.screenshot)

        painter.fillRect(self.rect(), QColor(15, 23, 42, 160))

        if not self.cropped_rect.isNull():
            painter.setCompositionMode(QPainter.CompositionMode_Source)
            painter.drawPixmap(self.cropped_rect, self.screenshot, self.in_pixels(self.cropped_rect))

            painter.setCompositionMode(QPainter.CompositionMode_SourceOver)
            pen = QPen(QColor(0, 240, 255), 2, Qt.SolidLine)
            painter.setPen(pen)
            painter.drawRect(self.cropped_rect)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.start_pos = event.pos()
            self.cropped_rect = QRect()
            self.dragging = True

            self.update()

    def mouseMoveEvent(self, event):
        if self.dragging:
            self.cropped_rect = QRect(self.start_pos, event.pos()).normalized()
            self.update()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self.dragging:
            self.dragging = False
            self.cropped_rect = QRect(self.start_pos, event.pos()).normalized()

            if self.cropped_rect.width() < 10 or self.cropped_rect.height() < 10:
                self.cropped_rect = QRect()
                self.update()
                return

            temp_file = self.save_crop_to_disk()
            self.close()
            if temp_file:
                self.taken_callback(temp_file)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.close()

    def in_pixels(self, area: QRect) -> QRect:
        ratio = self.screenshot.devicePixelRatio()
        left, top = round(area.x() * ratio), round(area.y() * ratio)
        right, bottom = round((area.x() + area.width()) * ratio), round((area.y() + area.height()) * ratio)
        return QRect(left, top, right - left, bottom - top)

    def save_crop_to_disk(self) -> str:
        if not self.cropped_rect.isValid():
            return ""

        cropped_pixmap = self.screenshot.copy(self.in_pixels(self.cropped_rect))

        temp_file = ""
        try:
            SCRATCH.mkdir(parents=True, exist_ok=True)
            handle, temp_file = tempfile.mkstemp(prefix=SNIP_NAME, suffix=".png", dir=SCRATCH)
            os.close(handle)
            if not cropped_pixmap.save(temp_file, "PNG"):
                raise OSError("the picture was not written")
        except OSError as e:
            print(f"Saving the snip failed: {type(e).__name__}")
            if temp_file:
                delete_snip(temp_file)
            self.save_failed.emit()
            return ""
        return temp_file

    def closeEvent(self, event):
        self.screenshot = QPixmap()
        self.closed.emit()
        super().closeEvent(event)
