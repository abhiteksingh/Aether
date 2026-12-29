import os
import sys
import tempfile
import unittest
from unittest.mock import patch

os.environ["USERPROFILE"] = tempfile.mkdtemp()
os.environ["PYTHON_DOTENV_DISABLED"] = "1"
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import cv2
import numpy as np
from PyQt5.QtCore import QRect, Qt
from PyQt5.QtGui import QColor, QImage, QPixmap
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication

from ui.screen_snip import ScreenSnipOverlay
from ui.widget import AetherWidget, cut_out_robot
from utils.config import AETHER_IDLE_MP4

qt_app = QApplication.instance() or QApplication([])


class RobotTests(unittest.TestCase):
    def test_cut_out_robot_has_no_black_edge(self):
        video = cv2.VideoCapture(str(AETHER_IDLE_MP4))
        frame = video.read()[1]
        video.release()
        robot = cut_out_robot(frame, 232)
        self.assertEqual(robot.height(), 232)
        self.assertEqual(robot.pixelColor(0, 0).alpha(), 0)
        edge = [robot.pixelColor(x, y) for x in range(robot.width()) for y in range(robot.height())]
        edge = [colour.value() for colour in edge if 30 < colour.alpha() < 230]
        self.assertGreater(len(edge), 200)
        self.assertLess(sum(value < 100 for value in edge) / len(edge), 0.05)

    def test_the_black_face_stays_solid(self):
        frame = np.zeros((1920, 1080, 3), np.uint8)
        frame[600:1200, 300:800] = 230
        frame[800:900, 450:650] = 0
        robot = cut_out_robot(frame, 186)
        middle = robot.pixelColor(round(550 * 186 / 1265), round((850 - 310) * 186 / 1265))
        self.assertEqual((middle.alpha(), middle.lightness()), (255, 0))


class MoodTests(unittest.TestCase):
    def setUp(self):
        for name in ("play_sound", "AnimationCacheLoader.start"):
            stand_in = patch(f"ui.widget.{name}")
            stand_in.start()
            self.addCleanup(stand_in.stop)
        self.aether = AetherWidget()
        self.addCleanup(self.aether.close)

    def test_an_old_error_does_not_cut_the_next_mood_short(self):
        self.aether.trigger_error(30)
        self.aether.change_state("ready")
        QTest.qWait(80)
        self.assertEqual(self.aether.current_state, "ready")

    def test_an_error_still_ends_by_itself(self):
        self.aether.trigger_error(30)
        QTest.qWait(80)
        self.assertEqual(self.aether.current_state, "idle")

    def test_a_long_wait_does_not_end_a_later_error(self):
        self.aether.start_processing(30)
        self.aether.trigger_error(500)
        QTest.qWait(80)
        self.assertEqual(self.aether.current_state, "error")

    def test_a_quick_answer_still_shows_him_thinking(self):
        for answer, seen in (("ready", "ready"), ("error", "error"), ("idle", "idle")):
            with self.subTest(answer), patch("ui.widget.THINKING_TURN", 120):
                self.aether.relax()
                self.aether.change_state("active")
                self.aether.change_state(answer)
                self.assertEqual(self.aether.current_state, "processing")
                QTest.qWait(220)
                self.assertEqual(self.aether.current_state, seen)

    def test_new_work_keeps_him_thinking(self):
        with patch("ui.widget.THINKING_TURN", 60):
            self.aether.change_state("active")
            self.aether.change_state("ready")
            self.aether.change_state("active")
            QTest.qWait(150)
            self.assertEqual(self.aether.current_state, "processing")
            self.aether.change_state("sleep")
            self.aether.change_state("wake")
            QTest.qWait(150)
            self.assertEqual(self.aether.current_state, "processing")

    def test_moods_fade_and_stay_solid(self):
        def plain(colour):
            image = QImage(10, 10, QImage.Format_ARGB32_Premultiplied)
            image.fill(QColor(colour))
            return QPixmap.fromImage(image)

        self.aether.animations_cache = {"idle": [plain("#ffffff")], "error": [plain("#000000")]}
        self.aether.load_sprite()
        for _ in range(10):
            self.aether.play_video_frame()
        self.aether.trigger_error()
        greys = []
        for _ in range(6):
            self.aether.play_video_frame()
            shown = self.aether.label.pixmap().toImage().pixelColor(5, 5)
            self.assertGreaterEqual(shown.alpha(), 253)
            greys.append(shown.lightness())
        self.assertEqual(greys, sorted(greys, reverse=True))
        self.assertTrue(150 < greys[0] < 255 and greys[-1] == 0, greys)


class ScalingTests(unittest.TestCase):
    def test_no_row_or_column_is_lost_at_an_edge(self):
        overlay = ScreenSnipOverlay(None)
        self.addCleanup(overlay.close)
        overlay.screenshot = QPixmap(100, 100)
        for ratio, area, pixels in ((1.0, QRect(1, 1, 13, 13), QRect(1, 1, 13, 13)), (1.25, QRect(1, 1, 13, 13), QRect(1, 1, 17, 17)),
                                    (1.5, QRect(3, 3, 11, 11), QRect(4, 4, 17, 17))):
            overlay.screenshot.setDevicePixelRatio(ratio)
            self.assertEqual(overlay.in_pixels(area), pixels)

    def test_a_snip_has_exactly_the_selected_area(self):
        for ratio in (1.0, 1.25, 1.5):
            with self.subTest(ratio=ratio):
                overlay = ScreenSnipOverlay(None)
                self.addCleanup(overlay.close)
                picture = QImage(1000, 1000, QImage.Format_RGB32)
                picture.fill(Qt.white)
                area = QRect(100, 60, 200, 120)
                for y in range(round(60 * ratio), round(180 * ratio)):
                    for x in range(round(100 * ratio), round(300 * ratio)):
                        picture.setPixelColor(x, y, Qt.red)
                overlay.screenshot = QPixmap.fromImage(picture)
                overlay.screenshot.setDevicePixelRatio(ratio)
                overlay.cropped_rect = area
                saved = QImage(overlay.save_crop_to_disk())
                self.assertEqual((saved.width(), saved.height()), (200 * ratio, 120 * ratio))
                for corner in [(0, 0), (saved.width() - 1, saved.height() - 1)]:
                    self.assertEqual(saved.pixelColor(*corner), QColor(Qt.red))


if __name__ == "__main__":
    unittest.main()
