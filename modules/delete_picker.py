import sqlite3
import time
import uuid
from telegram import InlineKeyboardButton, InlineKeyboardMarkup

# Kratkotrajna memorija selekcije: session_id -> dict
_SESSIONS: dict[str, dict] = {}
SESSION_TTL_SEC = 1800  # 30 min

TABLE_MAP = {
    "reminder": "reminders",
    "task": "tasks",
    "note": "notes",
    "expense": "expenses",
}


def _cleanup_sessions() -> None:
    now = time.time()
    expired = [k for k, v in _SESSIONS.items() if now - v["created"] > SESSION_TTL_SEC]
    for k in expired:
        _SESSIONS.pop(k, None)


def _query_first(conn: sqlite3.Connection, queries: list[tuple[str, object]]) -> list[tuple[sqlite3.Row, object]]:
    for sql, fmt in queries:
        try:
            rows = conn.execute(sql).fetchall()
            return [(row, fmt) for row in rows]
        except sqlite3.Error:
            continue
    return []


def _fetch_items(db_path: str) -> list[tuple[str, int, str]]:
    """Vrati listu (kind, id, label) za podsjetnike, obaveze, bilješke i troškove."""
    items: list[tuple[str, int, str]] = []
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        # 1. Podsjetnici
        reminder_rows = _query_first(
            conn,
            [
                (
                    "SELECT id, due_iso, text FROM reminders WHERE sent = 0 ORDER BY id DESC LIMIT 10",
                    lambda r: f"⏰ #{r['id']} {str(r['due_iso'])[:16]} {str(r['text'])[:24]}",
                ),
                (
                    "SELECT id, due_iso, text FROM reminders ORDER BY id DESC LIMIT 10",
                    lambda r: f"⏰ #{r['id']} {str(r['due_iso'])[:16]} {str(r['text'])[:24]}",
                ),
                (
                    "SELECT id, run_at, text FROM reminders WHERE done = 0 ORDER BY id DESC LIMIT 10",
                    lambda r: f"⏰ #{r['id']} {str(r['run_at'])[:16]} {str(r['text'])[:24]}",
                ),
                (
                    "SELECT id, text FROM reminders ORDER BY id DESC LIMIT 10",
                    lambda r: f"⏰ #{r['id']} {str(r['text'])[:30]}",
                ),
            ],
        )
        for r, fmt in reminder_rows:
            items.append(("reminder", r["id"], fmt(r)))

        # 2. Obaveze
        task_rows = _query_first(
            conn,
            [
                (
                    "SELECT id, text FROM tasks WHERE done = 0 ORDER BY id DESC LIMIT 10",
                    lambda r: f"✅ #{r['id']} {str(r['text'])[:32]}",
                ),
                (
                    "SELECT id, title FROM tasks WHERE done = 0 ORDER BY id DESC LIMIT 10",
                    lambda r: f"✅ #{r['id']} {str(r['title'])[:32]}",
                ),
                (
                    "SELECT id, text FROM tasks ORDER BY id DESC LIMIT 10",
                    lambda r: f"✅ #{r['id']} {str(r['text'])[:32]}",
                ),
            ],
        )
        for r, fmt in task_rows:
            items.append(("task", r["id"], fmt(r)))

        # 3. Bilješke
        note_rows = _query_first(
            conn,
            [
                (
                    "SELECT id, text FROM notes ORDER BY id DESC LIMIT 10",
                    lambda r: f"📝 #{r['id']} {str(r['text'])[:32]}",
                ),
                (
                    "SELECT id, content FROM notes ORDER BY id DESC LIMIT 10",
                    lambda r: f"📝 #{r['id']} {str(r['content'])[:32]}",
                ),
            ],
        )
        for r, fmt in note_rows:
            items.append(("note", r["id"], fmt(r)))

        # 4. Troškovi
        expense_rows = _query_first(
            conn,
            [
                (
                    "SELECT id, amount, item FROM expenses ORDER BY id DESC LIMIT 10",
                    lambda r: f"💸 #{r['id']} {r['amount']} {str(r['item'])[:22]}",
                ),
                (
                    "SELECT id, amount, note FROM expenses ORDER BY id DESC LIMIT 10",
                    lambda r: f"💸 #{r['id']} {r['amount']} {str(r['note'])[:22]}",
                ),
            ],
        )
        for r, fmt in expense_rows:
            items.append(("expense", r["id"], fmt(r)))
    finally:
        conn.close()
    return items


def create_session(user_id: int, db_path: str) -> str:
    _cleanup_sessions()
    sid = uuid.uuid4().hex[:8]
    _SESSIONS[sid] = {
        "user_id": user_id,
        "db_path": db_path,
        "created": time.time(),
        "items": _fetch_items(db_path),
        "selected": set(),  # set[(kind, id)]
        "filter": "all",    # all | reminder | task | note | expense
    }
    return sid


def get_session(sid: str, user_id: int) -> dict | None:
    _cleanup_sessions()
    s = _SESSIONS.get(sid)
    if not s or s["user_id"] != user_id:
        return None
    return s


def toggle_item(sid: str, user_id: int, kind: str, item_id: int) -> bool:
    s = get_session(sid, user_id)
    if not s:
        return False
    key = (kind, item_id)
    if key in s["selected"]:
        s["selected"].remove(key)
    else:
        s["selected"].add(key)
    return True


def set_filter(sid: str, user_id: int, kind_filter: str) -> bool:
    s = get_session(sid, user_id)
    if not s:
        return False
    s["filter"] = kind_filter
    return True


def render_picker(sid: str, user_id: int) -> tuple[str, InlineKeyboardMarkup | None]:
    s = get_session(sid, user_id)
    if not s:
        return "Sesija je istekla. Pokreni ponovo .obrisi.", None

    flt = s["filter"]
    visible = [x for x in s["items"] if flt == "all" or x[0] == flt]
    selected_count = len(s["selected"])

    text = (
        f"Označeno za brisanje: {selected_count}\n"
        f"Filter: {flt} — klikni stavku za ☑/☐"
    )

    rows: list[list[InlineKeyboardButton]] = []
    for kind, item_id, label in visible[:16]:  # Telegram limit je pregledniji kad nije pretrpano
        checked = "☑" if (kind, item_id) in s["selected"] else "☐"
        rows.append([
            InlineKeyboardButton(
                f"{checked} {label}",
                callback_data=f"del:t:{sid}:{kind}:{item_id}",
            )
        ])

    # Filter red
    filters = [
        ("Sve", "all"),
        ("⏰", "reminder"),
        ("✅", "task"),
        ("📝", "note"),
        ("💸", "expense"),
    ]
    rows.append([
        InlineKeyboardButton(
            f"[{name}]" if flt == key else name,
            callback_data=f"del:f:{sid}:{key}",
        )
        for name, key in filters
    ])

    # Akcije
    rows.append([
        InlineKeyboardButton(
            f"🗑 Obriši ({selected_count})",
            callback_data=f"del:c:{sid}",
        ),
        InlineKeyboardButton("✖ Otkaži", callback_data=f"del:x:{sid}"),
    ])

    return text, InlineKeyboardMarkup(rows)


def delete_selected(sid: str, user_id: int) -> tuple[int, list[str]]:
    s = get_session(sid, user_id)
    if not s:
        return 0, []

    deleted_count = 0
    deleted_labels: list[str] = []
    label_lookup = {(k, i): lbl for k, i, lbl in s["items"]}

    conn = sqlite3.connect(s["db_path"])
    try:
        with conn:
            for kind, item_id in sorted(s["selected"]):
                table = TABLE_MAP.get(kind)
                if not table:
                    continue
                cur = conn.execute(f"DELETE FROM {table} WHERE id = ?", (item_id,))
                if cur.rowcount > 0:
                    deleted_count += cur.rowcount
                    deleted_labels.append(label_lookup.get((kind, item_id), f"{kind} #{item_id}"))
    finally:
        conn.close()

    _SESSIONS.pop(sid, None)
    return deleted_count, deleted_labels


def cancel_session(sid: str, user_id: int) -> None:
    if get_session(sid, user_id):
        _SESSIONS.pop(sid, None)
