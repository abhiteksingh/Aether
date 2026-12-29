import ctypes
import sys
import os
import threading
from datetime import datetime
from pathlib import Path
os.environ["QT_LOGGING_RULES"] = "qt.qpa.fonts=false"

from PyQt5.QtCore import Qt, QThread, pyqtSignal, QObject, QTimer
from PyQt5.QtWidgets import QApplication, QFileDialog


from ui.widget import AetherWidget
from ui.panel import AetherPanel
from utils.sleep_detector import SleepDetector
from brain.agent import AetherBrain

from tasks.open_app import find_apps, start_app
from tasks.file_manager import closest_files, files_named, find_files, open_by_name, user_folders
from tasks.summarize_file import CAN_READ, IMAGE_TYPES, extract_text_from_file
from memory.history import add_task_log, get_due_reminders, init_db
from tasks.search_scrapers import open_url_in_browser
from ui.card import ReminderWindow, ResultCard, SnipCard
from ui.dialogs import AetherSpeechBubble
from ui.screen_snip import ScreenSnipOverlay, delete_old_snips, delete_snip
from ui.sounds import play_sound
from utils.hotkeys import PANEL_KEYS, SNIP_KEYS, Hotkeys


class SleepBridge(QObject):
    sleep_changed = pyqtSignal(bool)

READ_LIMIT = 15000

def summarize_text(brain: AetherBrain, title: str, text: str, task: str) -> dict:
    try:
        result = brain.read_document(text[:READ_LIMIT])
        result.update(title=title, text=text[:READ_LIMIT], cut_short=len(text) > READ_LIMIT,
                      from_picture=task == "screen_snip" or Path(title).suffix.lower() in IMAGE_TYPES)
    except Exception as e:
        print(f"Reading failed: {type(e).__name__}")
        result = {"status": "FAILED", "response": "Something went wrong while I was reading that. Please try again."}
    try:
        add_task_log(task, f"Read {title[0].lower() + title[1:] if task == 'screen_snip' else title}",
                     result.get("summary") or result["response"], result["status"])
    except Exception as e:
        print(f"Error logging to history: {e}")
    return result

class ReadWorker(QThread):
    done = pyqtSignal(dict)

    def __init__(self, brain: AetherBrain, path: str, is_own_snip: bool):
        super().__init__()
        self.brain = brain
        self.path = path
        self.is_own_snip = is_own_snip

    def run(self):
        try:
            success, text = extract_text_from_file(self.path, READ_LIMIT + 1)
        except Exception as e:
            print(f"Reading failed: {type(e).__name__}")
            success, text = False, "Something went wrong while I was reading that. Please try again."
        finally:
            if self.is_own_snip:
                delete_snip(self.path)
        if not success:
            self.done.emit({"status": "FAILED", "response": text})
        elif self.is_own_snip:
            self.done.emit({"status": "SUCCESS", "text": text})
        else:
            self.done.emit(summarize_text(self.brain, Path(self.path).name, text, "summarize_file"))

class SummarizeWorker(QThread):
    done = pyqtSignal(dict)

    def __init__(self, brain: AetherBrain, text: str):
        super().__init__()
        self.brain = brain
        self.text = text

    def run(self):
        self.done.emit(summarize_text(self.brain, "Your snip", self.text, "screen_snip"))

class AskWorker(QThread):
    done = pyqtSignal(str, bool)

    def __init__(self, brain: AetherBrain, text: str, question: str):
        super().__init__()
        self.brain = brain
        self.text = text
        self.question = question

    def run(self):
        try:
            is_ok, answer = self.brain.answer_about(self.text, self.question)
        except Exception as e:
            print(f"Answering failed: {type(e).__name__}")
            is_ok, answer = False, "Something went wrong while I was looking. Please ask again."
        self.done.emit(answer, is_ok)

CHOOSE_FILE = "Choose it below, or drop it on me."
STILL_READING = "I'm still reading the last one. Please try again when it's done."

class CommandProcessorWorker(QThread):
    done = pyqtSignal(dict)

    def __init__(self, brain: AetherBrain, user_input: str):
        super().__init__()
        self.brain = brain
        self.user_input = user_input

    def run(self):
        result = {
            "task_type": "unknown",
            "query": self.user_input,
            "response": "",
            "status": "FAILED"
        }

        try:
            ai_data = self.brain.process_command(self.user_input)

            task = ai_data.get("task", "unknown")
            params = ai_data.get("params", {})
            aether_response = ai_data.get("response", "Sorry, I didn't get that. Please try again.")

            result["task_type"] = task
            result["response"] = aether_response
            result["status"] = ai_data.get("status", "SUCCESS")
            result["choose_file"] = ai_data.get("choose_file", False)
            result["offers"] = ai_data.get("offers", [])

            if result["status"] == "FAILED":
                pass
            elif task == "open_app":
                success, result["response"] = start_app(params["app_name"])
                result["status"] = "SUCCESS" if success else "FAILED"

            elif task == "find_file":
                file_query = params["file_query"]
                if Path(file_query).is_absolute() and file_query.lower() in self.user_input.lower():
                    matches, closest = files_named(file_query), []
                else:
                    matches = find_files(file_query)
                    closest = [] if matches else closest_files(file_query)
                result["files"] = matches or closest
                result["to_read"] = params.get("to_read", False)
                if closest:
                    result["response"] = f"No file name has all of '{file_query}'. Here's what came closest."
                elif not matches and Path(file_query).is_absolute():
                    result["response"] = f"I can't find {file_query}."
                elif not matches:
                    result["response"] = f"I couldn't find {file_query} in your Desktop, Documents, Downloads or Pictures."
                elif len(matches) == 1:
                    result["response"] = "I found it."
                else:
                    result["response"] = f"I found {len(matches)} files." if len(matches) < 5 else "Here are the 5 closest matches."
                result["status"] = "SUCCESS" if result["files"] else "FAILED"
                if result["to_read"] and not result["files"]:
                    result["response"] += " " + CHOOSE_FILE
                    result["choose_file"] = True

            elif task == "open_item":
                success, result["response"], result["files"] = open_by_name(params["name"])
                result["status"] = "SUCCESS" if success else "FAILED"

            elif task == "set_reminder":
                result["reminder"] = params

            elif task == "open_url":
                success, result["response"] = open_url_in_browser(params["url"])
                result["status"] = "SUCCESS" if success else "FAILED"

            elif task not in ("unknown", "screen_snip"):
                result["task_type"] = "unknown"
                result["response"] = "I can't do that one. I can read files and snips, set reminders, and find or open things."
                result["status"] = "FAILED"

        except Exception as e:
            print(f"The command failed: {type(e).__name__}")
            result["response"] = "Something went wrong while I was doing that. Please try again."
            result["status"] = "FAILED"

        try:
            add_task_log(
                task_type=result["task_type"],
                query=result["query"],
                response=result["response"],
                status=result["status"]
            )
        except Exception as db_err:
            print(f"Error logging to history: {db_err}")

        self.done.emit(result)

class AetherCoordinator(QObject):
    def __init__(self):
        super().__init__()

        init_db()
        delete_old_snips()

        self.brain = AetherBrain()

        self.reading = False
        self.card = None
        self.snipping = False
        self.hidden_card = None
        self.reminder_window = None
        self.waiting_result = None

        self.widget = AetherWidget()
        self.panel = AetherPanel()
        self.speech_bubble = AetherSpeechBubble()

        self.widget.clicked.connect(self.toggle_panel)
        self.widget.moved.connect(self.align_panel)
        self.widget.file_dropped.connect(self.read_file)
        self.widget.screen_snip_requested.connect(self.start_screen_snip)
        self.panel.submitted.connect(self.process_command)
        self.panel.settings_clicked.connect(self.open_settings)
        self.panel.reminder_changed.connect(self.on_reminder_changed)
        self.panel.read_clicked.connect(self.read_file)
        self.panel.choose_clicked.connect(self.choose_file)
        self.panel.snip_clicked.connect(self.start_screen_snip)
        self.panel.last_clicked.connect(self.open_last_card)

        self.sleep_bridge = SleepBridge()
        self.sleep_bridge.sleep_changed.connect(self.handle_sleep_changed)
        self.sleep_detector = SleepDetector(self.sleep_bridge.sleep_changed.emit)
        self.sleep_detector.start()

        self.widget.show()
        self.align_panel()

        QTimer.singleShot(1000, self.greet)

        self.active_workers = []
        self.hotkeys = Hotkeys({SNIP_KEYS: self.start_screen_snip, PANEL_KEYS: self.on_panel_shortcut})

        self.reminder_timer = QTimer(self)
        self.reminder_timer.timeout.connect(self.show_due_reminder)
        self.reminder_timer.start(5000)

    def greet(self):
        if not self.brain.groq_client:
            self.widget.change_state("error")
            self.show_speech_bubble("I need an API key for most things. Click me, then the three dots, and add it in Settings.", 8000)
        else:
            self.show_speech_bubble("Hi! Click me, or drop a file on me.", 5000)
        if self.hotkeys.taken:
            self.show_speech_bubble(f"Another app already uses {' and '.join(self.hotkeys.taken)}, so that won't work here. "
                                    "Right-click me instead.", 10000)

    def choose_file(self):
        if self.reading:
            self.show_speech_bubble(STILL_READING, 4000)
            return
        dialog = QFileDialog(self.panel, "Choose a file to summarize", str(user_folders()["downloads"]),
                             f"Files Aether can read ({' '.join('*' + ending for ending in sorted(CAN_READ))})")
        dialog.setFileMode(QFileDialog.ExistingFile)
        dialog.fileSelected.connect(self.read_file)
        dialog.finished.connect(dialog.deleteLater)
        dialog.open()

    def read_file(self, path: str, is_own_snip: bool = False):
        if self.reading:
            if is_own_snip:
                delete_snip(path)
            self.show_speech_bubble(STILL_READING, 4000)
            return
        if not self.panel.choose_button.isHidden():
            self.panel.go_to_start()
        self.reading = True
        self.widget.change_state("active")
        self.show_speech_bubble("Reading your snip." if is_own_snip else f"Reading {os.path.basename(path)}.", 60000)
        worker = ReadWorker(self.brain, path, is_own_snip)
        worker.done.connect(self.on_read)
        self.start_worker(worker)

    def on_read(self, result: dict):
        self.reading = False
        self.panel.reload_history()
        if result["status"] == "FAILED":
            self.show_outcome(False)
            self.panel.show_problem(result["response"])
            self.show_speech_bubble(result["response"], 8000, on_card=True)
            return
        self.show_outcome(True)
        self.panel.clear_problem()
        self.speech_bubble.hide()
        if "summary" in result:
            card = self.result_card(result)
        else:
            card = SnipCard(result["text"])
            card.summarize.connect(lambda: self.summarize_snip(card, result["text"]))
        card.place_beside(self.widget)
        self.replace_card(card)

    def result_card(self, result: dict) -> ResultCard:
        card = ResultCard(result)
        card.asked.connect(lambda question: self.ask_about(card, result["text"], question))
        return card

    def replace_card(self, card):
        in_use = self.card and self.card.isVisible()
        if self.card:
            self.card.close()
        self.card = card
        if self.snipping or (self.widget.asleep and isinstance(card, ResultCard) and not in_use):
            self.hidden_card = card
        else:
            self.panel.make_way()
            card.show()
            card.raise_()

    def open_last_card(self):
        if self.card:
            self.panel.hide()
            self.speech_bubble.hide()
            self.card.place_beside(self.widget)
            self.card.show()
            self.card.raise_()
            self.card.activateWindow()

    def summarize_snip(self, card: SnipCard, text: str):
        self.widget.change_state("active")
        worker = SummarizeWorker(self.brain, text)
        worker.done.connect(lambda result: self.on_summary(card, result))
        self.start_worker(worker)

    def on_summary(self, snip_card: SnipCard, result: dict):
        self.show_outcome(result["status"] != "FAILED")
        self.panel.reload_history()
        if self.card is not snip_card:
            return
        if result["status"] == "FAILED":
            snip_card.show_problem(result["response"])
            return
        card = self.result_card(result)
        card.take_place_of(snip_card)
        if snip_card.isVisible() or self.hidden_card is snip_card:
            self.replace_card(card)
        else:
            self.card = card
            if self.panel.isVisible():
                self.panel.set_last(card.name)

    def ask_about(self, card: ResultCard, text: str, question: str):
        self.widget.change_state("active")
        worker = AskWorker(self.brain, text, question)
        worker.done.connect(lambda answer, is_ok: (card.show_answer(answer), self.show_outcome(is_ok)))
        self.start_worker(worker)

    def start_worker(self, worker: QThread):
        self.active_workers.append(worker)
        worker.done.connect(lambda *_: QTimer.singleShot(1000, lambda: self.safe_remove_worker(worker)))
        worker.start()

    def show_due_reminder(self):
        if self.snipping:
            return
        try:
            due = get_due_reminders(datetime.now())
        except Exception as e:
            print(f"Checking reminders failed: {e}")
            return
        if self.panel.isVisible():
            self.panel.reload_reminders()
        if self.reminder_window and all(r["id"] != self.reminder_window.reminder_id for r in due):
            self.reminder_window.dismiss()
            self.reminder_window = None
        if self.reminder_window:
            self.reminder_window.set_waiting(sum(r["id"] != self.reminder_window.reminder_id for r in due))
        elif due:
            self.reminder_window = ReminderWindow(due[0])
            self.reminder_window.answered.connect(self.on_reminder_answered)
            self.reminder_window.show_in_corner()
            self.reminder_window.set_waiting(len(due) - 1)
            play_sound("reminder")

    def on_reminder_answered(self):
        window, self.reminder_window = self.reminder_window, None
        self.on_reminder_changed({"id": window.reminder_id, "due_at": window.new_time}, bool(window.new_time))
        self.panel.reload_reminders()

    def on_reminder_changed(self, reminder: dict, is_saved: bool):
        if isinstance(self.card, ResultCard):
            self.card.on_reminder_changed(reminder, is_saved)

    def is_blocked(self) -> bool:
        return self.snipping or bool(QApplication.activeModalWidget() or QApplication.activePopupWidget())

    def on_panel_shortcut(self):
        if not self.is_blocked():
            self.toggle_panel()

    def start_screen_snip(self):
        if self.is_blocked():
            return
        if self.reading:
            self.show_speech_bubble(STILL_READING, 4000)
            return
        self.snipping = True
        self.hidden_card = next((card for card in (self.card, self.panel) if card and card.isVisible()), None)
        for window in (self.widget, self.panel, self.speech_bubble, self.hidden_card, self.reminder_window):
            if window:
                window.hide()
        QTimer.singleShot(150, self.launch_screen_snip)

    def launch_screen_snip(self):
        try:
            self.lens_overlay = ScreenSnipOverlay(self.on_snip_taken)
            self.lens_overlay.save_failed.connect(lambda: self.show_speech_bubble(
                "I couldn't save that snip. Check that your disk isn't full, then try again.", 6000))
            self.lens_overlay.closed.connect(self.end_screen_snip)
            self.lens_overlay.show()
            self.lens_overlay.raise_()
            self.lens_overlay.activateWindow()
        except Exception as e:
            print(f"Starting the snip failed: {e}")
            self.end_screen_snip()

    def end_screen_snip(self):
        self.snipping = False
        self.widget.appear()
        if self.hidden_card:
            self.hidden_card.show()
            self.hidden_card = None
        if self.reminder_window:
            self.reminder_window.show()
        self.settle()
        if self.waiting_result:
            result, self.waiting_result = self.waiting_result, None
            self.show_panel()
            self.on_command_finished(result)
            self.panel.is_unread = True

    def on_snip_taken(self, image_path: str):
        self.panel.hide()
        self.read_file(image_path, is_own_snip=True)

    def toggle_panel(self):
        if self.panel.isVisible():
            self.panel.hide()
        elif self.card and self.card.isVisible():
            self.card.hide()
        else:
            self.panel.open_again()
            self.show_panel()
            self.panel.raise_()
            self.panel.activateWindow()
            self.panel.input_field.setFocus()

    def open_settings(self):
        from ui.dialogs import AetherSettingsDialog
        dialog = AetherSettingsDialog(self.panel, is_busy=lambda: any(worker.isRunning() for worker in self.active_workers))
        accepted = dialog.exec_() == AetherSettingsDialog.Accepted
        self.panel.forget_cancelled()
        self.panel.reload_history()
        if dialog.cleared:
            if self.card:
                self.card.close()
                self.card = None
            self.speech_bubble.hide()
            self.panel.forget()
        self.show_due_reminder()
        self.brain.reload_client()
        if dialog.cleared:
            self.show_speech_bubble("All your saved data is cleared.", 4000)
        elif accepted:
            self.show_speech_bubble("Your settings are saved.", 4000)

    def align_panel(self):
        self.panel.align_to_widget(self.widget)
        if self.speech_bubble.isVisible():
            self.speech_bubble.align_to_widget(self.widget.pos(), self.widget.size())

    def handle_sleep_changed(self, is_sleeping: bool):
        if self.snipping:
            return
        if is_sleeping:
            self.widget.change_state("sleep")
            self.panel.make_way()
            self.speech_bubble.hide()
            if self.card and self.card.isVisible():
                self.card.hide()
                self.hidden_card = self.card
        else:
            self.widget.change_state("wake")
            card, self.hidden_card = self.hidden_card, None
            if card and card is self.card and not self.panel.isVisible():
                card.show()

    def process_command(self, text: str):
        if not text.strip():
            return

        self.panel.input_field.setEnabled(False)

        self.panel.set_status("thinking")
        self.widget.change_state("active")

        self.show_panel()
        worker = CommandProcessorWorker(self.brain, text)
        worker.done.connect(self.on_command_finished)
        self.start_worker(worker)

    def show_panel(self):
        if not self.panel.isVisible():
            if self.card:
                self.card.hide()
            self.panel.set_last(self.card.name if self.card else "")
            self.align_panel()
            self.panel.show()

    def safe_remove_worker(self, worker):
        if worker in self.active_workers:
            self.active_workers.remove(worker)

    def on_command_finished(self, result: dict):
        if self.snipping:
            self.waiting_result = result
            return
        self.panel.input_field.setEnabled(True)
        self.panel.input_field.setFocus()

        self.panel.set_status("idle")

        if result.get("status") == "FAILED":
            self.panel.input_field.setText(result["query"])
            self.panel.input_field.selectAll()
        self.show_outcome(result["status"] != "FAILED")

        if result["status"] == "SUCCESS" and result["task_type"] == "screen_snip":
            self.panel.set_response(result["response"])
            self.show_speech_bubble(result["response"], 4000, on_card=True)
            QTimer.singleShot(300, self.start_screen_snip)
            return

        resp = result.get("response", "")
        if resp:
            self.panel.set_response(resp)
            if result.get("files") or result.get("choose_file"):
                self.panel.show_files(result.get("files", []), result.get("to_read", False), result.get("choose_file", False))
            if result.get("offers"):
                self.panel.show_offers(result["offers"])
            if result.get("reminder"):
                self.panel.show_reminder(result["reminder"])
            self.panel.reload_reminders()
            if not self.widget.asleep:
                self.show_speech_bubble(resp, 6000, on_card=True)
        self.panel.reload_history()

    def show_outcome(self, is_ok: bool):
        if self.reading:
            return
        if self.snipping:
            self.widget.relax()
        elif is_ok:
            self.widget.change_state("ready")
            QTimer.singleShot(4000, self.settle)
        else:
            self.widget.change_state("error")

    def settle(self):
        if not self.snipping and getattr(self.widget, "current_state", "") == "ready":
            self.widget.change_state("idle")

    def show_speech_bubble(self, text: str, duration_ms=4500, on_card=False):
        if on_card and self.panel.isVisible():
            self.speech_bubble.hide()
            return
        self.speech_bubble.show_text(text, self.widget.pos(), self.widget.size(), duration_ms)
        if self.reminder_window:
            self.reminder_window.raise_()

    def clean_up(self):
        self.hotkeys.release()
        delete_old_snips()
        self.sleep_detector.stop()
        self.widget.release_video()
        self.speech_bubble.close()

MUTEX_NAME = "AetherCompanion"
ERROR_ALREADY_EXISTS = 183

def already_running() -> bool:
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW(None, False, MUTEX_NAME)
    return ctypes.get_last_error() == ERROR_ALREADY_EXISTS

def main():
    if already_running():
        print("Another instance of Aether is already running. Exiting...")
        sys.exit(0)

    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling)
    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv)

    app.setQuitOnLastWindowClosed(False)

    coordinator = AetherCoordinator()
    threading.Thread(target=find_apps, args=("",), daemon=True).start()

    app.aboutToQuit.connect(coordinator.clean_up)

    sys.exit(app.exec_())

if __name__ == "__main__":
    main()
