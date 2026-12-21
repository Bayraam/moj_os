from datetime import datetime, timedelta
import sqlite3
from modules.budgets_v2 import (
    check_budget_alert,
    format_budget_report,
    guess_category,
    parse_budget_command,
    set_budget,
)
from modules.recurring_v2 import (
    add_recurring_habit,
    mark_habit_done,
    parse_recurring_text,
    pop_due_habits,
)
from modules.smart_helpers import (
    format_book_idea_entry,
    is_book_idea,
    normalize_book_idea_transcript,
)


def test_book_idea_helpers():
    assert is_book_idea("#knjiga disciplina")
    assert format_book_idea_entry("novo poglavlje") == "knjiga: novo poglavlje"
    assert (
        normalize_book_idea_transcript("Knjiga, zašto odgađamo")
        == "knjiga: zašto odgađamo"
    )


def test_budgets_and_80pct_alert(tmp_path):
    db_path = str(tmp_path / "moj_os.db")
    conn = sqlite3.connect(db_path)
    conn.execute(
        "CREATE TABLE expenses (id INTEGER PRIMARY KEY, item TEXT, category TEXT, amount REAL, created_at TEXT)"
    )
    month = datetime.now().strftime("%Y-%m")
    conn.execute(
        "INSERT INTO expenses (item, category, amount, created_at) VALUES (?, ?, ?, ?)",
        ("rucak", "hrana", 250.0, f"{month}-10 12:00"),
    )
    conn.commit()
    conn.close()

    assert parse_budget_command("hrana 300") == ("hrana", 300.0)
    assert guess_category("espresso u gradu") == "kafa"

    set_budget("hrana", 300.0, db_path=db_path)
    alert = check_budget_alert("hrana", month_str=month, db_path=db_path)
    assert alert is not None and "83%" in alert

    report = format_budget_report(month_str=month, db_path=db_path)
    assert "hrana: 250.00 / 300.00 KM" in report


def test_recurring_habits_and_streak(tmp_path):
    db_path = str(tmp_path / "habits.db")
    assert parse_recurring_text("svaki dan u 22:00 pisi knjigu") == (
        "daily",
        None,
        "22:00",
        "pisi knjigu",
    )
    assert parse_recurring_text("svaki ponedjeljak u 08:00 pregled") == (
        "weekly",
        0,
        "08:00",
        "pregled",
    )

    hid = add_recurring_habit("svaki dan u 22:00 pisi knjigu", db_path=db_path)
    t = datetime(2026, 12, 21, 22, 0)
    due = pop_due_habits(now=t, db_path=db_path)
    assert len(due) == 1 and due[0][0] == hid
    assert pop_due_habits(now=t, db_path=db_path) == []

    assert mark_habit_done(hid, now=t - timedelta(days=1), db_path=db_path) == 1
    assert mark_habit_done(hid, now=t, db_path=db_path) == 2
