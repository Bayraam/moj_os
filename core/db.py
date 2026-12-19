import re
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
        conn.execute("""
            CREATE TABLE IF NOT EXISTS activity_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                kind TEXT NOT NULL,
                ref_id INTEGER NOT NULL,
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
        task_id = cur.lastrowid
        conn.execute(
            "INSERT INTO activity_log (kind, ref_id, created_at) VALUES (?, ?, ?)",
            ("task", task_id, datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
        )
        return task_id


def get_open_tasks():
    with get_conn() as conn:
        return conn.execute(
            "SELECT id, text, created_at FROM tasks WHERE done = 0 ORDER BY id ASC"
        ).fetchall()


def add_expense(item: str, amount: float, created_at: str | None = None):
    ts = created_at or datetime.now().strftime("%Y-%m-%d %H:%M")
    with get_conn() as conn:
        cur = conn.execute(
            "INSERT INTO expenses (item, amount, created_at) VALUES (?, ?, ?)",
            (item, amount, ts),
        )
        conn.execute(
            "INSERT INTO activity_log (kind, ref_id, created_at) VALUES (?, ?, ?)",
            ("expense", cur.lastrowid, datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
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
        cur = conn.execute(
            "INSERT INTO notes (text, created_at) VALUES (?, ?)",
            (text, ts),
        )
        conn.execute(
            "INSERT INTO activity_log (kind, ref_id, created_at) VALUES (?, ?, ?)",
            ("note", cur.lastrowid, datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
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
        logs = conn.execute(
            "SELECT id, kind, ref_id FROM activity_log ORDER BY id DESC"
        ).fetchall()

        for entry in logs:
            kind = entry["kind"]
            ref_id = entry["ref_id"]

            if kind == "expense":
                row = conn.execute(
                    "SELECT id, item, amount FROM expenses WHERE id = ?",
                    (ref_id,),
                ).fetchone()
                if row:
                    conn.execute("DELETE FROM expenses WHERE id = ?", (ref_id,))
                    conn.execute("DELETE FROM activity_log WHERE id = ?", (entry["id"],))
                    return f"Obrisan zadnji trosak: {row['item']} - {row['amount']:.2f} KM"

            elif kind == "note":
                row = conn.execute(
                    "SELECT id, text FROM notes WHERE id = ?",
                    (ref_id,),
                ).fetchone()
                if row:
                    conn.execute("DELETE FROM notes WHERE id = ?", (ref_id,))
                    conn.execute("DELETE FROM activity_log WHERE id = ?", (entry["id"],))
                    return f"Obrisana zadnja biljeska: {row['text']}"

            elif kind == "task":
                row = conn.execute(
                    "SELECT id, text FROM tasks WHERE id = ? AND done = 0",
                    (ref_id,),
                ).fetchone()
                if row:
                    conn.execute("DELETE FROM tasks WHERE id = ?", (ref_id,))
                    conn.execute("DELETE FROM activity_log WHERE id = ?", (entry["id"],))
                    return f"Obrisana zadnja obaveza #{row['id']}: {row['text']}"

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

        _, _, kind, row = max(candidates, key=lambda c: (c[0], c[1]))

        if kind == "expense":
            conn.execute("DELETE FROM expenses WHERE id = ?", (row["id"],))
            return f"Obrisan zadnji trosak: {row['item']} - {row['amount']:.2f} KM"
        if kind == "note":
            conn.execute("DELETE FROM notes WHERE id = ?", (row["id"],))
            return f"Obrisana zadnja biljeska: {row['text']}"
        conn.execute("DELETE FROM tasks WHERE id = ?", (row["id"],))
        return f"Obrisana zadnja obaveza #{row['id']}: {row['text']}"


_WORD_NUMBERS = {
    "jedan": 1,
    "jedna": 1,
    "jednu": 1,
    "jedno": 1,
    "dva": 2,
    "dvije": 2,
    "tri": 3,
    "četiri": 4,
    "cetiri": 4,
    "pet": 5,
    "šest": 6,
    "sest": 6,
    "sedam": 7,
    "osam": 8,
    "devet": 9,
    "deset": 10,
    "dvadeset": 20,
    "trideset": 30,
    "četrdeset": 40,
    "cetrdeset": 40,
    "pedeset": 50,
    "šezdeset": 60,
    "sezdeset": 60,
    "sedamdeset": 70,
    "osamdeset": 80,
    "devedeset": 90,
    "sto": 100,
    "stotinu": 100,
}

_SCALE_WORDS = {
    "hiljada": 1_000,
    "hiljade": 1_000,
    "hiljadu": 1_000,
    "tisuca": 1_000,
    "tisuća": 1_000,
    "tisuću": 1_000,
    "milion": 1_000_000,
    "miliona": 1_000_000,
    "milione": 1_000_000,
    "milijun": 1_000_000,
    "milijuna": 1_000_000,
    "milijone": 1_000_000,
    "milijune": 1_000_000,
    "milijarda": 1_000_000_000,
    "milijarde": 1_000_000_000,
    "milijardu": 1_000_000_000,
    "milijardi": 1_000_000_000,
}


def _extract_amount(text: str) -> float | None:
    match = re.search(
        r"(\d{1,3}(?:\.\d{3})+(?:,\d{1,2})?|\d+(?:[.,]\d{1,2})?)"
        r"(?:\s*(hiljada|hiljade|hiljadu|tisuca|tisuća|tisuću|milion|miliona|milione|milijun|milijuna|milijone|milijune|milijarda|milijarde|milijardu|milijardi))?",
        text,
        flags=re.IGNORECASE,
    )
    if match:
        raw = match.group(1)
        if re.fullmatch(r"\d{1,3}(?:\.\d{3})+", raw):
            val = float(raw.replace(".", ""))
        elif re.fullmatch(r"\d{1,3}(?:\.\d{3})+,\d{1,2}", raw):
            val = float(raw.replace(".", "").replace(",", "."))
        else:
            val = float(raw.replace(",", "."))

        scale_word = (match.group(2) or "").lower()
        return val * _SCALE_WORDS.get(scale_word, 1)

    cleaned_words = re.sub(r"[^a-zčćžšđ0-9\s]", " ", text.lower())
    tokens = cleaned_words.split()
    for i in range(len(tokens) - 1):
        num_word = tokens[i]
        scale_word = tokens[i + 1]
        if num_word in _WORD_NUMBERS and scale_word in _SCALE_WORDS:
            return float(_WORD_NUMBERS[num_word] * _SCALE_WORDS[scale_word])

    return None


def reclassify_last_entry(target_kind: str, fallback_text: str | None = None) -> str:
    target = target_kind.strip().lower()
    if target not in {"note", "expense", "task"}:
        return "Nepoznata kategorija."

    with get_conn() as conn:
        last_log = conn.execute(
            "SELECT id, kind, ref_id FROM activity_log ORDER BY id DESC LIMIT 1"
        ).fetchone()

        text = fallback_text or ""
        created_at = datetime.now().strftime("%Y-%m-%d %H:%M")
        amount = None

        if last_log:
            kind = last_log["kind"]
            ref_id = last_log["ref_id"]

            if kind == target:
                return "Već je u toj kategoriji."

            if kind == "note":
                row = conn.execute("SELECT text, created_at FROM notes WHERE id = ?", (ref_id,)).fetchone()
                if row:
                    text = row["text"]
                    created_at = row["created_at"]
                    conn.execute("DELETE FROM notes WHERE id = ?", (ref_id,))
            elif kind == "expense":
                row = conn.execute("SELECT item, amount, created_at FROM expenses WHERE id = ?", (ref_id,)).fetchone()
                if row:
                    text = row["item"]
                    amount = row["amount"]
                    created_at = row["created_at"]
                    conn.execute("DELETE FROM expenses WHERE id = ?", (ref_id,))
            elif kind == "task":
                row = conn.execute("SELECT text, created_at FROM tasks WHERE id = ?", (ref_id,)).fetchone()
                if row:
                    text = row["text"]
                    created_at = row["created_at"]
                    conn.execute("DELETE FROM tasks WHERE id = ?", (ref_id,))

            conn.execute("DELETE FROM activity_log WHERE id = ?", (last_log["id"],))

        if not text:
            return "Nema zadnjeg unosa za prebacivanje."

        now_ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        if target == "note":
            cur = conn.execute("INSERT INTO notes (text, created_at) VALUES (?, ?)", (text, created_at))
            conn.execute("INSERT INTO activity_log (kind, ref_id, created_at) VALUES (?, ?, ?)", ("note", cur.lastrowid, now_ts))
            return f"Prebačeno u bilješku: {text}"

        if target == "task":
            cur = conn.execute("INSERT INTO tasks (text, created_at) VALUES (?, ?)", (text, created_at))
            conn.execute("INSERT INTO activity_log (kind, ref_id, created_at) VALUES (?, ?, ?)", ("task", cur.lastrowid, now_ts))
            return f"Prebačeno u obavezu: {text}"

        parsed_amount = amount if amount is not None else _extract_amount(text)
        if parsed_amount is None:
            parsed_amount = 0.0
        cur = conn.execute("INSERT INTO expenses (item, amount, created_at) VALUES (?, ?, ?)", (text, parsed_amount, created_at))
        conn.execute("INSERT INTO activity_log (kind, ref_id, created_at) VALUES (?, ?, ?)", ("expense", cur.lastrowid, now_ts))
        return f"Prebačeno u trošak: {text} - {parsed_amount:.2f} KM"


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
    kind_log = {"notes": "note", "tasks": "task", "expenses": "expense"}[table]

    with get_conn() as conn:
        row = conn.execute(
            f"SELECT id, {label_col} FROM {table} WHERE id = ?",
            (entry_id,),
        ).fetchone()
        if not row:
            return None
        conn.execute(f"DELETE FROM {table} WHERE id = ?", (entry_id,))
        conn.execute(
            "DELETE FROM activity_log WHERE kind = ? AND ref_id = ?",
            (kind_log, entry_id),
        )
    return f"Obrisano ({key} #{entry_id}): {row[label_col]}"
