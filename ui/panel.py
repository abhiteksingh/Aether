import html
import os
import threading
from datetime import datetime
from PyQt5.QtCore import QSize, Qt, pyqtSignal
from PyQt5.QtGui import QColor, QPalette
from PyQt5.QtWidgets import QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QPushButton, QVBoxLayout, QWidget
from memory.history import cancel_reminder, get_recent_tasks, get_upcoming_reminders, restore_reminder
from tasks.file_manager import can_open, open_by_name, open_file
from tasks.open_app import start_app
from tasks.reminder import exact_time, friendly_time, set_reminder
from tasks.search_scrapers import launch_search, open_url_in_browser
from tasks.summarize_file import CAN_READ
from ui.look import CardWindow, CloseButton, Face, GREY, IconButton, LinkRow, MINT, OneLine, Tile, layout_height, scroll_area


def changed_on(timestamp: float, now: datetime = None) -> str:
    try:
        when = datetime.fromtimestamp(timestamp)
    except (OSError, OverflowError, ValueError):
        return "Unknown date"
    days = ((now or datetime.now()).date() - when.date()).days
    return {0: "Today", 1: "Yesterday"}.get(days, f"{when.day} {when:%b %Y}")


def format_relative_time(timestamp_str: str) -> str:
    try:
        dt = datetime.strptime(timestamp_str, "%Y-%m-%d %H:%M:%S")
        now = datetime.now()
        diff = now - dt
        seconds = int(diff.total_seconds())

        if seconds < 60:
            return "Just now"
        elif seconds < 3600:
            mins = seconds // 60
            return f"{mins} min{'s' if mins != 1 else ''} ago"
        elif seconds < 86400:
            hours = seconds // 3600
            return f"{hours} hr{'s' if hours != 1 else ''} ago"
        elif seconds < 172800:
            return "Yesterday"
        else:
            days = seconds // 86400
            return f"{days} days ago"
    except ValueError:
        return timestamp_str.split(" ")[-1] if " " in timestamp_str else timestamp_str


class TaskHistoryItem(QWidget):
    def __init__(self, query: str, response: str, timestamp: str, parent=None):
        super().__init__(parent)
        line = QHBoxLayout(self)
        line.setContentsMargins(0, 0, 0, 0)
        words = " ".join(query.split())
        line.addWidget(OneLine(words[:1].upper() + words[1:], ""), 1)
        when = QLabel(format_relative_time(timestamp))
        when.setStyleSheet(f"color: {GREY}; font-size: 13px;")
        line.addWidget(when)
        tip = f"{query}\n{response[:200]}".strip()
        self.setToolTip("<p>" + html.escape(tip).replace("\n", "<br>") + "</p>")


class ListRow(QWidget):
    def __init__(self, title: str, detail: str, button: str, on_click, tip: str, quiet: bool = False, parent=None):
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 5, 0, 5)
        layout.setSpacing(12)
        text_layout = QVBoxLayout()
        text_layout.setSpacing(1)
        self.title = OneLine(" ".join(title.split()), "font-size: 15px; font-weight: 600;")
        self.detail = OneLine(detail, f"color: {GREY}; font-size: 13px;", Qt.ElideMiddle)
        text_layout.addWidget(self.title)
        text_layout.addWidget(self.detail)
        self.button = QPushButton(button)
        self.button.setProperty("quiet", quiet)
        self.button.setCursor(Qt.PointingHandCursor)
        self.button.clicked.connect(lambda: on_click())
        layout.addLayout(text_layout, 1)
        layout.addWidget(self.button)
        self.setToolTip("<p>" + html.escape(tip).replace("\n", "<br>") + "</p>")


class ReminderRow(ListRow):
    def __init__(self, reminder: dict, when: str, cancelled: bool, on_click, parent=None):
        super().__init__(reminder["message"], when, "Undo" if cancelled else "Cancel", lambda: on_click(reminder),
                         f"{reminder['message']}\n{reminder['details']}".strip(), True, parent)


class NewReminderRow(ListRow):
    def __init__(self, reminder: dict, on_save, parent=None):
        message, when = reminder["message"], exact_time(reminder["when"])
        super().__init__(message, when, "Save", lambda: on_save(reminder), f"{message}\n{when}", parent=parent)
        self.detail.setStyleSheet("font-size: 14px; font-weight: 600;")
        for label in (self.title, self.detail):
            label.setWordWrap(True)


class OpenRow(ListRow):
    failed = pyqtSignal(str)

    def __init__(self, title: str, detail: str, opener, tip: str, button: str = "Open", on_click=None,
                 quiet: bool = False, parent=None):
        self.opener = opener
        super().__init__(title, detail, button, on_click or self.open, tip, quiet, parent)
        self.failed.connect(self.show_problem)

    def open(self):
        threading.Thread(target=self._open, daemon=True).start()

    def _open(self):
        success, message = self.opener()
        if not success:
            try:
                self.failed.emit(message)
            except RuntimeError:
                pass

    def show_problem(self, message: str):
        self.detail.setWordWrap(True)
        self.detail.setText(message)
        self.setToolTip(html.escape(message))


class FileRow(OpenRow):
    def __init__(self, file: dict, on_read=None, quiet: bool = False, parent=None):
        path = file["path"]
        button, on_click = "Open" if can_open(path) else "Show in folder", None
        if on_read and os.path.splitext(path)[1].lower() in CAN_READ:
            button, on_click = "Summarize", lambda: on_read(path)
        super().__init__(file["name"], f"{changed_on(file['modified_time'])}, {os.path.dirname(path)}", lambda: open_file(path), path,
                         button, on_click, quiet, parent)


def _stack(widget: QWidget, space: int) -> QVBoxLayout:
    layout = QVBoxLayout(widget)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(space)
    return layout


class AetherPanel(CardWindow):
    submitted = pyqtSignal(str)
    settings_clicked = pyqtSignal()
    read_clicked = pyqtSignal(str)
    choose_clicked = pyqtSignal()
    snip_clicked = pyqtSignal()
    last_clicked = pyqtSignal()
    reminder_changed = pyqtSignal(dict, bool)
    WIDTH, SIDE = 430, 24

    def __init__(self, parent=None):
        super().__init__(parent)
        self.page = "start"
        self.is_thinking = False
        self.is_unread = False
        self.before_problem = None
        layout = _stack(self, 12)
        layout.setContentsMargins(self.SIDE, 18, self.SIDE, 20)

        header = QHBoxLayout()
        header.setSpacing(8)
        self.back_button = IconButton("back", "Back to the start", self.go_to_start)
        self.face = Face()
        self.heading = QLabel()
        self.heading.setStyleSheet("font-size: 19px; font-weight: 600;")
        header.addWidget(self.back_button)
        header.addWidget(self.face)
        header.addWidget(self.heading, 1)
        header.addWidget(IconButton("more", "Settings", self.settings_clicked.emit))
        header.addWidget(CloseButton(self.close))
        layout.addLayout(header)

        self.response = QWidget()
        self.response_rows = _stack(self.response, 6)
        self.response_label = QLabel()
        self.response_label.setTextFormat(Qt.PlainText)
        self.response_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.response_label.setWordWrap(True)
        self.response_label.setStyleSheet("font-size: 15px;")
        self.response_rows.addWidget(self.response_label)
        self.choose_button = QPushButton("Choose file to summarize")
        self.choose_button.setCursor(Qt.PointingHandCursor)
        self.choose_button.clicked.connect(lambda: self.choose_clicked.emit())
        self.choose_button.hide()
        self.response_rows.addWidget(self.choose_button, 0, Qt.AlignLeft)
        self.response_rows.addStretch()
        self.answer_rows = []
        self.response_scroll = scroll_area(self.response)
        layout.addWidget(self.response_scroll)

        self.start = QWidget()
        start = _stack(self.start, 12)
        title = QLabel("Show me something")
        title.setStyleSheet("font-size: 23px; font-weight: 600;")
        start.addWidget(title)
        tiles = QHBoxLayout()
        tiles.setSpacing(12)
        self.file_tile = Tile("file", "Choose a file", True, self.choose_clicked.emit)
        self.snip_tile = Tile("snip", "Snip", False, self.snip_clicked.emit)
        tiles.addWidget(self.file_tile)
        tiles.addWidget(self.snip_tile)
        start.addLayout(tiles)
        self.next_row = LinkRow("bell", self.show_coming_up)
        start.addWidget(self.next_row)
        layout.addWidget(self.start)

        self.coming_up = QWidget()
        coming_up = _stack(self.coming_up, 8)
        self.no_reminders = QLabel("Nothing yet. Try “remind me tomorrow at 5 pm to pay the fees”.")
        self.no_reminders.setWordWrap(True)
        self.no_reminders.setStyleSheet(f"color: {GREY};")
        self.reminder_rows = []
        self.shown_reminders = None
        self.cancelled = {}
        self.reminders = QWidget()
        self.reminders_layout = _stack(self.reminders, 0)
        self.reminders_layout.addWidget(self.no_reminders)
        self.reminders_layout.addStretch()
        self.reminders_scroll = scroll_area(self.reminders)
        coming_up.addWidget(self.reminders_scroll)
        self.recent_label = QLabel("Recent requests")
        self.recent_label.setStyleSheet("font-size: 15px; font-weight: 600;")
        self.recent_label.setContentsMargins(0, 8, 0, 0)
        coming_up.addWidget(self.recent_label)
        self.history_list = QListWidget()
        self.history_list.setSelectionMode(QListWidget.NoSelection)
        self.history_list.setFocusPolicy(Qt.NoFocus)
        self.history_list.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.history_list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        coming_up.addWidget(self.history_list)
        layout.addWidget(self.coming_up)

        self.last_row = LinkRow("file", self.last_clicked.emit)
        self.last_row.hide()
        layout.addWidget(self.last_row)

        bar = QFrame()
        bar.setObjectName("bar")
        bar.setFixedHeight(50)
        line = QHBoxLayout(bar)
        line.setContentsMargins(0, 0, 7, 0)
        self.input_field = QLineEdit()
        self.input_field.setPlaceholderText("Type a request")
        colours = self.input_field.palette()
        colours.setColor(QPalette.PlaceholderText, QColor("#b9c5c3"))
        self.input_field.setPalette(colours)
        self.input_field.returnPressed.connect(self.submit_command)
        line.addWidget(self.input_field, 1)
        line.addWidget(IconButton("send", "Send", self.submit_command, MINT, 36))
        layout.addWidget(bar)

        self.reload_history()
        self.reload_reminders()
        self.go_to("start")

    def go_to(self, page: str):
        self.page = page
        self.heading.setText("Coming up" if page == "coming up" else "Aether")
        self.back_button.setVisible(page != "start")
        self.face.setVisible(page != "coming up")
        self.start.setVisible(page == "start")
        self.coming_up.setVisible(page == "coming up")
        self.response_scroll.setVisible(page == "answer" or self.before_problem is not None)
        self.fit()

    def go_to_start(self):
        self.response_label.clear()
        self.before_problem = None
        self.is_unread = False
        self.fill_rows([])
        self.go_to("start")

    def show_coming_up(self):
        self.go_to_start()
        self.go_to("coming up")

    def open_again(self):
        if not (self.is_thinking or self.is_unread or self.answer_rows or not self.choose_button.isHidden()):
            self.go_to_start()

    def make_way(self):
        if self.isVisible():
            self.hide()
            self.is_unread = self.page == "answer"

    def forget(self):
        self.input_field.setText("")
        self.set_last("")
        self.go_to_start()

    def set_last(self, name: str):
        self.last_row.set_words(name, "Open it again")
        self.last_row.setVisible(bool(name))
        self.fit()

    def fit(self):
        self.measure()
        inside = self.WIDTH - 2 * self.SIDE
        for area, content, most in ((self.response_scroll, self.response, 330), (self.reminders_scroll, self.reminders, 270)):
            area.setFixedHeight(min(layout_height(content.layout(), inside), most))
        size = QSize(self.WIDTH, layout_height(self.layout(), self.WIDTH))
        if self.aether and not self.was_dragged:
            self.place_beside(self.aether, size)
        else:
            self.resize_card(size)

    def align_to_widget(self, aether: QWidget):
        self.aether = aether
        self.was_dragged = False
        self.fit()

    def set_response(self, text: str):
        clean = text.strip() if text else "Done."
        self.response_label.setText(clean)
        self.before_problem = None
        self.is_unread = not self.isVisible()
        self.fill_rows([])
        self.go_to("answer")

    def show_problem(self, text: str):
        if self.before_problem is None:
            self.before_problem = self.response_label.text()
        self.response_label.setText(text)
        self.is_unread = not self.isVisible()
        self.go_to(self.page)

    def clear_problem(self):
        if self.before_problem is not None:
            self.response_label.setText(self.before_problem)
            self.before_problem = None
            self.is_unread = False
            self.go_to(self.page)

    def show_files(self, files: list[dict], to_read: bool = False, choose: bool = False):
        self.fill_rows([FileRow(file, self.read_clicked.emit if to_read else None, len(files) > 1) for file in files])
        self.choose_button.setVisible(choose)
        self.go_to("answer")

    def fill_rows(self, rows: list[ListRow]):
        self.choose_button.hide()
        for row in self.answer_rows:
            row.hide()
            row.deleteLater()
        self.answer_rows = []
        for row in rows:
            self.add_row(row)

    def add_row(self, row: ListRow):
        if isinstance(row, OpenRow):
            row.failed.connect(lambda: self.fit())
        self.answer_rows.append(row)
        self.response_rows.insertWidget(len(self.answer_rows), row)
        row.show()

    def show_offers(self, offers: list[dict]):
        kinds = {"app": ("App on this PC", start_app), "site": ("Website", open_url_in_browser),
                 "folder": ("Folder", lambda name: open_by_name(name)[:2]),
                 "google": ("Search on Google", launch_search), "youtube": ("Search on YouTube", lambda words: launch_search(words, "youtube")),
                 "amazon": ("Search on Amazon", lambda words: launch_search(words, "amazon"))}
        for offer in offers:
            (kind, name), = offer.items()
            detail, opener = kinds[kind]
            self.add_row(OpenRow(name, detail, lambda opener=opener, name=name: opener(name), name,
                                 "Search" if detail.startswith("Search") else "Open", quiet=len(offers) > 1))
        self.go_to("answer")

    def show_reminder(self, reminder: dict):
        self.add_row(NewReminderRow(reminder, self.save_reminder))
        self.go_to("answer")

    def save_reminder(self, reminder: dict):
        if reminder["when"] <= datetime.now():
            self.set_response("That time has already passed. Please type the reminder again.")
            return
        try:
            answer = set_reminder(reminder["when"], reminder["message"])
        except Exception as e:
            print(f"Saving the reminder failed: {type(e).__name__}")
            self.show_problem("I couldn't save that reminder. Please try again.")
            return
        self.set_response(answer)
        self.reload_reminders()

    def set_status(self, state: str):
        self.is_thinking = state == "thinking"
        if self.is_thinking:
            self.set_response("Thinking…")

    def reload_history(self):
        try:
            tasks = get_recent_tasks(limit=3)
        except Exception as e:
            print(f"Error loading task history: {str(e)}")
            return
        self.history_list.clear()
        for task in tasks:
            item = QListWidgetItem(self.history_list)
            item.setSizeHint(QSize(100, 32))
            self.history_list.setItemWidget(item, TaskHistoryItem(task["query"], task["response"], task["timestamp"]))
        self.history_list.setFixedHeight(32 * len(tasks))
        for widget in (self.recent_label, self.history_list):
            widget.setVisible(bool(tasks))
        self.fit()

    def reload_reminders(self):
        try:
            reminders = get_upcoming_reminders(datetime.now())
        except Exception as e:
            print(f"Loading reminders failed: {e}")
            return
        for reminder in reminders:
            self.cancelled.pop(reminder["id"], None)
        reminders = sorted(reminders + list(self.cancelled.values()), key=lambda r: r["due_at"])
        rows = []
        for reminder in reminders:
            is_cancelled = reminder["id"] in self.cancelled
            when = friendly_time(reminder["due_at"])
            rows.append((reminder, "Cancelled" if is_cancelled else when[0].upper() + when[1:], is_cancelled))
        if rows == self.shown_reminders:
            return
        self.shown_reminders = rows
        for row in self.reminder_rows:
            row.hide()
            row.deleteLater()
        self.reminder_rows = [
            ReminderRow(reminder, when, is_cancelled, self.undo_cancel if is_cancelled else self.cancel_reminder)
            for reminder, when, is_cancelled in rows]
        for position, row in enumerate(self.reminder_rows):
            self.reminders_layout.insertWidget(position, row)
            row.show()
        self.no_reminders.setVisible(not rows)
        coming = [(reminder["message"], when) for reminder, when, is_cancelled in rows if not is_cancelled]
        if coming:
            more = f", and {len(coming) - 1} more" if len(coming) > 1 else ""
            self.next_row.set_words(coming[0][0], coming[0][1] + more)
        else:
            self.next_row.set_words("Nothing coming up", "Your reminders will be here")
        self.fit()

    def cancel_reminder(self, reminder: dict):
        try:
            if cancel_reminder(reminder["id"], datetime.now()):
                self.cancelled[reminder["id"]] = reminder
                self.reminder_changed.emit(reminder, False)
        except Exception as e:
            print(f"Cancelling the reminder failed: {e}")
            self.show_problem("I couldn't cancel that reminder. Please try again.")
            return
        self.clear_problem()
        self.reload_reminders()

    def forget_cancelled(self):
        self.cancelled.clear()
        self.reload_reminders()

    def undo_cancel(self, reminder: dict):
        try:
            restore_reminder(reminder)
        except Exception as e:
            print(f"Saving the reminder again failed: {e}")
            self.show_problem("I couldn't bring that reminder back. Please try again.")
            return
        self.clear_problem()
        self.cancelled.pop(reminder["id"], None)
        self.reminder_changed.emit(reminder, True)
        self.reload_reminders()

    def submit_command(self):
        text = self.input_field.text().strip()
        if text:
            self.input_field.clear()
            self.submitted.emit(text)

    def showEvent(self, event):
        if not event.spontaneous():
            self.is_unread = False
            self.reload_history()
            self.forget_cancelled()
        super().showEvent(event)
