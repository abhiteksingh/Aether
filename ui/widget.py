import os
import math
import time
from PyQt5.QtCore import Qt, QEasingCurve, QPoint, QRect, pyqtSignal, QTimer, QThread, QVariantAnimation
from PyQt5.QtGui import QPainter, QPixmap, QIcon, QMouseEvent, QImage
from PyQt5.QtWidgets import QApplication, QWidget, QLabel, QVBoxLayout, QSystemTrayIcon, QAction
from utils.config import (
    AETHER_ICON_ICO, AETHER_IDLE_MP4, AETHER_READY_MP4, AETHER_PROCESSING_MP4, AETHER_ERROR_MP4
)
from ui.look import new_menu
from ui.sounds import play_sound
from utils.hotkeys import PANEL_KEYS, SNIP_KEYS

try:
    import cv2
    import numpy as np
    HAS_VIDEO_DEPENDENCIES = True
except ImportError:
    HAS_VIDEO_DEPENDENCIES = False


ROBOT_AREA = slice(310, 1575)
ROBOT_HEIGHT = 186
THINKING_TURN = 825
THINKING_LIMIT = 60000
DRAG_DISTANCE = 6
MOOD_VIDEOS = {"idle": AETHER_IDLE_MP4, "ready": AETHER_READY_MP4, "processing": AETHER_PROCESSING_MP4, "error": AETHER_ERROR_MP4}
FADE_STEP = 0.2

def cut_out_robot(frame, height: int) -> QImage:
    robot = frame[ROBOT_AREA]
    robot = cv2.resize(robot, (robot.shape[1] // 2, robot.shape[0] // 2), interpolation=cv2.INTER_AREA)
    _, bright = cv2.threshold(np.max(robot, axis=2), 4, 255, cv2.THRESH_BINARY)
    bright = cv2.morphologyEx(bright, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    outlines, _ = cv2.findContours(bright, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    body = np.zeros_like(bright)
    cv2.drawContours(body, [line for line in outlines if cv2.contourArea(line) > 100], -1, 255, cv2.FILLED)
    body = cv2.erode(body, np.ones((3, 3), np.uint8))

    size = (round(robot.shape[1] * height / robot.shape[0]), height)
    small = cv2.resize(cv2.bitwise_and(robot, robot, mask=body), size, interpolation=cv2.INTER_AREA)
    alpha = cv2.resize(body, size, interpolation=cv2.INTER_AREA)
    pixels = np.dstack([np.minimum(small, alpha[:, :, None]), alpha])
    return QImage(pixels.tobytes(), size[0], height, size[0] * 4, QImage.Format_ARGB32_Premultiplied).copy()


class AnimationCacheLoader(QThread):
    state_loaded = pyqtSignal(str, list)

    def __init__(self, height: int):
        super().__init__()
        self.height = height

    def run(self):
        if not HAS_VIDEO_DEPENDENCIES:
            return

        for state, path in MOOD_VIDEOS.items():
            if not path.exists():
                continue

            frames = []
            try:
                cap = cv2.VideoCapture(str(path))
                if not cap.isOpened():
                    continue

                while True:
                    ret, frame = cap.read()
                    if not ret or frame is None:
                        break

                    frames.append(cut_out_robot(frame, self.height))

                cap.release()
            except Exception as e:
                print(f"Error loading animation state '{state}': {e}")
                continue

            self.state_loaded.emit(state, frames)


class AetherWidget(QWidget):
    clicked = pyqtSignal()
    moved = pyqtSignal()
    file_dropped = pyqtSignal(str)
    screen_snip_requested = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)

        self.setWindowFlags(
            Qt.FramelessWindowHint |
            Qt.WindowStaysOnTopHint |
            Qt.Tool
        )
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)

        self.setAcceptDrops(True)

        self.drag_position = QPoint()

        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(0, 0, 0, 0)

        self.label = QLabel(self)
        self.label.setAlignment(Qt.AlignCenter)
        self.layout.addWidget(self.label)

        self.widget_size = 200
        self.setFixedSize(self.widget_size, self.widget_size)

        self.base_x = 0
        self.base_y = 0

        self.home = None
        self.walk = QVariantAnimation(self)
        self.walk.setDuration(260)
        self.walk.setEasingCurve(QEasingCurve.InOutQuad)
        self.walk.valueChanged.connect(self.stand_at)
        self.walk.finished.connect(self.arrive)

        self.current_state = "idle"
        self.dragging = False

        self.bob_angle = 0.0

        self.bob_timer = QTimer(self)
        self.bob_timer.timeout.connect(self.bob_aether)
        self.bob_timer.start(40)

        self.cap = None
        self.video_timer = QTimer(self)
        self.video_timer.timeout.connect(self.play_video_frame)
        self.pixel_ratio = max(screen.devicePixelRatio() for screen in QApplication.screens())
        self.frame = None
        self.old_frame = None
        self.fade = 1.0

        self.mood_timer = QTimer(self)
        self.mood_timer.setSingleShot(True)
        self.mood_timer.timeout.connect(self.relax)

        self.next_mood = None
        self.thinking_since = 0.0
        self.turn_timer = QTimer(self)
        self.turn_timer.setSingleShot(True)
        self.turn_timer.timeout.connect(self.stop_thinking)

        self.animations_cache = {}
        self.current_frame_idx = 0

        self.load_sprite()

        self.cache_loader = AnimationCacheLoader(round(ROBOT_HEIGHT * self.pixel_ratio))
        self.cache_loader.state_loaded.connect(self.on_state_loaded)
        self.cache_loader.start()

        self.asleep = False
        self.setup_tray()

        self.resize_and_position()

        self.setWindowOpacity(0.95)
        self.setCursor(Qt.PointingHandCursor)

    def on_state_loaded(self, state: str, q_images: list):
        pixmaps = []
        for img in q_images:
            pixmaps.append(self.as_pixmap(img))
        self.animations_cache[state] = pixmaps

        if state == self.current_state:
            self.load_sprite()

    def set_mood(self, state: str):
        self.mood_timer.stop()
        self.turn_timer.stop()
        self.current_state = state
        self.load_sprite()

    def load_sprite(self):
        self.current_frame_idx = 0
        self.release_video()
        if self.frame is not None:
            self.old_frame, self.fade = self.frame, 0.0
        self.label.setStyleSheet("")
        self.label.setText("")
        self.label.setFixedSize(self.widget_size, self.widget_size)

        if self.current_state in self.animations_cache:
            self.video_timer.start(33)
            return

        path = MOOD_VIDEOS[self.current_state]
        if HAS_VIDEO_DEPENDENCIES and path.exists():
            self.cap = cv2.VideoCapture(str(path))
            if self.cap.isOpened():
                self.video_timer.start(33)
                return
            self.release_video()
        self.load_fallback_sprite()

    def next_frame(self) -> QPixmap | None:
        frames = self.animations_cache.get(self.current_state)
        if frames:
            self.current_frame_idx = (self.current_frame_idx + 1) % len(frames)
            return frames[self.current_frame_idx]
        if not self.cap:
            return None
        ok, frame = self.cap.read()
        if not ok:
            self.cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
            ok, frame = self.cap.read()
        return self.as_pixmap(cut_out_robot(frame, round(ROBOT_HEIGHT * self.pixel_ratio))) if ok else None

    def as_pixmap(self, image: QImage) -> QPixmap:
        pixmap = QPixmap.fromImage(image)
        pixmap.setDevicePixelRatio(self.pixel_ratio)
        return pixmap

    def play_video_frame(self):
        frame = self.next_frame()
        if frame is None:
            self.release_video()
            self.load_fallback_sprite()
            return
        if self.old_frame is not None:
            self.fade = min(1.0, self.fade + FADE_STEP)
            mixed = QPixmap(frame.size())
            mixed.setDevicePixelRatio(self.pixel_ratio)
            mixed.fill(Qt.transparent)
            painter = QPainter(mixed)
            painter.drawPixmap(0, 0, self.old_frame)
            painter.setCompositionMode(QPainter.CompositionMode_Source)
            painter.setOpacity(self.fade)
            painter.drawPixmap(0, 0, frame)
            painter.end()
            frame = mixed
            if self.fade == 1.0:
                self.old_frame = None
        self.frame = frame
        self.label.setPixmap(frame)

    def release_video(self):
        self.video_timer.stop()
        if self.cap:
            self.cap.release()
            self.cap = None

    def closeEvent(self, event):
        if hasattr(self, "cache_loader") and self.cache_loader.isRunning():
            self.cache_loader.terminate()
            self.cache_loader.wait()
        self.release_video()
        super().closeEvent(event)

    def load_fallback_sprite(self):
        color = "#00f0ff" if self.current_state == "ready" else "#f59e0b" if self.current_state == "processing" else "#ff3333" if self.current_state == "error" else "#10b981"
        orb_size = self.widget_size - 40
        self.label.setStyleSheet(f"""
            background-color: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {color}, stop:1 #0f172a);
            border: 2px solid #00f0ff;
            border-radius: {int(orb_size / 2)}px;
            color: #ffffff;
            font-weight: bold;
            font-family: 'Segoe UI';
            font-size: 13px;
        """)
        self.label.setText("Ready" if self.current_state == "ready" else "Working" if self.current_state == "processing" else "Error" if self.current_state == "error" else "DeskBud")
        self.label.setAlignment(Qt.AlignCenter)
        self.label.setFixedSize(orb_size, orb_size)

    def resize_and_position(self):
        screen = QApplication.primaryScreen().geometry()

        x = screen.width() - self.width() - 50
        y = screen.height() - self.height() - 80

        self.base_x = x
        self.base_y = y
        self.move(x, y)

    def setup_tray(self):
        self.tray_icon = QSystemTrayIcon(self)

        if os.path.exists(str(AETHER_ICON_ICO)):
            self.tray_icon.setIcon(QIcon(str(AETHER_ICON_ICO)))
        else:
            self.tray_icon.setIcon(QIcon())

        self.tray_menu = tray_menu = new_menu()
        wake_action = QAction("Open or close the card", self)
        wake_action.triggered.connect(self.clicked.emit)

        exit_action = QAction("Exit Aether", self)
        exit_action.triggered.connect(self.close_app)

        tray_menu.addAction(wake_action)
        tray_menu.addSeparator()
        tray_menu.addAction(exit_action)

        self.tray_icon.setContextMenu(tray_menu)
        self.tray_icon.show()
        self.tray_icon.activated.connect(self.on_tray_activated)

    def on_tray_activated(self, reason):
        if reason == QSystemTrayIcon.Trigger:
            self.clicked.emit()

    def close_app(self):
        self.tray_icon.hide()
        QApplication.quit()

    def bob_aether(self):
        if not self.dragging and (self.current_state == "idle" or self.current_state == "ready"):
            self.bob_angle += 0.08
            offset = int(math.sin(self.bob_angle) * 5)
            self.move(self.base_x, self.base_y + offset)

    def home_area(self) -> QRect:
        return QRect(self.home or QPoint(self.base_x, self.base_y), self.size())

    def step_aside(self, spot: QPoint):
        self.home = self.home_area().topLeft()
        self.walk_to(spot)

    def go_home(self):
        if self.home is not None:
            self.walk_to(self.home)

    def arrive(self):
        if self.home == QPoint(self.base_x, self.base_y):
            self.home = None

    def walk_to(self, spot: QPoint):
        self.walk.stop()
        self.walk.setStartValue(QPoint(self.base_x, self.base_y))
        self.walk.setEndValue(spot)
        self.walk.start()

    def stand_at(self, spot: QPoint):
        self.base_x, self.base_y = spot.x(), spot.y()
        self.move(spot)

    def start_processing(self, duration_ms=None):
        if self.current_state == "processing":
            self.turn_timer.stop()
            return

        self.set_mood("processing")
        self.thinking_since = time.monotonic()

        play_sound("thinking")

        self.mood_timer.start(duration_ms if duration_ms is not None else THINKING_LIMIT)

    def trigger_ready_state(self):
        self.set_mood("ready")
        play_sound("ready")

    def relax(self):
        if self.current_state == "idle":
            return

        self.set_mood("idle")

        self.setWindowOpacity(0.95)

        play_sound("relax")

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
            self.change_state("ready")
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragLeaveEvent(self, event):
        self.change_state("idle")

    def dropEvent(self, event):
        urls = event.mimeData().urls()
        if urls:
            file_path = urls[0].toLocalFile()
            if file_path:
                self.change_state("idle")
                self.file_dropped.emit(file_path)
                event.acceptProposedAction()
        else:
            self.change_state("idle")

    def mousePressEvent(self, event: QMouseEvent):
        if event.button() == Qt.LeftButton:
            self.drag_start_pos = event.globalPos()
            self.drag_position = event.globalPos() - self.frameGeometry().topLeft()
            self.dragging = True
            event.accept()
        elif event.button() == Qt.RightButton:
            self.show_context_menu(event.globalPos())

    def mouseMoveEvent(self, event: QMouseEvent):
        if event.buttons() == Qt.LeftButton and self.dragging:
            new_pos = event.globalPos() - self.drag_position
            self.walk.stop()
            if (event.globalPos() - self.drag_start_pos).manhattanLength() >= DRAG_DISTANCE:
                self.home = None
            self.move(new_pos)

            self.base_x = new_pos.x()
            self.base_y = new_pos.y()

            self.moved.emit()
            event.accept()

    def mouseReleaseEvent(self, event: QMouseEvent):
        if event.button() == Qt.LeftButton:
            self.dragging = False
            self.base_x = self.x()
            self.base_y = self.y()

            if hasattr(self, "drag_start_pos"):
                distance = (event.globalPos() - self.drag_start_pos).manhattanLength()
                if distance < DRAG_DISTANCE:
                    self.clicked.emit()
            else:
                self.clicked.emit()

            event.accept()

    def mouseDoubleClickEvent(self, event: QMouseEvent):
        if event.button() == Qt.LeftButton:
            event.accept()

    def enterEvent(self, event):
        self.setWindowOpacity(1.0)
        super().enterEvent(event)

    def leaveEvent(self, event):
        if self.current_state == "idle":
            self.setWindowOpacity(0.95)
        super().leaveEvent(event)

    def show_context_menu(self, pos):
        menu = new_menu(self)
        menu.addAction(f"Open or close the card\t{PANEL_KEYS}", self.clicked.emit)
        menu.addAction("Relax" if self.current_state == "ready" else "Look happy", self.toggle_ready_force)
        menu.addAction(f"Snip the screen\t{SNIP_KEYS}", self.screen_snip_requested.emit)
        menu.addSeparator()
        menu.addAction("Exit Aether", self.close_app)
        menu.exec_(pos)
        menu.deleteLater()

    def toggle_ready_force(self):
        if self.current_state != "ready":
            self.trigger_ready_state()
        else:
            self.relax()

    def appear(self):
        if not self.asleep:
            self.show()

    def change_state(self, state: str):
        if state == "sleep":
            self.asleep = True
            self.hide()
            return
        if state == "wake":
            self.asleep = False
        self.appear()
        if self.current_state == "processing" and state == "wake":
            return
        if self.current_state == "processing" and state in ("idle", "ready", "error"):
            self.next_mood = state
            thought_for = round((time.monotonic() - self.thinking_since) * 1000)
            self.turn_timer.start(THINKING_TURN - thought_for % THINKING_TURN)
            return
        if state in ("idle", "wake"):
            self.relax()
        elif state == "active":
            self.start_processing()
        elif state == "ready":
            self.trigger_ready_state()
        elif state == "error":
            self.trigger_error()

    def stop_thinking(self):
        {"idle": self.relax, "ready": self.trigger_ready_state, "error": self.trigger_error}[self.next_mood]()

    def trigger_error(self, duration_ms=2500):
        self.set_mood("error")

        play_sound("error")

        self.mood_timer.start(duration_ms)
