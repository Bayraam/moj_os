import sqlite3
from datetime import datetime
from core.config import DB_PATH


def get_conn():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with get_conn() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                text TEXT NOT NULL,
                done INTEGER DEFAULT 0,
                created_at TEXT NOT NULL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS expenses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                item TEXT NOT NULL,
                amount REAL NOT NULL,
                created_at TEXT NOT NULL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS notes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                text TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        """)


def add_task(text: str, created_at: str | None = None) -> int:
    ts = created_at or datetime.now().strftime("%Y-%m-%d %H:%M")
    with get_conn() as conn:
        cur = conn.execute(
            "INSERT INTO tasks (text, created_at) VALUES (?, ?)",
            (text, ts),
        )
        return cur.lastrowid


def get_open_tasks():
    with get_conn() as conn:
        return conn.execute(
            "SELECT id, text, created_at FROM tasks WHERE done = 0 ORDER BY id ASC"
        ).fetchall()


def add_expense(item: str, amount: float, created_at: str | None = None):
    ts = created_at or datetime.now().strftime("%Y-%m-%d %H:%M")
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO expenses (item, amount, created_at) VALUES (?, ?, ?)",
            (item, amount, ts),
        )


def get_month_expenses(month_prefix: str | None = None):
    prefix = month_prefix or datetime.now().strftime("%Y-%m")
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT item, amount, created_at FROM expenses WHERE created_at LIKE ? ORDER BY id DESC",
            (f"{prefix}%",),
        ).fetchall()
        total = sum(row["amount"] for row in rows)
        return rows, total


def add_note(text: str, created_at: str | None = None):
    ts = created_at or datetime.now().strftime("%Y-%m-%d %H:%M")
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO notes (text, created_at) VALUES (?, ?)",
            (text, ts),
        )


def complete_task(task_id: int) -> bool:
    with get_conn() as conn:
        cur = conn.execute(
            "UPDATE tasks SET done = 1 WHERE id = ? AND done = 0",
            (task_id,),
        )
        return cur.rowcount > 0



def get_recent_notes(limit: int = 5):
    with get_conn() as conn:
        return conn.execute(
            "SELECT id, text, created_at FROM notes ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
