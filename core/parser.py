import re
from core import db
from modules.downloads_cleaner import clean_downloads
from modules.exporter import export_data


def process_input(text: str, created_at: str | None = None) -> str:
    clean = text.strip()
    if not clean:
        return "Prazan unos."

    lower = clean.lower()

    # Podrška za "." prefiks na početku poruke (npr. .danas, .troskovi, .biljeske, .undo, .nadji)
    if lower.startswith(".") and not lower.startswith(".."):
        cmd = lower[1:].strip()

        if cmd in ("danas", "pregled"):
            tasks = db.get_open_tasks()
            _, total = db.get_month_expenses()
            lines = ["Danas — otvorene obaveze:"]
            if tasks:
                for t in tasks:
                    lines.append(f"{t['id']}. {t['text']}")
            else:
                lines.append("Nema otvorenih obaveza.")
            lines.append(f"\nOvaj mjesec: {total:.2f} KM")
            return "\n".join(lines)

        if cmd in ("biljeske", "bilješke"):
            lower = "biljeske"
        elif cmd in ("troskovi", "troškovi"):
            lower = "troskovi"
        elif cmd in ("undo", "obrisi zadnji trosak", "obriši zadnji trošak"):
            lower = "undo"
        elif cmd.startswith(("ocisti ", "očisti ", "pocisti ", "počisti ")):
            lower = cmd
        elif cmd.startswith(("nadji ", "nađi ", "trazi ", "traži ")):
            lower = cmd
        elif cmd.startswith(("obrisi ", "obriši ")):
            lower = cmd
        elif cmd.startswith("izvoz"):
            lower = cmd

    category_map = {
        "downloads": None,
        "sve": None,
        "slike": "Slike",
        "dokumenti": "Dokumenti",
        "arhive": "Arhive",
        "instalacije": "Instalacije",
        "audiovideo": "AudioVideo",
        "video": "AudioVideo",
        "audio": "AudioVideo",
        "ostalo": "Ostalo",
    }

    clean_match = re.match(
        r"^(?:ocisti|očisti|pocisti|počisti)\s+([a-zčćžšđ]+)(?:\s+(apply|potvrdi))?$",
        lower,
    )
    if clean_match:
        target_key = clean_match.group(1)
        if target_key in category_map:
            apply = clean_match.group(2) is not None
            cat_filter = category_map[target_key]
            try:
                actions = clean_downloads(apply=apply, category_filter=cat_filter)
            except FileNotFoundError as exc:
                return str(exc)

            if not actions:
                label = cat_filter or "Downloads"
                return f"Nema fajlova za premjestanje ({label})."

            mode = "PRIMIJENJENO" if apply else "DRY-RUN"
            lines = [f"{cat_filter or 'Downloads'} [{mode}] — {len(actions)} fajlova:"]
            for src, dst, category in actions[:15]:
                lines.append(f"- {src.name} -> {category}/{dst.name}")
            if len(actions) > 15:
                lines.append(f"... i jos {len(actions) - 15} fajlova.")
            if not apply:
                lines.append(f"\nZa premjestanje posalji: ocisti {target_key} potvrdi")
            return "\n".join(lines)

    if lower in ("biljeske", "bilješke", "/biljeske"):
        notes = db.get_recent_notes(limit=5)
        if not notes:
            return "Nema sacuvanih biljeski."
        lines = ["Zadnje biljeske:"]
        for n in reversed(notes):
            lines.append(f"{n['id']}. {n['text']}")
        return "\n".join(lines)

    if lower in ("troskovi", "troškovi", "/troskovi"):
        rows, total = db.get_month_expenses()
        if not rows:
            return "Nema troskova ovaj mjesec."
        lines = ["Troskovi ovaj mjesec:"]
        for r in rows[:10]:
            lines.append(f"- {r['item']}: {r['amount']:.2f} KM")
        lines.append(f"\nUkupno: {total:.2f} KM")
        return "\n".join(lines)

    if lower in ("undo", "obrisi zadnji trosak", "obriši zadnji trošak"):
        result = db.undo_last_entry()
        return result or "Nema nicega za ponistavanje."

    search_match = re.match(r"^(?:nadji|nađi|trazi|traži)\s+(.+)$", lower)
    if search_match:
        term = search_match.group(1).strip()
        res = db.search_entries(term, limit=5)
        lines = [f"Rezultati za '{term}':"]
        found = False

        if res["tasks"]:
            found = True
            lines.append("Obaveze:")
            for t in res["tasks"]:
                status = "✓" if t["done"] else " "
                lines.append(f"  [{status}] #{t['id']} {t['text']}")

        if res["notes"]:
            found = True
            lines.append("Biljeske:")
            for n in res["notes"]:
                lines.append(f"  #{n['id']} {n['text']}")

        if res["expenses"]:
            found = True
            lines.append("Troskovi:")
            for e in res["expenses"]:
                lines.append(f"  - {e['item']}: {e['amount']:.2f} KM")

        if not found:
            return f"Nema rezultata za '{term}'."
        return "\n".join(lines)

    delete_match = re.match(
        r"^(?:obrisi|obriši)\s+(biljeska|bilješka|obaveza|trosak|trošak)\s+#?(\d+)$",
        lower,
    )
    if delete_match:
        kind = delete_match.group(1)
        entry_id = int(delete_match.group(2))
        result = db.delete_entry(kind, entry_id)
        return result or f"Nije pronadjeno: {kind} #{entry_id}."

    export_match = re.match(r"^izvoz(?:\s+(json|csv))?$", lower)
    if export_match:
        fmt = export_match.group(1) or "json"
        try:
            path = export_data(fmt)
        except ValueError as exc:
            return str(exc)
        return f"Izvezeno ({fmt.upper()}): {path}"

    done_match = re.match(r"^(?:gotovo|zavrseno|završeno)\s+#?(\d+)$", clean, re.IGNORECASE)
    if done_match:
        task_id = int(done_match.group(1))
        if db.complete_task(task_id):
            return f"Obaveza #{task_id} oznacena kao zavrsena."
        return f"Obaveza #{task_id} nije pronadjena ili je vec zavrsena."

    expense_match = re.match(
        r"^(?:trosak|trošak)\s+(.*?)\s+(\d+(?:[.,]\d{1,2})?)$|^(.*?)\s+(\d+(?:[.,]\d{1,2})?)\s*(?:km|bam|eur|€|\$)$",
        clean,
        re.IGNORECASE,
    )
    if expense_match and not clean.startswith("!"):
        item = (expense_match.group(1) or expense_match.group(3) or "").strip()
        amount_raw = expense_match.group(2) or expense_match.group(4)
        amount = float(amount_raw.replace(",", "."))
        if item:
            db.add_expense(item, amount, created_at)
            return f"Trosak upisan: {item} - {amount:.2f} KM"

    task_triggers = ("!", "podsjeti", "sutra", "zovi", "kupi", "plati", "uradi")
    if clean.startswith("!") or lower.startswith(task_triggers):
        task_text = clean.lstrip("!").strip()
        tid = db.add_task(task_text, created_at)
        return f"Obaveza #{tid}: {task_text}"

    db.add_note(clean, created_at)
    return "Biljeska sacuvana."
