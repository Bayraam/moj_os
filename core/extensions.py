from __future__ import annotations

import re
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path

from core.config import DB_PATH
from core.db import get_conn

WORD_NUMBERS = {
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

SCALE_WORDS = {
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

CATEGORY_KEYWORDS = {
    "hrana": ("kafa", "ručak", "rucak", "večera", "vecera", "pekara", "market", "hrana", "namirnice", "burek"),
    "gorivo": ("gorivo", "dizel", "benzin", "pumpa", "tank"),
    "računi": ("račun", "racun", "struja", "voda", "internet", "telefon", "kirija", "stan"),
}

_SCALE_PATTERN = "|".join(sorted(SCALE_WORDS.keys(), key=len, reverse=True))


def extract_amounts_sum(text: str) -> float:
    """Sabira sve numeričke i riječima napisane iznose u tekstu."""
    total = 0.0
    consumed_spans: list[tuple[int, int]] = []

    num_regex = re.compile(
        rf"(\d{{1,3}}(?:\.\d{{3}})+(?:,\d{{1,2}})?|\d+(?:[.,]\d{{1,2}})?)(?:\s*({_SCALE_PATTERN}))?",
        flags=re.IGNORECASE,
    )
    for m in num_regex.finditer(text):
        raw = m.group(1)
        if re.fullmatch(r"\d{1,3}(?:\.\d{3})+", raw):
            val = float(raw.replace(".", ""))
        elif re.fullmatch(r"\d{1,3}(?:\.\d{3})+,\d{1,2}", raw):
            val = float(raw.replace(".", "").replace(",", "."))
        else:
            val = float(raw.replace(",", "."))

        scale = (m.group(2) or "").lower()
        total += val * SCALE_WORDS.get(scale, 1)
        consumed_spans.append(m.span())

    cleaned = re.sub(r"[^a-zčćžšđ0-9\s]", " ", text.lower())
    tokens = cleaned.split()
    i = 0
    while i < len(tokens) - 1:
        w1, w2 = tokens[i], tokens[i + 1]
        if w1 in WORD_NUMBERS and w2 in SCALE_WORDS:
            total += WORD_NUMBERS[w1] * SCALE_WORDS[w2]
            i += 2
        else:
            i += 1

    return total if total > 0 or consumed_spans else 0.0


def guess_category(text: str) -> str:
    low = text.lower()
    for cat, words in CATEGORY_KEYWORDS.items():
        if any(w in low for w in words):
            return cat
    return "ostalo"


def extract_tags(text: str) -> list[str]:
    return sorted(set(re.findall(r"#([a-zčćžšđ0-9_-]+)", text.lower())))


def short_item_label(text: str, max_len: int = 48) -> str:
    cleaned = re.sub(r"\s+", " ", text).strip()
    return cleaned if len(cleaned) <= max_len else cleaned[: max_len - 3].rstrip() + "..."


def init_extensions_tables() -> None:
    with get_conn() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS focus_goals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                day_key TEXT NOT NULL,
                goal_text TEXT NOT NULL,
                done INTEGER DEFAULT 0
            )
            """
        )


def set_focus_goals(goals: list[str], day_key: str | None = None) -> list[str]:
    init_extensions_tables()
    day = day_key or datetime.now().strftime("%Y-%m-%d")
    trimmed = [g.strip() for g in goals if g.strip()][:3]
    with get_conn() as conn:
        conn.execute("DELETE FROM focus_goals WHERE day_key = ?", (day,))
        for g in trimmed:
            conn.execute(
                "INSERT INTO focus_goals (day_key, goal_text, done) VALUES (?, ?, 0)",
                (day, g),
            )
    return trimmed


def get_focus_goals(day_key: str | None = None):
    init_extensions_tables()
    day = day_key or datetime.now().strftime("%Y-%m-%d")
    with get_conn() as conn:
        return conn.execute(
            "SELECT id, goal_text, done FROM focus_goals WHERE day_key = ? ORDER BY id ASC",
            (day,),
        ).fetchall()


def complete_focus_goal(index: int, day_key: str | None = None) -> str | None:
    goals = get_focus_goals(day_key)
    if index < 1 or index > len(goals):
        return None
    target = goals[index - 1]
    with get_conn() as conn:
        conn.execute("UPDATE focus_goals SET done = 1 WHERE id = ?", (target["id"],))
    return target["goal_text"]


def format_focus_text(day_key: str | None = None) -> str:
    goals = get_focus_goals(day_key)
    if not goals:
        return "Fokus za danas nije postavljen. Koristi: .fokus cilj1 | cilj2 | cilj3"
    lines = ["Fokus za danas:"]
    for i, g in enumerate(goals, start=1):
        mark = "[x]" if g["done"] else "[ ]"
        lines.append(f"{i}. {mark} {g['goal_text']}")
    return "\n".join(lines)


def month_comparison(current_month: str | None = None) -> str:
    cur = current_month or datetime.now().strftime("%Y-%m")
    year, month = map(int, cur.split("-"))
    if month == 1:
        prev = f"{year - 1}-12"
    else:
        prev = f"{year}-{month - 1:02d}"

    with get_conn() as conn:
        cur_total = conn.execute(
            "SELECT COALESCE(SUM(amount), 0) AS total FROM expenses WHERE created_at LIKE ?",
            (f"{cur}%",),
        ).fetchone()["total"]
        prev_total = conn.execute(
            "SELECT COALESCE(SUM(amount), 0) AS total FROM expenses WHERE created_at LIKE ?",
            (f"{prev}%",),
        ).fetchone()["total"]

    diff = cur_total - prev_total
    sign = "+" if diff >= 0 else ""
    pct = f" ({(diff / prev_total) * 100:+.1f}%)" if prev_total > 0 else ""
    return (
        f"Poređenje mjeseci:\n"
        f"- {cur}: {cur_total:.2f} KM\n"
        f"- {prev}: {prev_total:.2f} KM\n"
        f"- Razlika: {sign}{diff:.2f} KM{pct}"
    )


def weekly_digest(days: int = 7) -> str:
    since = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d 00:00")
    with get_conn() as conn:
        expenses = conn.execute(
            "SELECT item, amount FROM expenses WHERE created_at >= ?",
            (since,),
        ).fetchall()
        open_tasks = conn.execute(
            "SELECT id, text FROM tasks WHERE done = 0 ORDER BY id ASC"
        ).fetchall()
        notes = conn.execute(
            "SELECT text FROM notes WHERE created_at >= ?",
            (since,),
        ).fetchall()

    by_cat: dict[str, float] = defaultdict(float)
    total = 0.0
    for row in expenses:
        amt = float(row["amount"])
        total += amt
        by_cat[guess_category(row["item"])] += amt

    tags: dict[str, int] = defaultdict(int)
    for row in notes:
        for t in extract_tags(row["text"]):
            tags[t] += 1

    lines = [
        f"Pregled (zadnjih {days} dana):",
        f"- Troškovi: {total:.2f} KM ({len(expenses)} stavki)",
    ]
    for cat, amt in sorted(by_cat.items(), key=lambda x: -x[1]):
        lines.append(f"  • {cat}: {amt:.2f} KM")
    lines.append(f"- Otvorene obaveze: {len(open_tasks)}")
    lines.append(f"- Bilješke: {len(notes)}")
    if tags:
        top_tags = ", ".join(f"#{k} ({v})" for k, v in sorted(tags.items(), key=lambda x: -x[1])[:5])
        lines.append(f"- Tagovi: {top_tags}")
    return "\n".join(lines)


def morning_digest_text() -> str:
    with get_conn() as conn:
        tasks = conn.execute(
            "SELECT id, text FROM tasks WHERE done = 0 ORDER BY id ASC LIMIT 5"
        ).fetchall()
    lines = ["Jutarnji digest:", format_focus_text()]
    if tasks:
        lines.append("\nOtvorene obaveze:")
        for t in tasks:
            lines.append(f"- #{t['id']} {t['text']}")
    lines.append("\n" + weekly_digest(7))
    return "\n".join(lines)


def exports_status(project_root: Path | None = None) -> str:
    root = project_root or DB_PATH.parent.parent
    exports_dir = root / "exports"
    if not exports_dir.exists():
        return "Folder exports/ još ne postoji."
    files = sorted(exports_dir.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True)
    if not files:
        return "Folder exports/ je prazan."
    latest = files[0]
    return f"Exports: {len(files)} fajlova, zadnji: {latest.name} ({latest.stat().st_size} B)"


def preview_downloads_cleanup(downloads_dir: Path, older_than_days: int = 14) -> list[str]:
    if not downloads_dir.exists():
        return []
    cutoff = datetime.now().timestamp() - older_than_days * 86400
    candidates = []
    for p in downloads_dir.iterdir():
        if p.is_file() and p.stat().st_mtime < cutoff:
            candidates.append(p.name)
    return sorted(candidates)
