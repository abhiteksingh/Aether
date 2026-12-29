import math

from PyQt5.QtCore import QRect, QRectF, QSize, Qt, QTimer
from PyQt5.QtGui import QPainter, QPainterPath
from PyQt5.QtWidgets import QApplication, QDialog, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget

from memory import history
from ui.look import CardDialog, CardWindow, CheckBox, CloseButton, GREY, SHADOW, WARNING, allow_name_wrap, layout_height, paint_card
from utils.startup import can_start_with_windows, set_start_with_windows, starts_with_windows


class AetherSpeechBubble(QWidget):
    WIDTH, TAIL = 200, 9
    HEADROOM = 24

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool | Qt.WindowTransparentForInput)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.is_under = False
        self.label = QLabel(self)
        self.label.setTextFormat(Qt.PlainText)
        self.label.setStyleSheet("color: #14191b; font-family: 'Segoe UI'; font-size: 13px;")
        self.label.setWordWrap(True)
        self.label.setAlignment(Qt.AlignCenter)
        self.hide_timer = QTimer(self)
        self.hide_timer.setSingleShot(True)
        self.hide_timer.timeout.connect(self.close)

    def show_text(self, text: str, widget_pos, widget_size, duration_ms=4000):
        text = text.strip()
        first_line = text.split("\n")[0].strip()
        if len(first_line) > 10:
            text = first_line
        if len(text) > 120:
            text = text[:117] + "..."
        self.label.setText(allow_name_wrap(text))
        self.label.ensurePolished()
        height = self.label.heightForWidth(self.WIDTH - 28)
        self.setFixedSize(self.WIDTH + 2 * SHADOW, height + 22 + self.TAIL + 2 * SHADOW)
        self.align_to_widget(widget_pos, widget_size)
        self.show()
        self.raise_()
        self.hide_timer.start(duration_ms)

    def body(self) -> QRect:
        return self.rect().adjusted(SHADOW, SHADOW + (self.TAIL if self.is_under else 0), -SHADOW, -SHADOW - (0 if self.is_under else self.TAIL))

    def align_to_widget(self, widget_pos, widget_size):
        aether = QRect(widget_pos, widget_size).adjusted(0, self.HEADROOM, 0, 0)
        screen = QApplication.desktop().availableGeometry(aether.center())
        height = self.height() - 2 * SHADOW
        self.is_under = aether.top() - height < screen.top()
        top = aether.bottom() + 1 if self.is_under else aether.top() - height
        left = max(screen.left() + 8, min(aether.left() + (aether.width() - self.WIDTH) // 2, screen.right() - 8 - self.WIDTH))
        self.move(left - SHADOW, top - SHADOW)
        self.label.setGeometry(self.body().adjusted(14, 11, -14, -11))
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        body = QRectF(self.body())
        paint_card(painter, body, 16)
        middle = body.center().x()
        edge, tip = (body.top() + 1, body.top() - self.TAIL) if self.is_under else (body.bottom() - 1, body.bottom() + self.TAIL)
        tail = QPainterPath()
        tail.moveTo(middle - 10, edge)
        tail.lineTo(middle, tip)
        tail.lineTo(middle + 10, edge)
        painter.fillPath(tail, Qt.white)


class ClearDataCard(CardDialog):
    WIDTH = 380

    def __init__(self, settings):
        super().__init__(settings)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(12)
        title = QLabel("Clear all data?")
        title.setStyleSheet("font-size: 19px; font-weight: 600;")
        layout.addWidget(title)
        words = QLabel("This permanently deletes your history, reminders, settings and API key. It can't be undone.")
        words.setWordWrap(True)
        layout.addWidget(words)
        layout.addSpacing(6)
        buttons = QHBoxLayout()
        buttons.setSpacing(10)
        self.clear_button = QPushButton("Clear all data")
        self.clear_button.setProperty("danger", True)
        self.clear_button.setAutoDefault(False)
        self.clear_button.clicked.connect(self.accept)
        self.keep_button = QPushButton("Keep it")
        self.keep_button.clicked.connect(self.reject)
        self.keep_button.setDefault(True)
        buttons.addWidget(self.clear_button)
        buttons.addStretch()
        buttons.addWidget(self.keep_button)
        layout.addLayout(buttons)

        self.measure()
        area = QRect(0, 0, self.WIDTH, layout_height(layout, self.WIDTH))
        area.moveCenter(settings.card_area().center())
        self.set_card_area(self.keep_on_screen(area))
        self.keep_button.setFocus()


class AetherSettingsDialog(CardDialog):
    WIDTH = 430

    def __init__(self, parent=None, is_busy=lambda: False):
        super().__init__(parent)
        self.is_busy = is_busy
        self.cleared = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 18, 24, 20)
        layout.setSpacing(8)

        header = QHBoxLayout()
        title = QLabel("Settings")
        title.setStyleSheet("font-size: 19px; font-weight: 600;")
        header.addWidget(title, 1)
        header.addWidget(CloseButton(self.reject))
        layout.addLayout(header)

        self.groq_input = QLineEdit()
        self.groq_input.setEchoMode(QLineEdit.Password)
        self.groq_input.setPlaceholderText("Paste your key here")
        self.budget_input = QLineEdit()
        self.budget_input.setPlaceholderText("50")
        for name, box in (("API key", self.groq_input), ("Daily spending limit, in cents", self.budget_input)):
            label = QLabel(name)
            label.setStyleSheet("font-weight: 600;")
            label.setBuddy(box)
            layout.addWidget(label)
            layout.addWidget(box)
            layout.addSpacing(6)

        self.startup_box = CheckBox("Start Aether when Windows starts")
        self.startup_box.setCursor(Qt.PointingHandCursor)
        layout.addWidget(self.startup_box)
        startup_note = self.small("Reminders only show while Aether is running.")
        layout.addWidget(startup_note)
        for widget in (self.startup_box, startup_note):
            widget.setVisible(can_start_with_windows())

        self.problem = QLabel()
        self.problem.setWordWrap(True)
        self.problem.setStyleSheet(f"color: {WARNING};")
        self.problem.hide()
        layout.addWidget(self.problem)
        layout.addStretch()

        buttons = QHBoxLayout()
        buttons.setSpacing(10)
        self.btn_clear_db = QPushButton("Clear all data")
        self.btn_clear_db.setProperty("danger", True)
        self.btn_clear_db.clicked.connect(self.clear_all_data)
        self.btn_close = QPushButton("Close")
        self.btn_close.setProperty("quiet", True)
        self.btn_close.clicked.connect(self.reject)
        self.btn_save_config = QPushButton("Save")
        self.btn_save_config.clicked.connect(self.save_config_settings)
        self.btn_save_config.setDefault(True)
        buttons.addWidget(self.btn_clear_db)
        buttons.addStretch()
        buttons.addWidget(self.btn_close)
        buttons.addWidget(self.btn_save_config)
        layout.addSpacing(6)
        layout.addLayout(buttons)

        self.load_config_settings()
        self.place()
        self.groq_input.setFocus()

    @staticmethod
    def small(text: str) -> QLabel:
        label = QLabel(text)
        label.setStyleSheet(f"color: {GREY}; font-size: 12px;")
        return label

    def best_size(self) -> QSize:
        self.measure()
        return QSize(self.WIDTH, layout_height(self.layout(), self.WIDTH))

    def place(self):
        size, card = self.best_size(), self.parent()
        if isinstance(card, CardWindow) and card.isVisible():
            area = card.card_area()
            height = max(size.height(), area.height())
            self.set_card_area(self.keep_on_screen(QRect(area.left(), area.bottom() + 1 - height, size.width(), height)))
        else:
            area = QRect(0, 0, size.width(), size.height())
            area.moveCenter(QApplication.primaryScreen().availableGeometry().center())
            self.set_card_area(area)

    def show_problem(self, text: str):
        self.problem.setText(text)
        self.problem.setVisible(bool(text))
        size = self.best_size()
        if size.height() > self.card_area().height():
            self.resize_card(size)

    def load_config_settings(self):
        self.groq_input.setText(history.get_setting("groq_api_key", ""))
        self.budget_input.setText(history.get_setting("daily_token_budget_cents", "50"))
        self.startup_box.setChecked(starts_with_windows())

    def save_config_settings(self):
        groq_key = self.groq_input.text().strip()
        budget_cents = self.budget_input.text().strip() or "50"
        try:
            is_valid = 0 < float(budget_cents) < math.inf
        except ValueError:
            is_valid = False
        if not is_valid:
            self.show_problem("The spending limit must be a number above 0, such as 50.")
            return

        try:
            if history.get_setting("groq_api_key") and not groq_key:
                history.set_setting("key_removed", "yes")
            history.set_setting("groq_api_key", groq_key)
            history.set_setting("daily_token_budget_cents", budget_cents)
        except Exception as e:
            print(f"Error saving config settings: {e}")
            self.show_problem("I couldn't save your settings. Please try again.")
            return

        try:
            if can_start_with_windows():
                set_start_with_windows(self.startup_box.isChecked())
        except OSError as e:
            print(f"Changing the startup setting failed: {e}")
            self.show_problem("Windows didn't let me change the startup setting. The rest is saved.")
            return
        self.accept()

    def clear_all_data(self):
        if self.is_busy():
            self.show_problem("I'm still working on something. Please try again in a moment.")
            return
        self.show_problem("")
        if ClearDataCard(self).exec_() != QDialog.Accepted:
            return
        try:
            history.clear_all_data()
            history.set_setting("key_removed", "yes")
        except Exception as e:
            print(f"Clearing all data failed: {e}")
            self.show_problem("I couldn't clear everything. Please try again.")
            return
        self.cleared = True
        self.reject()
