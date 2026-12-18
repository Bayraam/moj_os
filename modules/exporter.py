import csv
import json
from datetime import datetime
from pathlib import Path
from core.config import BASE_DIR
from core.db import get_conn


def export_data(fmt: str = "json") -> Path:
    fmt = fmt.strip().lower()
    if fmt not in ("json", "csv"):
        raise ValueError("Podrzani formati: json, csv")

    out_dir = BASE_DIR / "exports"
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y-%m-%d_%H-%M")

    with get_conn() as conn:
        tasks = [dict(r) for r in conn.execute("SELECT * FROM tasks ORDER BY id ASC").fetchall()]
        notes = [dict(r) for r in conn.execute("SELECT * FROM notes ORDER BY id ASC").fetchall()]
        expenses = [dict(r) for r in conn.execute("SELECT * FROM expenses ORDER BY id ASC").fetchall()]

    if fmt == "json":
        path = out_dir / f"moj_os_{stamp}.json"
        payload = {"exported_at": stamp, "tasks": tasks, "notes": notes, "expenses": expenses}
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return path

    path = out_dir / f"moj_os_{stamp}.csv"
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["table", "id", "text_or_item", "amount_or_done", "created_at"])
        for r in tasks:
            writer.writerow(["tasks", r["id"], r["text"], r["done"], r["created_at"]])
        for r in notes:
            writer.writerow(["notes", r["id"], r["text"], "", r["created_at"]])
        for r in expenses:
            writer.writerow(["expenses", r["id"], r["item"], r["amount"], r["created_at"]])
    return path
