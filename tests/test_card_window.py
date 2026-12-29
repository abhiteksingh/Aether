import os
import sys
import tempfile
import unittest
from datetime import date, timedelta
from unittest.mock import MagicMock, patch

os.environ["USERPROFILE"] = tempfile.mkdtemp()
os.environ["PYTHON_DOTENV_DISABLED"] = "1"
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PyQt5.QtCore import QPoint, QPointF, QRect, QSize, Qt
from PyQt5.QtGui import QWheelEvent
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication

from memory import history
from ui.card import DateRow, ResultCard, SnipCard
from ui.look import place_card, SHADOW
from ui.widget import AetherWidget

qt_app = QApplication.instance() or QApplication([])
SOON = date.today() + timedelta(days=30)


def book(dates=1, **changes):
    found = {"what": "Fees", "quote": "Fees are due", "when": "soon", "days": [SOON]}
    return ResultCard({"title": "fees.pdf", "summary": "Pay.", "dates": [found] * dates, "left_out": 0, "missed": [], "cut_short": False, **changes})


class PlaceTests(unittest.TestCase):
    def test_a_card_is_on_the_screen_and_never_covers_aether(self):
        screens = {"1366 x 768": QRect(0, 0, 1366, 728), "at 125%": QRect(0, 0, 1092, 566), "this PC": QRect(0, 0, 1536, 912),
                   "taskbar on the left": QRect(60, 0, 1306, 768), "second screen": QRect(-1920, 40, 1920, 1000)}
        for name, screen in screens.items():
            for size in (QSize(430, 260), QSize(832, 403), QSize(832, 560)):
                for x in range(screen.left(), screen.right() - 199, 50):
                    for y in (screen.top(), screen.top() + 200, screen.bottom() - 199):
                        with self.subTest(screen=name, width=size.width(), x=x, y=y):
                            card, spot = place_card(size, QRect(x, y, 200, 200), screen)
                            aether = QRect(spot, QSize(200, 200))
                            self.assertTrue(screen.contains(card))
                            self.assertTrue(screen.contains(aether))
                            self.assertFalse(card.intersects(aether))
                            self.assertEqual(card.width(), size.width())

    def test_aether_only_moves_when_there_is_no_room(self):
        screen = QRect(0, 0, 1536, 912)
        for x, moves in [(1286, False), (0, False), (668, True)]:
            aether = QRect(x, 600, 200, 200)
            self.assertEqual(place_card(QSize(832, 400), aether, screen)[1] != aether.topLeft(), moves)
        self.assertEqual(place_card(QSize(430, 300), QRect(668, 600, 200, 200), screen)[1], QPoint(668, 600))

    def test_a_card_too_big_for_the_screen_is_made_smaller(self):
        screen = QRect(0, 0, 800, 480)
        card, _ = place_card(QSize(832, 560), QRect(600, 280, 200, 200), screen)
        self.assertTrue(screen.contains(card))


class StepAsideTests(unittest.TestCase):
    def setUp(self):
        for name in ("play_sound", "AnimationCacheLoader.start"):
            stand_in = patch(f"ui.widget.{name}")
            stand_in.start()
            self.addCleanup(stand_in.stop)
        self.aether = AetherWidget()
        self.addCleanup(self.aether.close)
        self.aether.stand_at(QPoint(300, 200))

    def spot(self):
        QTest.qWait(330)
        return QPoint(self.aether.base_x, self.aether.base_y)

    def open_with(self, spot):
        card = book()
        card.aether, card.aside = self.aether, spot
        self.addCleanup(card.close)
        card.show()
        return card

    def test_he_steps_aside_and_comes_back(self):
        card = self.open_with(QPoint(590, 200))
        self.assertEqual(self.spot(), QPoint(590, 200))
        card.hide()
        self.assertEqual(self.spot(), QPoint(300, 200))
        card.show()
        self.assertEqual(self.spot(), QPoint(590, 200))
        card.close()
        self.assertEqual(self.spot(), QPoint(300, 200))

    def test_replacing_a_card_keeps_his_own_place(self):
        first = self.open_with(QPoint(590, 200))
        self.spot()
        self.assertEqual(self.aether.home_area().topLeft(), QPoint(300, 200))
        first.close()
        second = self.open_with(QPoint(500, 200))
        self.assertEqual(self.spot(), QPoint(500, 200))
        second.close()
        self.assertEqual(self.spot(), QPoint(300, 200))

    def test_he_stays_where_the_user_drags_him(self):
        card = self.open_with(QPoint(590, 200))
        self.spot()
        QTest.mousePress(self.aether, Qt.LeftButton, pos=QPoint(100, 100))
        moved = MagicMock()
        moved.buttons.return_value = Qt.LeftButton
        moved.globalPos.return_value = self.aether.drag_start_pos + QPoint(-90, 40)
        self.aether.mouseMoveEvent(moved)
        QTest.mouseRelease(self.aether, Qt.LeftButton, pos=QPoint(100, 100))
        chosen = self.spot()
        self.assertNotEqual(chosen, QPoint(590, 200))
        card.close()
        self.assertEqual(self.spot(), chosen)


class CardWindowTests(unittest.TestCase):
    def shown(self, card):
        self.addCleanup(card.close)
        card.set_card_area(QRect(QPoint(30, 30), card.best_size() if isinstance(card, ResultCard) else QSize(430, 300)))
        card.show()
        return card

    def test_escape_closes_every_card(self):
        for card in (book(), book(0), SnipCard("Hello")):
            self.shown(card)
            QTest.keyClick(card, Qt.Key_Escape)
            self.assertFalse(card.isVisible())

    def test_only_a_file_with_dates_opens_like_a_book(self):
        self.assertGreater(book(1).best_size().width(), 800)
        self.assertLess(book(0).best_size().width(), 450)

    def test_three_dates_fit_without_scrolling_and_many_stay_on_the_screen(self):
        card = book(3)
        size = card.best_size()
        card.resize(size)
        needed = card.dates.layout().heightForWidth(card.RIGHT - 38)
        self.assertLess(needed, size.height() - 50)
        self.assertLessEqual(book(20).best_size().height(), card.TALLEST)

    def test_scrolling_the_dates_never_changes_a_reminder_time(self):
        row = self.shown(book(3)).rows[0]
        before = row.time_choice.currentIndex()
        self.assertGreater(row.time_choice.count(), 1)
        for turn in (-120, 120):
            middle = QPointF(row.time_choice.rect().center())
            wheel = QWheelEvent(middle, middle, QPoint(), QPoint(0, turn), Qt.NoButton, Qt.NoModifier, Qt.NoScrollPhase, False)
            QApplication.sendEvent(row.time_choice, wheel)
            self.assertEqual(row.time_choice.currentIndex(), before)

    def test_after_saving_only_undo_is_left(self):
        history.clear_all_data()
        row = self.shown(book()).rows[0]
        row.button.click()
        self.assertEqual((row.time_choice.isVisible(), row.button.text(), row.day_label.isVisible()), (False, "Undo", True))
        row.button.click()
        self.assertEqual((row.time_choice.isVisible(), row.button.text(), row.day_label.isVisible()), (True, "Remind me", False))

    def test_a_past_day_chosen_for_an_unclear_date_says_so(self):
        past = date.today() - timedelta(days=5)
        row = DateRow({"what": "Fees", "quote": "q", "when": "03/02", "days": [past, SOON]}, "a.pdf")
        row.day_choice.setCurrentIndex(1)
        self.assertIn("already passed", row.day_label.text())
        row.day_choice.setCurrentIndex(2)
        self.assertEqual((row.day_label.text(), row.button.isEnabled()), ("", True))

    def test_the_question_stays_above_its_answer(self):
        card = self.shown(book())
        card.question.setText("Where do I pay?")
        card.on_ask()
        card.show_answer("At the office. " * 60)
        qt_app.processEvents()
        self.assertEqual(card.asked_label.text(), "Where do I pay?")
        self.assertLess(card.asked_label.y(), card.answer.y())
        self.assertLessEqual(card.card_area().height(), card.TALLEST)
        self.assertGreater(card.words_scroll.verticalScrollBar().maximum(), 0)

    def test_a_note_on_a_snip_never_covers_its_words_or_buttons(self):
        card = self.shown(SnipCard("Fees are due."))
        words = card.text.height()
        for note in ("Copied.", "I can't reach Groq. Please check your internet connection, and then click Summarize again."):
            card.show_note(note)
            qt_app.processEvents()
            self.assertGreaterEqual(card.text.height(), words - 1)
            self.assertGreaterEqual(card.note.height(), card.note.heightForWidth(card.note.width()))
            self.assertLessEqual(card.summarize_button.geometry().bottom() + 1, card.height() - SHADOW - 20)

    def test_a_long_file_name_does_not_make_the_card_wider(self):
        card = self.shown(book(0, title="Hostel_fee_notice_for_second_year_students_2026-27_final_version_signed_by_the_office.pdf"))
        self.assertLess(card.card_area().width(), 450)


if __name__ == "__main__":
    unittest.main()
