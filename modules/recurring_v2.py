import os
import re
import sqlite3
from datetime import datetime, timedelta
from typing import List, Optional, Tuple


DEFAULT_DB_PATH = "data/habits_v2.db"

DAY_MAP = {
    "ponedjeljak": 0, "pon": 0, "monday": 0,
    "utorak": 1, "uto": 1, "tuesday": 1,
    "srijeda": 2, "sri": 2, "wednesday": 2,
    "cetvrtak": 3, "četvrtak": 3, "cet": 3, "čet": 3, "thursday": 3,
    "petak": 4, "pet": 4, "friday": 4,
    "subota": 5, "sub": 5, "saturday": 5,
    "nedjelja": 6, "ned": 6, "sunday": 6,
}


def init_recurring_db(db_path: str = DEFAULT_DB_PATH) -> None:
    os.makedirs(os.path.dirname(db_path) or ".", exist_ok=True)
    conn = sqlite3.connect(db_path)
    try:
        with conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS recurring_habits (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    schedule_type TEXT NOT NULL, -- 'daily' | 'weekly'
                    weekday INTEGER,             -- 0..6 for weekly, NULL for daily
                    time_hm TEXT NOT NULL,       -- 'HH:MM'
                    streak INTEGER NOT NULL DEFAULT 0,
                    last_done_date TEXT,         -- 'YYYY-MM-DD'
                    last_triggered_at TEXT,      -- 'YYYY-MM-DD HH:MM'
                    active INTEGER NOT NULL DEFAULT 1
                )
                """
            )
    finally:
        conn.close()


def parse_recurring_text(text: str) -> Optional[Tuple[str, Optional[int], str, str]]:
    """
    Vraća (schedule_type, weekday, time_hm, title) ili None.
    Podržava:
      - 'svaki dan u 22:00 pisi knjigu'
      - 'svaki ponedjeljak u 08:00 sedmični pregled'
    """
    cleaned = re.sub(r"\s+", " ", (text or "").strip())

    m_daily = re.match(
        r"^svaki\s+dan\s+(?:u|oko)\s+(\d{1,2})[:.](\d{2})\s+(.+)$",
        cleaned,
        flags=re.IGNORECASE,
    )
    if m_daily:
        h, mins = int(m_daily.group(1)), int(m_daily.group(2))
        if 0 <= h <= 23 and 0 <= mins <= 59:
            return "daily", None, f"{h:02d}:{mins:02d}", m_daily.group(3).strip()

    m_weekly = re.match(
        r"^svaki\s+([a-zA-ZčćžšđČĆŽŠĐ]+)\s+(?:u|oko)\s+(\d{1,2})[:.](\d{2})\s+(.+)$",
        cleaned,
        flags=re.IGNORECASE,
    )
    if m_weekly:
        day_key = m_weekly.group(1).lower()
        h, mins = int(m_weekly.group(2)), int(m_weekly.group(3))
        if day_key in DAY_MAP and 0 <= h <= 23 and 0 <= mins <= 59:
            return "weekly", DAY_MAP[day_key], f"{h:02d}:{mins:02d}", m_weekly.group(4).strip()

    return None


def add_recurring_habit(raw_text: str, db_path: str = DEFAULT_DB_PATH) -> int:
    parsed = parse_recurring_text(raw_text)
    if not parsed:
        raise ValueError("Format: 'svaki dan u 22:00 ...' ili 'svaki ponedjeljak u 08:00 ...'")
    sched, weekday, time_hm, title = parsed
    init_recurring_db(db_path)
    conn = sqlite3.connect(db_path)
    try:
        with conn:
            cur = conn.execute(
                """
                INSERT INTO recurring_habits (title, schedule_type, weekday, time_hm)
                VALUES (?, ?, ?, ?)
                """,
                (title, sched, weekday, time_hm),
            )
            return int(cur.lastrowid)
    finally:
        conn.close()


def mark_habit_done(habit_id: int, now: Optional[datetime] = None, db_path: str = DEFAULT_DB_PATH) -> Optional[int]:
    now = now or datetime.now()
    today_str = now.strftime("%Y-%m-%d")
    yesterday_str = (now - timedelta(days=1)).strftime("%Y-%m-%d")
    init_recurring_db(db_path)
    conn = sqlite3.connect(db_path)
    try:
        row = conn.execute(
            "SELECT streak, last_done_date FROM recurring_habits WHERE id = ? AND active = 1",
            (habit_id,),
        ).fetchone()
        if not row:
            return None
        streak, last_done = int(row[0]), row[1]
        if last_done == today_str:
            new_streak = streak
        elif last_done == yesterday_str:
            new_streak = streak + 1
        else:
            new_streak = 1
        with conn:
            conn.execute(
                "UPDATE recurring_habits SET streak = ?, last_done_date = ? WHERE id = ?",
                (new_streak, today_str, habit_id),
            )
        return new_streak
    finally:
        conn.close()


def pop_due_habits(now: Optional[datetime] = None, db_path: str = DEFAULT_DB_PATH) -> List[Tuple[int, str, int]]:
    now = now or datetime.now()
    hm_now = now.strftime("%H:%M")
    stamp_now = now.strftime("%Y-%m-%d %H:%M")
    weekday_now = now.weekday()
    init_recurring_db(db_path)
    due: List[Tuple[int, str, int]] = []
    conn = sqlite3.connect(db_path)
    try:
        rows = conn.execute(
            """
            SELECT id, title, schedule_type, weekday, time_hm, streak, last_triggered_at
            FROM recurring_habits
            WHERE active = 1
            """
        ).fetchall()
        with conn:
            for hid, title, sched, weekday, time_hm, streak, last_trig in rows:
                if time_hm != hm_now:
                    continue
                if sched == "weekly" and weekday != weekday_now:
                    continue
                if last_trig == stamp_now:
                    continue
                conn.execute(
                    "UPDATE recurring_habits SET last_triggered_at = ? WHERE id = ?",
                    (stamp_now, hid),
                )
                due.append((int(hid), str(title), int(streak)))
    finally:
        conn.close()
    return due
