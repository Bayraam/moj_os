import logging
import re
import threading
from core import db
from modules.downloads_cleaner import clean_downloads
from modules.exporter import export_data
from modules.notion_sync import append_notion_entry, is_notion_configured


def _sync_note_to_notion(text: str, created_at: str | None = None):
    if not is_notion_configured():
        return

    def _worker():
        try:
            ok, msg = append_notion_entry("biljeska", text, created_at=created_at)
            if not ok:
                logging.warning("Notion sync biljeske nije uspio: %s", msg)
        except Exception as exc:
            logging.warning("Notion sync izuzetak: %s", exc)

    threading.Thread(target=_worker, daemon=True).start()


def _parse_amount(raw: str) -> float:
    s = raw.strip().replace(" ", "")
    if re.fullmatch(r"\d{1,3}(?:\.\d{3})+", s):
        return float(s.replace(".", ""))
    if re.fullmatch(r"\d{1,3}(?:\.\d{3})+,\d{1,2}", s):
        return float(s.replace(".", "").replace(",", "."))
    return float(s.replace(",", "."))


def _clean_item(item: str) -> str:
    cleaned = item.strip(" .,-")
    cleaned = re.sub(
        r"^(?:danas\s+sam\s+|ju[cč]er\s+sam\s+)?(?:potro[sš]io|dao|platio|izdvojio)\s+",
        "",
        cleaned,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(r"\s+(?:danas|ju[cč]er|sino[cć])$", "", cleaned, flags=re.IGNORECASE)
    return cleaned.strip(" .,-")


def _try_parse_expense(text: str):
    cleaned = text.strip()
    lower = cleaned.lower()

    amount_tok = r"(?P<amount>\d{1,3}(?:\.\d{3})+(?:,\d{1,2})?|\d+(?:[.,]\d{1,2})?)"
    curr_tok = r"(?:km|bam|eur|€|\$|maraka|marke|marka|damaraka)"

    # 1. "Danas sam potrošio 20.000 maraka na auto", "10 km na kiflu", "dao 5 eura za kafu"
    m = re.search(
        rf"(?:^|\b)(?:danas\s+sam\s+|ju[cč]er\s+sam\s+)?(?:potro[sš]io|dao|platio|izdvojio)?\s*"
        rf"{amount_tok}\s*{curr_tok}\s+"
        rf"(?:na|za|za\s+jedan|za\s+jednu)?\s*(?P<item>.+)$",
        cleaned,
        flags=re.IGNORECASE,
    )
    if m:
        item = _clean_item(m.group("item"))
        if item:
            return item, _parse_amount(m.group("amount"))

    # 2. "kifla 10 km", "auto 20.000 km", "kafa 3.5 eur"
    m = re.search(
        rf"^(?:tro[sš]ak\s+)?(?P<item>.+?)\s+{amount_tok}\s*{curr_tok}$",
        cleaned,
        flags=re.IGNORECASE,
    )
    if m:
        item = _clean_item(m.group("item"))
        if item:
            return item, _parse_amount(m.group("amount"))

    # 3. Eksplicitno "trosak <stavka> <iznos>"
    if lower.startswith(("trosak ", "trošak ")):
        m = re.search(
            rf"^(?:tro[sš]ak)\s+(?P<item>.+?)\s+{amount_tok}$",
            cleaned,
            flags=re.IGNORECASE,
        )
        if m:
            item = _clean_item(m.group("item"))
            if item:
                return item, _parse_amount(m.group("amount"))

    return None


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

    if not clean.startswith("!"):
        expense = _try_parse_expense(clean)
        if expense:
            item, amount = expense
            db.add_expense(item, amount, created_at)
            return f"Trosak upisan: {item} - {amount:.2f} KM"

    task_triggers = ("!", "podsjeti", "sutra", "zovi", "kupi", "plati", "uradi")
    if clean.startswith("!") or lower.startswith(task_triggers):
        task_text = clean.lstrip("!").strip()
        tid = db.add_task(task_text, created_at)
        return f"Obaveza #{tid}: {task_text}"

    db.add_note(clean, created_at)
    _sync_note_to_notion(clean, created_at)
    return "Biljeska sacuvana."
