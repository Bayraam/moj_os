import csv
import os
import re
import sqlite3
from datetime import datetime, timedelta
from typing import Any, Dict, List, Tuple


REMINDER_PATTERNS = [
    r"\bpodsjeti\s+me\b",
    r"\bpodsjeti\b",
    r"\bnemoj\s+zaboraviti\b",
    r"\bnezaboravi\b",
    r"\bsutra\s+(u|oko|od)\b",
    r"\bvec(eras)?\s+(u|oko)\b",
    r"\bza\s+\d+\s*(min|minute|minuta|sat|sata|sati)\b",
]

BOOK_IDEA_PREFIXES = (
    "#knjiga",
    "knjiga:",
    "ideja:",
    "citat:",
    "poglavlje:",
)

VOICE_BOOK_PATTERNS = (
    r"^(?:knjiga|ideja\s+za\s+knjigu|ideja|poglavlje|citat)[\s,:.-]+(.+)$",
)


def looks_like_reminder(text: str) -> bool:
    if not text:
        return False
    normalized = text.lower().strip()
    return any(re.search(pat, normalized) for pat in REMINDER_PATTERNS)


def is_book_idea(text: str) -> bool:
    if not text:
        return False
    normalized = text.lower().strip()
    return normalized.startswith(BOOK_IDEA_PREFIXES) or "#knjiga" in normalized


def format_book_idea_entry(text: str) -> str:
    cleaned = re.sub(r"\s+", " ", (text or "").strip())
    if not cleaned:
        return ""
    if is_book_idea(cleaned):
        return cleaned
    return f"knjiga: {cleaned}"


def normalize_book_idea_transcript(transcript: str) -> str | None:
    cleaned = re.sub(r"\s+", " ", (transcript or "").strip())
    if not cleaned:
        return None
    if is_book_idea(cleaned):
        return cleaned
    for pat in VOICE_BOOK_PATTERNS:
        m = re.match(pat, cleaned, flags=re.IGNORECASE)
        if m:
            body = m.group(1).strip()
            if body:
                return f"knjiga: {body}"
    return None


def _table_exists(conn: sqlite3.Connection, table_name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
        (table_name,),
    ).fetchone()
    return row is not None


def _safe_rows(
    conn: sqlite3.Connection,
    query: str,
    params: Tuple[Any, ...] = (),
) -> List[Tuple[Any, ...]]:
    try:
        return conn.execute(query, params).fetchall()
    except sqlite3.Error:
        return []


def build_weekly_summary(
    moj_os_db: str = "data/moj_os.db",
    reminders_db: str = "data/reminders.db",
) -> str:
    since_dt = (datetime.now() - timedelta(days=7)).strftime("%Y-%m-%d")

    open_tasks_count = 0
    notes_count = 0
    book_ideas_count = 0
    expense_total = 0.0
    expense_by_cat: Dict[str, float] = {}

    if os.path.exists(moj_os_db):
        conn = sqlite3.connect(moj_os_db)
        try:
            if _table_exists(conn, "tasks"):
                cols = [r[1] for r in conn.execute("PRAGMA table_info(tasks)").fetchall()]
                if "status" in cols:
                    row = conn.execute(
                        "SELECT COUNT(*) FROM tasks WHERE status IS NULL OR status != 'done'"
                    ).fetchone()
                    open_tasks_count = int(row[0]) if row else 0
                else:
                    row = conn.execute("SELECT COUNT(*) FROM tasks").fetchone()
                    open_tasks_count = int(row[0]) if row else 0

            if _table_exists(conn, "notes"):
                cols = [r[1] for r in conn.execute("PRAGMA table_info(notes)").fetchall()]
                text_col = "content" if "content" in cols else ("text" if "text" in cols else None)
                if text_col:
                    rows = _safe_rows(conn, f"SELECT {text_col} FROM notes")
                    notes_count = len(rows)
                    book_ideas_count = sum(1 for (t,) in rows if is_book_idea(str(t or "")))

            if _table_exists(conn, "expenses"):
                cols = [r[1] for r in conn.execute("PRAGMA table_info(expenses)").fetchall()]
                amt_col = "amount" if "amount" in cols else None
                cat_col = "category" if "category" in cols else None
                date_col = next((c for c in ("created_at", "date", "timestamp") if c in cols), None)

                if amt_col:
                    if date_col:
                        q = f"SELECT {cat_col or 'NULL'}, {amt_col} FROM expenses WHERE {date_col} >= ?"
                        rows = _safe_rows(conn, q, (since_dt,))
                    else:
                        q = f"SELECT {cat_col or 'NULL'}, {amt_col} FROM expenses"
                        rows = _safe_rows(conn, q)

                    for cat, amt in rows:
                        val = float(amt or 0.0)
                        expense_total += val
                        key = str(cat).strip() if cat else "ostalo"
                        expense_by_cat[key] = expense_by_cat.get(key, 0.0) + val
        finally:
            conn.close()

    active_reminders_count = 0
    if os.path.exists(reminders_db):
        rconn = sqlite3.connect(reminders_db)
        try:
            if _table_exists(rconn, "reminders"):
                cols = [r[1] for r in rconn.execute("PRAGMA table_info(reminders)").fetchall()]
                if "done" in cols:
                    row = rconn.execute(
                        "SELECT COUNT(*) FROM reminders WHERE done = 0 OR done IS NULL"
                    ).fetchone()
                elif "status" in cols:
                    row = rconn.execute(
                        "SELECT COUNT(*) FROM reminders WHERE status != 'done'"
                    ).fetchone()
                else:
                    row = rconn.execute("SELECT COUNT(*) FROM reminders").fetchone()
                active_reminders_count = int(row[0]) if row else 0
        finally:
            rconn.close()

    lines = [
        f"Sedmični pregled (od {since_dt}):",
        f"- Otvorene obaveze: {open_tasks_count}",
        f"- Aktivni podsjetnici: {active_reminders_count}",
        f"- Bilješke: {notes_count} (ideje/knjiga: {book_ideas_count})",
        f"- Troškovi (7d): {expense_total:.2f} KM",
    ]
    if expense_by_cat:
        cats = ", ".join(
            f"{k}: {v:.2f}"
            for k, v in sorted(expense_by_cat.items(), key=lambda x: -x[1])
        )
        lines.append(f"  Po kategoriji: {cats}")
    return "\n".join(lines)


def export_month_files(
    month_str: str | None = None,
    moj_os_db: str = "data/moj_os.db",
    out_dir: str = "data/exports",
    only_book_ideas: bool = False,
) -> Tuple[str, str | None]:
    if not month_str:
        month_str = datetime.now().strftime("%Y-%m")
    os.makedirs(out_dir, exist_ok=True)

    md_filename = (
        f"knjiga_{month_str}.md"
        if only_book_ideas
        else f"izvjestaj_{month_str}.md"
    )
    md_path = os.path.join(out_dir, md_filename)
    csv_path: str | None = None

    notes: List[str] = []
    expenses: List[Tuple[Any, ...]] = []

    if os.path.exists(moj_os_db):
        conn = sqlite3.connect(moj_os_db)
        try:
            if _table_exists(conn, "notes"):
                cols = [r[1] for r in conn.execute("PRAGMA table_info(notes)").fetchall()]
                text_col = "content" if "content" in cols else ("text" if "text" in cols else None)
                if text_col:
                    rows = _safe_rows(conn, f"SELECT {text_col} FROM notes")
                    for (t,) in rows:
                        txt = str(t or "").strip()
                        if not txt:
                            continue
                        if not only_book_ideas or is_book_idea(txt):
                            notes.append(txt)

            if _table_exists(conn, "expenses") and not only_book_ideas:
                cols = [r[1] for r in conn.execute("PRAGMA table_info(expenses)").fetchall()]
                date_col = next((c for c in ("created_at", "date", "timestamp") if c in cols), None)
                if date_col:
                    expenses = _safe_rows(
                        conn,
                        f"SELECT * FROM expenses WHERE {date_col} LIKE ?",
                        (f"{month_str}%",),
                    )
                else:
                    expenses = _safe_rows(conn, "SELECT * FROM expenses")
        finally:
            conn.close()

    with open(md_path, "w", encoding="utf-8") as f:
        title = (
            f"Ideje / Knjiga ({month_str})"
            if only_book_ideas
            else f"Mjesečni izvještaj ({month_str})"
        )
        f.write(f"# {title}\n\n")
        if notes:
            for item in notes:
                f.write(f"- {item}\n")
        else:
            f.write("_Nema unosa za prikaz._\n")

    if not only_book_ideas:
        csv_path = os.path.join(out_dir, f"troskovi_{month_str}.csv")
        with open(csv_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["raw_row"])
            for row in expenses:
                writer.writerow([" | ".join(str(x) for x in row)])

    return md_path, csv_path
