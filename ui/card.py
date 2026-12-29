from datetime import date, datetime, timedelta

from PyQt5.QtCore import pyqtSignal, QDate, QRect, QSize, Qt, QTimer
from PyQt5.QtWidgets import (QApplication, QFrame, QHBoxLayout, QLabel, QLineEdit,
                             QPlainTextEdit, QPushButton, QVBoxLayout, QWidget)

from memory.history import add_reminder, delete_reminder, move_reminder
from tasks.reminder import REMIND_AT, friendly_time, reminder_times
from ui.look import CardWindow, Choice, CloseButton, DayPicker, GREY, LINE, MenuButton, WARNING, allow_name_wrap, layout_height, new_menu, scroll_area
from ui.sounds import play_sound

def _label(text: str, style: str = "") -> QLabel:
    label = QLabel()
    label.setTextFormat(Qt.PlainText)
    label.setText(text)
    label.setWordWrap(True)
    label.setTextInteractionFlags(Qt.TextSelectableByMouse)
    label.setStyleSheet(style)
    return label

def _friendly_day(day: date) -> str:
    return f"{day:%a} {day.day} {day:%b %Y}"


def _heading(text: str) -> QLabel:
    label = _label(allow_name_wrap(text), "font-size: 19px; font-weight: 600;")
    label.setTextInteractionFlags(Qt.NoTextInteraction)
    return label


def _header(title: QWidget, on_close, tip: str = "Close (Esc)") -> QHBoxLayout:
    line = QHBoxLayout()
    line.addWidget(title, 1)
    line.addWidget(CloseButton(on_close, tip), 0, Qt.AlignTop)
    return line


def _column(widget: QWidget | None = None, *margins: int) -> QVBoxLayout:
    layout = QVBoxLayout(widget) if widget else QVBoxLayout()
    layout.setContentsMargins(*(margins or (0, 0, 0, 0)))
    layout.setSpacing(8)
    return layout


class DateRow(QFrame):
    def __init__(self, found: dict, source: str, parent=None):
        super().__init__(parent)
        self.found = found
        self.source = source
        self.day = None
        self.reminder_id = None
        self.is_saved = False

        line = QHBoxLayout(self)
        line.setContentsMargins(0, 12, 6, 12)
        line.setSpacing(14)
        self.tile = QLabel()
        self.tile.setAlignment(Qt.AlignCenter)
        self.tile.setFixedSize(50, 56)
        self.tile.setStyleSheet("background: #dff4ef; border-radius: 13px;")
        line.addWidget(self.tile, 0, Qt.AlignTop)
        layout = _column()
        layout.setSpacing(4)
        line.addLayout(layout, 1)

        top = QHBoxLayout()
        top.addWidget(_label(found["what"], "font-size: 15px; font-weight: 600;"), 1)
        self.date_label = QLabel()
        self.date_label.setStyleSheet(f"color: {GREY};")
        top.addWidget(self.date_label, 0, Qt.AlignTop)
        layout.addLayout(top)
        layout.addWidget(_label(f"“{found['quote']}”"))
        self.day_label = _label("")
        layout.addWidget(self.day_label)
        self.lines = layout

        self.controls = controls = QHBoxLayout()
        controls.setSpacing(8)
        controls.setContentsMargins(0, 4, 0, 0)
        self.day_choice = Choice()
        self.day_picker = DayPicker()
        self.time_choice = Choice()
        self.button = QPushButton("Remind me")
        self.button.clicked.connect(self.on_button)
        for choice in (self.day_choice, self.day_picker, self.time_choice):
            choice.setMinimumWidth(60)
            controls.addWidget(choice, 1)
        controls.addStretch()
        controls.addWidget(self.button)
        layout.addLayout(controls)

        days = found["days"]
        if len(days) == 1:
            self.set_day(days[0])
        elif days:
            self.say(f"{found['when']} can mean more than one day. Which one is it?")
            self.day_choice.addItem("Choose the day", None)
            for day in days:
                self.day_choice.addItem(_friendly_day(day), day)
            self.day_choice.currentIndexChanged.connect(lambda: self.set_day(self.day_choice.currentData()))
            self.set_day(None)
        else:
            self.say(f"It says “{found['when']}”. Which day is that?")
            no_day_picked = QDate.currentDate().addDays(-1)
            self.day_picker.setCalendarPopup(True)
            self.day_picker.setDisplayFormat("d MMM yyyy")
            self.day_picker.setMinimumDate(no_day_picked)
            self.day_picker.setSpecialValueText("Choose the day")
            self.day_picker.setDate(no_day_picked)
            self.day_picker.dateChanged.connect(
                lambda picked: self.set_day(picked.toPyDate() if picked > no_day_picked else None))
            self.set_day(None)

    def say(self, text: str, style: str = ""):
        self.day_label.setText(text)
        self.day_label.setStyleSheet(style)
        self.day_label.setVisible(bool(text))

    def set_day(self, day: date | None):
        self.day = day
        self.tile.setText(f"<div style='font-size:20px; font-weight:600'>{day.day}</div><div style='font-size:12px'>{day:%b}</div>" if day else
                          "<div style='font-size:20px; font-weight:600'>?</div>")
        self.date_label.setText(_friendly_day(day) if day else "")
        self.time_choice.clear()
        for label, when in reminder_times(day, datetime.now()) if day else []:
            self.time_choice.addItem(label, when)
        self.button.setEnabled(self.time_choice.count() > 0)
        if len(self.found["days"]) == 1 or day:
            self.say("" if self.button.isEnabled() else "This day has already passed.", f"color: {GREY};")
        self.show_controls()

    def show_controls(self):
        days = self.found["days"]
        self.day_choice.setVisible(len(days) > 1 and not self.is_saved)
        self.day_picker.setVisible(not days and not self.is_saved)
        self.time_choice.setVisible(self.time_choice.count() > 0 and not self.is_saved)
        self.button.setVisible(self.button.isEnabled() or len(days) != 1)

    def on_button(self):
        try:
            if self.is_saved:
                self.undo()
            else:
                self.save()
        except Exception as e:
            print(f"Saving the reminder failed: {e}")
            self.say("I couldn't save that change. Please try again.", f"color: {WARNING};")

    def save(self):
        when = self.time_choice.currentData()
        if when <= datetime.now():
            self.set_day(self.day)
            return
        details = f"{_friendly_day(self.day)}\n“{self.found['quote']}”\nFrom: {self.source}"
        self.reminder_id = add_reminder(self.found["what"], when, details, self.reminder_id)
        self.show_saved(f"I'll remind you {friendly_time(when)}.")

    def undo(self):
        delete_reminder(self.reminder_id)
        self.show_not_saved()

    def show_saved(self, text: str):
        self.is_saved = True
        self.controls.insertWidget(0, self.day_label, 1)
        self.say(text, "background: #d6f3e8; color: #0d5642; font-size: 12px; border-radius: 12px; padding: 0 8px; min-height: 36px;")
        self.set_button("Undo", True)

    def show_not_saved(self):
        self.is_saved = False
        self.lines.insertWidget(self.lines.count() - 1, self.day_label)
        self.say("")
        self.set_button("Remind me", False)

    def set_button(self, text: str, quiet: bool):
        self.button.setText(text)
        self.button.setProperty("quiet", quiet)
        self.button.setStyleSheet("")
        self.show_controls()


class SnipCard(CardWindow):
    summarize = pyqtSignal()

    def __init__(self, text: str, parent=None):
        super().__init__(parent)
        self.name = "Your snip"
        layout = _column(self, 24, 20, 24, 20)
        layout.setSpacing(12)
        layout.addLayout(_header(_heading("Your snip"), self.close))
        self.text = QPlainTextEdit()
        self.text.setPlainText(text)
        self.text.setReadOnly(True)
        self.text.setMinimumHeight(60)
        layout.addWidget(self.text, 1)
        self.note = _label("", f"color: {WARNING};")
        self.note.hide()
        layout.addWidget(self.note)
        buttons = QHBoxLayout()
        self.copy_button = QPushButton("Copy text")
        self.copy_button.setProperty("quiet", True)
        self.copy_button.clicked.connect(self.on_copy)
        self.summarize_button = QPushButton("Summarize")
        self.summarize_button.clicked.connect(self.on_summarize)
        buttons.addStretch()
        buttons.addWidget(self.copy_button)
        buttons.addWidget(self.summarize_button)
        layout.addLayout(buttons)

    def place_beside(self, aether: QWidget):
        words = self.text.fontMetrics().boundingRect(QRect(0, 0, 340, 9999), Qt.TextWordWrap, self.text.toPlainText())
        super().place_beside(aether, QSize(430, 186 + max(60, min(words.height() + 30, 280))))

    def on_copy(self):
        QApplication.clipboard().setText(self.text.toPlainText())
        self.show_note("Copied.")

    def on_summarize(self):
        self.summarize_button.setEnabled(False)
        self.show_note("Reading it now.")
        self.summarize.emit()

    def show_problem(self, text: str):
        self.summarize_button.setEnabled(True)
        self.show_note(text)

    def show_note(self, text: str):
        def room() -> int:
            return 0 if self.note.isHidden() else self.note.heightForWidth(382) + self.layout().spacing()
        before = room()
        self.note.setText(text)
        self.note.show()
        self.set_card_area(self.keep_on_screen(self.card_area().adjusted(0, 0, 0, room() - before)))


class ResultCard(CardWindow):
    asked = pyqtSignal(str)
    LEFT, RIGHT, SINGLE, TALLEST = 366, 466, 430, 560

    def __init__(self, result: dict, parent=None):
        super().__init__(parent)
        self.name = result["title"]
        self.rows = [DateRow(found, result["title"]) for found in result["dates"]]
        pages = QHBoxLayout(self)
        pages.setContentsMargins(0, 0, 0, 0)
        pages.setSpacing(0)

        left = QWidget()
        layout = _column(left, 24, 22, 24, 16)
        title = _heading(result["title"])
        if self.rows:
            layout.addWidget(title)
        else:
            layout.addLayout(_header(title, self.close))
        self.words = QWidget()
        words = _column(self.words, 0, 0, 6, 0)
        words.setSpacing(12)
        words.addWidget(_label(result["summary"], "font-size: 15px;"))
        for note in self.notes(result):
            words.addWidget(_label(note, f"color: {WARNING};"))
        question_line = QHBoxLayout()
        self.asked_label = _label("", "background: #a8e4dc; border-radius: 14px; padding: 6px 12px;")
        question_line.addStretch()
        question_line.addWidget(self.asked_label)
        words.addLayout(question_line)
        self.answer = _label("", "font-size: 15px;")
        for label in (self.asked_label, self.answer):
            label.hide()
        words.addWidget(self.answer)
        words.addStretch()
        self.words_scroll = scroll_area(self.words)
        layout.addWidget(self.words_scroll, 1)
        layout.addSpacing(4)
        ask_line = QHBoxLayout()
        self.question = QLineEdit()
        self.question.setPlaceholderText("Ask about this")
        self.question.returnPressed.connect(self.on_ask)
        self.ask_button = QPushButton("Ask")
        self.ask_button.clicked.connect(self.on_ask)
        ask_line.addWidget(self.question)
        ask_line.addWidget(self.ask_button)
        layout.addLayout(ask_line)
        layout.addWidget(_label("I can miss dates, so check the original for anything important.", f"color: {GREY}; font-size: 12px;"))
        pages.addWidget(left, self.LEFT)
        self.left, self.right = left, None

        if self.rows:
            self.left_page = self.LEFT
            left.setFixedWidth(self.LEFT)
            self.right = QWidget()
            layout = _column(self.right, 24, 16, 14, 12)
            layout.addLayout(_header(_heading("Dates"), self.close))
            self.dates = QWidget()
            dates = _column(self.dates)
            dates.setSpacing(0)
            for number, row in enumerate(self.rows):
                row.setObjectName("row")
                if number:
                    row.setStyleSheet(f"#row {{ border-top: 1px solid {LINE}; }}")
                dates.addWidget(row)
            dates.addStretch()
            layout.addWidget(scroll_area(self.dates), 1)
            pages.addWidget(self.right, 1)

    def on_reminder_changed(self, reminder: dict, is_saved: bool):
        for row in self.rows:
            if row.reminder_id == reminder["id"]:
                if is_saved:
                    row.show_saved(f"I'll remind you {friendly_time(reminder['due_at'])}.")
                else:
                    row.show_not_saved()

    @staticmethod
    def notes(result: dict) -> list[str]:
        notes = []
        if not result["dates"]:
            notes.append("I didn't find any dates to remember.")
        if result["left_out"]:
            notes.append("I left out something I couldn't match to the text, so check the original for other dates.")
        if result["missed"]:
            more = len(result["missed"]) - 8
            notes.append("The text also has these dates. Check if they matter:\n" + "\n".join(result["missed"][:8])
                         + (f"\nand {more} more" if more > 0 else ""))
        if result["dates"] and result.get("from_picture"):
            notes.append("I read this from a picture. In a table, a date can end up beside the wrong item, so check each one.")
        if result["cut_short"]:
            notes.append("This is long, so I only read the first part. Later dates may be missing.")
        return notes

    def best_size(self) -> QSize:
        def tall(page: QWidget, width: int, scrolled: QWidget) -> int:
            margins = page.layout().contentsMargins()
            inner = width - margins.left() - margins.right()
            rest = page.layout().heightForWidth(width) - page.layout().itemAt(1).widget().sizeHint().height()
            return rest + scrolled.layout().heightForWidth(inner)

        self.measure()
        width = self.LEFT + self.RIGHT if self.rows else self.SINGLE
        height = tall(self.left, self.LEFT if self.rows else self.SINGLE, self.words)
        if self.rows:
            height = max(height, tall(self.right, self.RIGHT, self.dates))
        return QSize(width, max(260, min(height, self.TALLEST)))

    def place_beside(self, aether: QWidget):
        super().place_beside(aether, self.best_size())

    def take_place_of(self, card: CardWindow):
        self.aether, self.aside = card.aether, card.aside
        if self.rows:
            self.place_beside(card.aether)
        else:
            self.set_card_area(self.keep_on_screen(QRect(card.card_area().topLeft(), self.best_size())))

    def on_ask(self):
        question = self.question.text().strip()
        if question and self.ask_button.isEnabled():
            self.ask_button.setEnabled(False)
            self.asked_label.setText(question)
            self.asked_label.ensurePolished()
            self.asked_label.setFixedWidth(min(280, self.asked_label.fontMetrics().horizontalAdvance(question) + 34))
            self.asked_label.show()
            self.question.setText("")
            self.show_text("Let me check.")
            self.asked.emit(question)

    def show_answer(self, text: str):
        self.ask_button.setEnabled(True)
        self.show_text(text)

    def show_text(self, text: str):
        self.answer.setText(text)
        self.answer.show()
        area = self.card_area()
        height = self.best_size().height()
        if height > area.height():
            self.set_card_area(self.keep_on_screen(area.adjusted(0, area.height() - height, 0, 0)))
        QTimer.singleShot(0, lambda: self.words_scroll.ensureWidgetVisible(self.answer))


class ReminderWindow(CardWindow):
    answered = pyqtSignal()
    WIDTH, SIDE, TALLEST = 360, 24, 300

    def __init__(self, reminder: dict, parent=None):
        super().__init__(parent)
        self.reminder_id = reminder["id"]
        self.has_answer = False
        self.new_time = None
        self.waiting = 0
        self.setWindowTitle("Aether reminder")
        self.setAttribute(Qt.WA_ShowWithoutActivating)

        layout = _column(self, self.SIDE, 18, self.SIDE, 22)
        layout.setSpacing(12)
        kind = QLabel("Reminder")
        kind.setStyleSheet(f"color: {GREY};")
        layout.addLayout(_header(kind, self.close, "Remind me in 10 minutes"))
        self.words = QWidget()
        words = _column(self.words)
        words.addWidget(_label(reminder["message"], "font-size: 21px; font-weight: 600;"))
        if reminder["due_at"] < datetime.now() - timedelta(minutes=5):
            words.addWidget(_label(f"This was due {friendly_time(reminder['due_at'])}.", f"color: {WARNING};"))
        if reminder["details"]:
            words.addWidget(_label(reminder["details"], f"color: {GREY};"))
        self.words_scroll = scroll_area(self.words)
        layout.addWidget(self.words_scroll)
        self.waiting_note = _label("", f"color: {WARNING};")
        self.problem = _label("", f"color: {WARNING};")
        for note in (self.waiting_note, self.problem):
            note.hide()
            layout.addWidget(note)
        buttons = QHBoxLayout()
        buttons.setSpacing(10)
        self.done_button = QPushButton("Done")
        self.done_button.clicked.connect(lambda: self.finish(None))
        self.later_button = MenuButton("Later")
        self.later_button.setProperty("quiet", True)
        menu = new_menu(self.later_button)
        menu.addAction("In 10 minutes", lambda: self.finish(datetime.now() + timedelta(minutes=10)))
        menu.addAction("In 1 hour", lambda: self.finish(datetime.now() + timedelta(hours=1)))
        menu.addAction("Tomorrow at 9 am", lambda: self.finish(
            datetime.combine(date.today() + timedelta(days=1), REMIND_AT)))
        self.later_button.setMenu(menu)
        buttons.addWidget(self.done_button, 1)
        buttons.addWidget(self.later_button, 1)
        layout.addLayout(buttons)

    def best_size(self) -> QSize:
        self.measure()
        self.words_scroll.setFixedHeight(min(layout_height(self.words.layout(), self.WIDTH - 2 * self.SIDE), self.TALLEST))
        return QSize(self.WIDTH, layout_height(self.layout(), self.WIDTH))

    def show_in_corner(self):
        size, screen = self.best_size(), QApplication.primaryScreen().availableGeometry()
        self.set_card_area(self.keep_on_screen(QRect(screen.right() - self.WIDTH - 20, screen.bottom() - size.height() - 240, size.width(), size.height())))
        self.show()

    def keyPressEvent(self, event):
        event.ignore()

    def set_waiting(self, count: int):
        if count > self.waiting:
            play_sound("reminder")
        if count != self.waiting:
            self.waiting = count
            self.show_note(self.waiting_note, f"{count} more waiting after this one." if count else "")

    def show_note(self, note: QLabel, text: str):
        note.setText(text)
        note.setVisible(bool(text))
        self.resize_card(self.best_size())

    def finish(self, new_time: datetime | None):
        if self.has_answer:
            return
        try:
            if new_time:
                move_reminder(self.reminder_id, new_time)
            else:
                delete_reminder(self.reminder_id)
        except Exception as e:
            print(f"Saving the reminder answer failed: {e}")
            self.show_note(self.problem, "I couldn't save that. Please try again.")
            return
        self.has_answer = True
        self.new_time = new_time
        self.answered.emit()
        self.close()

    def dismiss(self):
        self.has_answer = True
        self.close()

    def closeEvent(self, event):
        self.finish(datetime.now() + timedelta(minutes=10))
        if self.has_answer:
            super().closeEvent(event)
        else:
            event.ignore()
