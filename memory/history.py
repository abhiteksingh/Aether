import secrets
import sqlite3
from datetime import datetime
from utils.config import DB_PATH
from utils.security import encrypt_string, decrypt_string

def get_connection():
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS task_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            task_type TEXT NOT NULL,
            query BLOB NOT NULL,
            response BLOB NOT NULL,
            timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
            status TEXT NOT NULL
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS config_settings (
            key TEXT PRIMARY KEY,
            value BLOB NOT NULL
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS reminders (
            id INTEGER PRIMARY KEY,
            message BLOB NOT NULL,
            details BLOB NOT NULL,
            due_at TEXT NOT NULL
        )
    """)

    conn.commit()
    conn.close()

def safe_decrypt(data) -> str:
    if not data:
        return ""
    if isinstance(data, bytes):
        try:
            return decrypt_string(data)
        except (OSError, UnicodeDecodeError):
            try:
                return data.decode('utf-8')
            except UnicodeDecodeError:
                return str(data)
    return str(data)

def add_task_log(task_type: str, query: str, response: str, status: str = "SUCCESS"):
    init_db()

    conn = get_connection()
    cursor = conn.cursor()

    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    enc_query = encrypt_string(query)
    enc_response = encrypt_string(response)

    cursor.execute("""
        INSERT INTO task_history (task_type, query, response, timestamp, status)
        VALUES (?, ?, ?, ?, ?)
    """, (task_type, enc_query, enc_response, now, status))

    conn.commit()
    conn.close()

REMOVED_TASK_TYPES = ("timeline", "open_timeline", "clipboard_history", "draft_text", "delete_file",
                      "screen_record", "volume_control", "workspace_launch")

def get_recent_tasks(limit: int = 10):
    init_db()

    conn = get_connection()
    cursor = conn.cursor()
    placeholders = ", ".join("?" * len(REMOVED_TASK_TYPES))
    cursor.execute(f"""
        SELECT query, response, timestamp
        FROM task_history 
        WHERE task_type NOT IN ({placeholders})
        ORDER BY timestamp DESC, id DESC
        LIMIT ?
    """, (*REMOVED_TASK_TYPES, limit))

    rows = cursor.fetchall()
    conn.close()

    history_list = []
    for r in rows:
        history_list.append({
            "query": safe_decrypt(r["query"]),
            "response": safe_decrypt(r["response"]),
            "timestamp": r["timestamp"]
        })
    return history_list


def get_setting(key: str, default: str = "") -> str:
    init_db()
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT value FROM config_settings WHERE key = ?", (key,))
    row = cursor.fetchone()
    conn.close()

    if row:
        return safe_decrypt(row["value"])
    return default

def set_setting(key: str, value: str):
    init_db()
    conn = get_connection()
    cursor = conn.cursor()
    enc_val = encrypt_string(value)
    cursor.execute("""
        INSERT INTO config_settings (key, value)
        VALUES (?, ?)
        ON CONFLICT(key) DO UPDATE SET value=excluded.value
    """, (key, enc_val))
    conn.commit()
    conn.close()


def _run(sql: str, params: tuple) -> int:
    init_db()
    conn = get_connection()
    try:
        changed = conn.execute(sql, params).rowcount
        conn.commit()
        return changed
    finally:
        conn.close()

def add_reminder(message: str, due_at: datetime, details: str = "", reminder_id: int = None) -> int:
    if reminder_id is None:
        reminder_id = secrets.randbits(62)
    _run("INSERT OR REPLACE INTO reminders (id, message, details, due_at) VALUES (?, ?, ?, ?)",
         (reminder_id, encrypt_string(message), encrypt_string(details), due_at.isoformat(timespec="seconds")))
    return reminder_id

def restore_reminder(reminder: dict):
    _run("INSERT OR IGNORE INTO reminders (id, message, details, due_at) VALUES (?, ?, ?, ?)",
         (reminder["id"], encrypt_string(reminder["message"]), encrypt_string(reminder["details"]),
          reminder["due_at"].isoformat(timespec="seconds")))

def move_reminder(reminder_id: int, due_at: datetime):
    _run("UPDATE reminders SET due_at = ? WHERE id = ?", (due_at.isoformat(timespec="seconds"), reminder_id))

def delete_reminder(reminder_id: int):
    _run("DELETE FROM reminders WHERE id = ?", (reminder_id,))

def cancel_reminder(reminder_id: int, now: datetime) -> bool:
    return _run("DELETE FROM reminders WHERE id = ? AND due_at > ?", (reminder_id, now.isoformat(timespec="seconds"))) > 0

def _read_reminders(condition: str, now: datetime) -> list[dict]:
    init_db()
    conn = get_connection()
    try:
        rows = conn.execute(f"SELECT id, message, details, due_at FROM reminders WHERE {condition} ORDER BY due_at",
                            (now.isoformat(timespec="seconds"),)).fetchall()
    finally:
        conn.close()
    return [{"id": row["id"], "message": safe_decrypt(row["message"]), "details": safe_decrypt(row["details"]),
             "due_at": datetime.fromisoformat(row["due_at"])} for row in rows]

def get_due_reminders(now: datetime) -> list[dict]:
    return _read_reminders("due_at <= ?", now)

def get_upcoming_reminders(now: datetime) -> list[dict]:
    return _read_reminders("due_at > ?", now)

def clear_all_data():
    init_db()
    key_removed = encrypt_string("yes")
    conn = get_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        names = [r["name"] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'")]
        for name in names:
            conn.execute('DELETE FROM config_settings' if name == "config_settings" else f'DROP TABLE "{name}"')
        conn.execute("INSERT INTO config_settings (key, value) VALUES ('key_removed', ?)", (key_removed,))
        conn.commit()
    finally:
        conn.close()
