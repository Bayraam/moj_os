import os
import re
import sqlite3
from datetime import datetime
from typing import Dict, List, Optional, Tuple


DEFAULT_DB_PATH = "data/moj_os.db"

CATEGORY_KEYWORDS: Dict[str, Tuple[str, ...]] = {
    "kafa": ("kafa", "kahva", "espresso", "cappuccino", "pekara", "kafic", "kafić"),
    "hrana": ("market", "namirnice", "ruc", "ručak", "vecera", "večera", "burger", "pizza", "burek"),
    "prevoz": ("gorivo", "dizel", "benzin", "bus", "tramvaj", "taxi", "parking", "karta"),
    "knjiga": ("knjiga", "sveska", "stampanje", "štampanje", "kurs"),
    "racuni": ("struja", "voda", "internet", "telefon", "kirija", "stanarina"),
}


def guess_category(text: str) -> str:
    low = (text or "").lower()
    for cat, words in CATEGORY_KEYWORDS.items():
        if any(w in low for w in words):
            return cat
    return "ostalo"


def init_budgets_db(db_path: str = DEFAULT_DB_PATH) -> None:
    os.makedirs(os.path.dirname(db_path) or ".", exist_ok=True)
    conn = sqlite3.connect(db_path)
    try:
        with conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS category_budgets (
                    category TEXT PRIMARY KEY,
                    monthly_limit REAL NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
    finally:
        conn.close()


def set_budget(category: str, monthly_limit: float, db_path: str = DEFAULT_DB_PATH) -> None:
    if monthly_limit <= 0:
        raise ValueError("Budžet mora biti veći od 0.")
    cat = category.strip().lower()
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    init_budgets_db(db_path)
    conn = sqlite3.connect(db_path)
    try:
        with conn:
            conn.execute(
                """
                INSERT INTO category_budgets (category, monthly_limit, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(category) DO UPDATE SET
                    monthly_limit = excluded.monthly_limit,
                    updated_at = excluded.updated_at
                """,
                (cat, float(monthly_limit), now),
            )
    finally:
        conn.close()


def list_budgets(db_path: str = DEFAULT_DB_PATH) -> List[Tuple[str, float]]:
    init_budgets_db(db_path)
    conn = sqlite3.connect(db_path)
    try:
        rows = conn.execute(
            "SELECT category, monthly_limit FROM category_budgets ORDER BY category"
        ).fetchall()
        return [(str(r[0]), float(r[1])) for r in rows]
    finally:
        conn.close()


def _month_spent_by_category(month_str: str, db_path: str = DEFAULT_DB_PATH) -> Dict[str, float]:
    spent: Dict[str, float] = {}
    if not os.path.exists(db_path):
        return spent
    conn = sqlite3.connect(db_path)
    try:
        table = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='expenses'"
        ).fetchone()
        if not table:
            return spent
        cols = [r[1] for r in conn.execute("PRAGMA table_info(expenses)").fetchall()]
        amt_col = "amount" if "amount" in cols else None
        if not amt_col:
            return spent
        cat_col = "category" if "category" in cols else ("item" if "item" in cols else None)
        date_col = next((c for c in ("created_at", "date", "timestamp") if c in cols), None)

        if date_col:
            q = f"SELECT {cat_col or 'NULL'}, {amt_col} FROM expenses WHERE {date_col} LIKE ?"
            rows = conn.execute(q, (f"{month_str}%",)).fetchall()
        else:
            q = f"SELECT {cat_col or 'NULL'}, {amt_col} FROM expenses"
            rows = conn.execute(q).fetchall()

        for raw_cat, amt in rows:
            val = float(amt or 0.0)
            cat = guess_category(str(raw_cat or "")) if cat_col == "item" else (str(raw_cat or "ostalo").strip().lower())
            spent[cat] = spent.get(cat, 0.0) + val
    except sqlite3.Error:
        return spent
    finally:
        conn.close()
    return spent


def check_budget_alert(
    category: str,
    month_str: Optional[str] = None,
    db_path: str = DEFAULT_DB_PATH,
    threshold: float = 0.8,
) -> Optional[str]:
    month_str = month_str or datetime.now().strftime("%Y-%m")
    cat = category.strip().lower()
    budgets = dict(list_budgets(db_path))
    if cat not in budgets:
        return None
    limit_val = budgets[cat]
    spent_val = _month_spent_by_category(month_str, db_path).get(cat, 0.0)
    ratio = spent_val / limit_val if limit_val else 0.0
    if ratio >= 1.0:
        return f"PREKORAČEN budžet [{cat}]: {spent_val:.2f}/{limit_val:.2f} KM ({ratio*100:.0f}%)"
    if ratio >= threshold:
        return f"Upozorenje budžet [{cat}]: {spent_val:.2f}/{limit_val:.2f} KM ({ratio*100:.0f}%)"
    return None


def format_budget_report(
    month_str: Optional[str] = None,
    db_path: str = DEFAULT_DB_PATH,
) -> str:
    month_str = month_str or datetime.now().strftime("%Y-%m")
    budgets = list_budgets(db_path)
    if not budgets:
        return "Nema postavljenih budžeta. Primjer: .budzet hrana 300"
    spent = _month_spent_by_category(month_str, db_path)
    lines = [f"Budžeti ({month_str}):"]
    for cat, limit_val in budgets:
        used = spent.get(cat, 0.0)
        pct = (used / limit_val * 100.0) if limit_val else 0.0
        flag = " [!]" if pct >= 80 else ""
        lines.append(f"- {cat}: {used:.2f} / {limit_val:.2f} KM ({pct:.0f}%){flag}")
    return "\n".join(lines)


def parse_budget_command(raw: str) -> Optional[Tuple[str, float]]:
    m = re.match(r"^\s*([a-zA-ZčćžšđČĆŽŠĐ_-]+)\s+([0-9]+(?:[.,][0-9]+)?)\s*$", raw or "")
    if not m:
        return None
    return m.group(1).lower(), float(m.group(2).replace(",", "."))
