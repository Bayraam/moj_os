from datetime import datetime
import sqlite3
from zoneinfo import ZoneInfo
from core.config import BASE_DIR

TZ = ZoneInfo("Europe/Sarajevo")
DB_PATH = BASE_DIR / "data" / "reminders.db"


def init_reminders_db() -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS reminders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                text TEXT NOT NULL,
                due_at TEXT NOT NULL,
                sent INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            )
            """
        )


def add_reminder(text: str, due_at: datetime) -> int:
    init_reminders_db()
    due_iso = due_at.astimezone(TZ).isoformat()
    now_iso = datetime.now(TZ).isoformat()
    with sqlite3.connect(DB_PATH) as conn:
        cur = conn.execute(
            "INSERT INTO reminders (text, due_at, sent, created_at) VALUES (?, ?, 0, ?)",
            (text, due_iso, now_iso),
        )
        return int(cur.lastrowid)


def list_pending_reminders(limit: int = 10) -> list[tuple[int, str, str]]:
    init_reminders_db()
    with sqlite3.connect(DB_PATH) as conn:
        rows = conn.execute(
            "SELECT id, text, due_at FROM reminders WHERE sent = 0 ORDER BY due_at ASC LIMIT ?",
            (limit,),
        ).fetchall()
    return [(int(r[0]), str(r[1]), str(r[2])) for r in rows]


def pop_due_reminders() -> list[tuple[int, str, str]]:
    init_reminders_db()
    now_iso = datetime.now(TZ).isoformat()
    with sqlite3.connect(DB_PATH) as conn:
        rows = conn.execute(
            "SELECT id, text, due_at FROM reminders WHERE sent = 0 AND due_at <= ? ORDER BY due_at ASC",
            (now_iso,),
        ).fetchall()
        ids = [int(r[0]) for r in rows]
        if ids:
            placeholders = ",".join("?" for _ in ids)
            conn.execute(f"UPDATE reminders SET sent = 1 WHERE id IN ({placeholders})", ids)
    return [(int(r[0]), str(r[1]), str(r[2])) for r in rows]
