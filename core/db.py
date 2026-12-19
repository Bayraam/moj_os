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


def get_monthly_stats(limit: int = 6):
    with get_conn() as conn:
        return conn.execute(
            """
            SELECT substr(created_at, 1, 7) AS month,
                   COUNT(*) AS count,
                   COALESCE(SUM(amount), 0) AS total
            FROM expenses
            GROUP BY month
            ORDER BY month DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()


def get_day_expenses(day_prefix: str | None = None):
    prefix = day_prefix or datetime.now().strftime("%Y-%m-%d")
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT item, amount, created_at FROM expenses WHERE created_at LIKE ? ORDER BY id DESC",
            (f"{prefix}%",),
        ).fetchall()
        total = sum(row["amount"] for row in rows)
        return rows, total


def get_day_notes(day_prefix: str | None = None, limit: int = 5):
    prefix = day_prefix or datetime.now().strftime("%Y-%m-%d")
    with get_conn() as conn:
        return conn.execute(
            "SELECT id, text, created_at FROM notes WHERE created_at LIKE ? ORDER BY id DESC LIMIT ?",
            (f"{prefix}%", limit),
        ).fetchall()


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


def undo_last_entry():
    with get_conn() as conn:
        expense = conn.execute(
            "SELECT id, item, amount, created_at FROM expenses ORDER BY id DESC LIMIT 1"
        ).fetchone()
        note = conn.execute(
            "SELECT id, text, created_at FROM notes ORDER BY id DESC LIMIT 1"
        ).fetchone()
        task = conn.execute(
            "SELECT id, text, created_at FROM tasks WHERE done = 0 ORDER BY id DESC LIMIT 1"
        ).fetchone()

        candidates = []
        if expense:
            candidates.append((expense["created_at"], expense["id"], "expense", expense))
        if note:
            candidates.append((note["created_at"], note["id"], "note", note))
        if task:
            candidates.append((task["created_at"], task["id"], "task", task))

        if not candidates:
            return None

        # Napomena: created_at je u formatu YYYY-MM-DD HH:MM, pa unosi u istoj minuti mogu imati isti timestamp.
        _, _, kind, row = max(candidates, key=lambda c: (c[0], c[1]))

        if kind == "expense":
            conn.execute("DELETE FROM expenses WHERE id = ?", (row["id"],))
            return f"Obrisan zadnji trosak: {row['item']} - {row['amount']:.2f} KM"
        if kind == "note":
            conn.execute("DELETE FROM notes WHERE id = ?", (row["id"],))
            return f"Obrisana zadnja biljeska: {row['text']}"
        conn.execute("DELETE FROM tasks WHERE id = ?", (row["id"],))
        return f"Obrisana zadnja obaveza #{row['id']}: {row['text']}"


def search_entries(query: str, limit: int = 5):
    pattern = f"%{query.strip()}%"
    with get_conn() as conn:
        tasks = conn.execute(
            "SELECT id, text, done, created_at FROM tasks WHERE text LIKE ? ORDER BY id DESC LIMIT ?",
            (pattern, limit),
        ).fetchall()
        notes = conn.execute(
            "SELECT id, text, created_at FROM notes WHERE text LIKE ? ORDER BY id DESC LIMIT ?",
            (pattern, limit),
        ).fetchall()
        expenses = conn.execute(
            "SELECT id, item, amount, created_at FROM expenses WHERE item LIKE ? ORDER BY id DESC LIMIT ?",
            (pattern, limit),
        ).fetchall()
    return {
        "tasks": tasks,
        "notes": notes,
        "expenses": expenses,
    }


def delete_entry(kind: str, entry_id: int) -> str | None:
    table_map = {
        "biljeska": ("notes", "text"),
        "bilješka": ("notes", "text"),
        "obaveza": ("tasks", "text"),
        "trosak": ("expenses", "item"),
        "trošak": ("expenses", "item"),
    }
    key = kind.strip().lower()
    if key not in table_map:
        return None

    table, label_col = table_map[key]
    with get_conn() as conn:
        row = conn.execute(
            f"SELECT id, {label_col} FROM {table} WHERE id = ?",
            (entry_id,),
        ).fetchone()
        if not row:
            return None
        conn.execute(f"DELETE FROM {table} WHERE id = ?", (entry_id,))
    return f"Obrisano ({key} #{entry_id}): {row[label_col]}"
