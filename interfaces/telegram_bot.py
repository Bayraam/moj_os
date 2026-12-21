import asyncio
from datetime import datetime, time
import logging
from pathlib import Path
import re
import sqlite3
from zoneinfo import ZoneInfo
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.error import TimedOut
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)
from telegram.request import HTTPXRequest
from core import config, db, extensions
from core.config import BASE_DIR
from core.parser import parse_reminder_text, process_input
from modules.budgets_v2 import (
    check_budget_alert,
    format_budget_report,
    guess_category,
    init_budgets_db,
    parse_budget_command,
    set_budget,
)
from modules.delete_picker import (
    cancel_session,
    create_session,
    delete_selected,
    render_picker,
    set_filter,
    toggle_item,
)
from modules.downloads_cleaner import clean_downloads
from modules.email_digest import fetch_important_emails_summary, is_email_configured
from modules.notion_sync import append_notion_entry, is_notion_configured
from modules.recurring_v2 import (
    add_recurring_habit,
    init_recurring_db,
    mark_habit_done,
    parse_recurring_text,
    pop_due_habits,
)
from modules.reminders import (
    add_reminder,
    init_reminders_db,
    list_pending_reminders,
    pop_due_reminders,
)
from modules.smart_helpers import (
    export_month_files,
    format_book_idea_entry,
    is_book_idea,
    normalize_book_idea_transcript,
)

TZ = ZoneInfo("Europe/Sarajevo")
MOJ_OS_DB = str(BASE_DIR / "data" / "moj_os.db")
HABITS_DB = str(BASE_DIR / "data" / "habits_v2.db")

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)


def _get_db_path() -> str:
    db_path = getattr(config, "DB_PATH", None)
    if db_path:
        return str(db_path)
    reminders_path = BASE_DIR / "data" / "reminders.db"
    if reminders_path.exists():
        return str(reminders_path)
    return MOJ_OS_DB


def _delete_reminder_by_id(reminder_id: int) -> bool:
    conn = sqlite3.connect(_get_db_path())
    try:
        with conn:
            cur = conn.execute("DELETE FROM reminders WHERE id = ?", (reminder_id,))
            return cur.rowcount > 0
    except sqlite3.Error:
        return False
    finally:
        conn.close()


def _normalize_voice_reminder(transcript: str) -> str | None:
    cleaned = re.sub(r"\s+", " ", transcript.strip())
    match = re.search(
        r"(?:^|[\s,.;:!?]+)(?:također\s+|isto\s+|i\s+)?\.?(?:podjeti|podsjeti|podsjetnik)(?:\s+me)?\s+(.+)$",
        cleaned,
        flags=re.IGNORECASE,
    )
    if match:
        return match.group(1).strip()

    fallback = re.search(
        r"(?:^|[\s,.;:!?]+)(?:nemoj\s+zaboraviti|ne\s+zaboravi)\s+(.+)$",
        cleaned,
        flags=re.IGNORECASE,
    )
    if fallback:
        return fallback.group(1).strip()

    return None


def is_allowed(update: Update) -> bool:
    if not config.ALLOWED_USER_ID:
        return True
    user = update.effective_user
    return user is not None and str(user.id) == config.ALLOWED_USER_ID


def _voice_reclassify_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("Bilješka", callback_data="reclass:note"),
                InlineKeyboardButton("Trošak", callback_data="reclass:expense"),
                InlineKeyboardButton("Obaveza", callback_data="reclass:task"),
            ],
            [
                InlineKeyboardButton("Poništi", callback_data="undo:last"),
            ],
        ]
    )


def _normalize_delete_kind(raw_kind: str) -> str:
    k = raw_kind.strip().lower()
    mapping = {
        "biljeska": "biljeska",
        "bilješka": "biljeska",
        "biljesku": "biljeska",
        "bilješku": "biljeska",
        "biljeske": "biljeska",
        "bilješke": "biljeska",
        "obaveza": "obaveza",
        "obavezu": "obaveza",
        "obaveze": "obaveza",
        "trosak": "trosak",
        "trošak": "trosak",
        "troska": "trosak",
        "troška": "trosak",
        "troskove": "trosak",
        "troškove": "trosak",
        "podsjetnik": "podsjetnik",
        "podsjetnici": "podsjetnik",
        "reminder": "podsjetnik",
    }
    return mapping.get(k, k)


def _maybe_budget_alert(text: str, reply: str, month_str: str | None = None) -> str:
    low_reply = (reply or "").lower()
    looks_like_expense = (
        "trošak" in low_reply
        or "trosak" in low_reply
        or bool(re.search(r"\b\d+(?:[.,]\d+)?\s*(?:km|bam|eur|€)\b", (text or "").lower()))
    )
    if not looks_like_expense:
        return ""
    cat = guess_category(text)
    alert = check_budget_alert(cat, month_str=month_str, db_path=MOJ_OS_DB)
    return f"\n{alert}" if alert else ""


def _list_habits_text() -> str:
    init_recurring_db(HABITS_DB)
    conn = sqlite3.connect(HABITS_DB)
    try:
        rows = conn.execute(
            """
            SELECT id, title, schedule_type, weekday, time_hm, streak, last_done_date
            FROM recurring_habits
            WHERE active = 1
            ORDER BY id
            """
        ).fetchall()
    finally:
        conn.close()

    if not rows:
        return "Nema aktivnih navika. Primjer: .navika svaki dan u 22:00 pisi knjigu"

    days = ("pon", "uto", "sri", "čet", "pet", "sub", "ned")
    lines = ["Aktivne navike:"]
    for hid, title, sched, weekday, time_hm, streak, last_done in rows:
        when = (
            f"svaki dan u {time_hm}"
            if sched == "daily"
            else f"svaki {days[int(weekday)] if weekday is not None else '?'} u {time_hm}"
        )
        done_info = f", zadnje: {last_done}" if last_done else ""
        lines.append(f"- #{hid} {title} ({when}, streak: {streak}{done_info})")
    lines.append("Označi završeno: .navika_gotovo <id>")
    return "\n".join(lines)


async def _reply_pomoc(update: Update):
    if not update.message:
        return

    lines = [
        "Tiki komande:",
        "- .danas — obaveze, današnji troškovi, bilješke i mjesečni zbir",
        "- .biljeske — zadnje bilješke sa ID-ovima",
        "- .knjiga <tekst> — dodaj ideju/citat/poglavlje za knjigu",
        "- .budzet [kategorija iznos] [YYYY-MM] — pregled ili postavljanje mjesečnog budžeta",
        "- .navika <svaki dan|dan u HH:MM ...> — dodaj ponavljajuću naviku",
        "- .navike — lista aktivnih navika i streakova",
        "- .navika_gotovo <id> — označi naviku završenom za danas i uvećaj streak",
        "- .sedmica — pregled zadnjih 7 dana, kategorije, tagovi i status izvoza",
        "- .izvoz [knjiga|knjige] [YYYY-MM] — izvoz bilješki/ideja i troškova",
        "- .notion [tekst] — pošalji bilješku u Notion (ili zadnju bilješku)",
        "- .mjeseci [YYYY-MM] — poređenje potrošnje sa prethodnim mjesecom",
        "- .fokus [cilj1 | cilj2 | cilj3] ili .fokus gotovo <1-3> — dnevni fokus",
        "- .zadnje — zadnje bilješke i otvorene obaveze sa ID-ovima",
        "- .nadji <pojam> — pretraga obaveza, bilješki i troškova",
        "- .gotovo <id> — označi obavezu kao završenu",
        "- .obrisi [podsjetnik|biljeska|obaveza|trosak] <id> — picker ili direktno brisanje",
        "- .ispravi <tekst> — ispravi zadnju glasovnu bilješku i ponovo parsiraj",
        "- .podsjeti [vrijeme + tekst] — lista ili zakazivanje notifikacije",
        "- .email — sažetak najbitnijih nepročitanih emailova",
        "- .stat [YYYY-MM] — statistika po mjesecima ili detalji mjeseca",
        "- .ocisti_downloads [apply] — dry-run ili premještanje fajlova",
        "- .pomoc — ovaj pregled",
        "\nRezervne / komande: /danas, /biljeske, /knjiga, /budzet, /navika, /navike, /navika_gotovo, /sedmica, /izvoz, /notion, /mjeseci, /fokus, /zadnje, /nadji, /gotovo, /obrisi, /ispravi, /podsjeti, /email, /stat, /ocisti_downloads, /pomoc",
        "Bilješke se automatski šalju u Notion; običan tekst ili glasovna poruka ide u parser.",
    ]
    await update.message.reply_text("\n".join(lines))


async def _reply_knjiga(update: Update, args: list[str]):
    if not update.message:
        return

    raw = " ".join(args).strip()
    if not raw:
        await update.message.reply_text("Upotreba: .knjiga <ideja, citat ili poglavlje>")
        return

    entry = format_book_idea_entry(raw)
    sent_at = update.message.date.astimezone(TZ).strftime("%Y-%m-%d %H:%M")
    reply = process_input(entry, created_at=sent_at)
    await update.message.reply_text(f"Sačuvana ideja za knjigu.\n{reply}")


async def _reply_budzet(update: Update, args: list[str]):
    if not update.message:
        return

    month = next((a for a in args if re.fullmatch(r"\d{4}-\d{2}", a)), None)
    filtered = [a for a in args if a != month]
    raw = " ".join(filtered).strip()

    if not raw:
        await update.message.reply_text(format_budget_report(month_str=month, db_path=MOJ_OS_DB))
        return

    parsed = parse_budget_command(raw)
    if not parsed:
        await update.message.reply_text("Upotreba: .budzet [kategorija iznos] [YYYY-MM]")
        return

    cat, limit_val = parsed
    try:
        set_budget(cat, limit_val, db_path=MOJ_OS_DB)
    except ValueError as exc:
        await update.message.reply_text(str(exc))
        return

    msg = f"Postavljen budžet [{cat}]: {limit_val:.2f} KM mjesečno."
    alert = check_budget_alert(cat, month_str=month, db_path=MOJ_OS_DB)
    if alert:
        msg += f"\n{alert}"
    await update.message.reply_text(msg)


async def _reply_navika(update: Update, args: list[str]):
    if not update.message:
        return

    raw = " ".join(args).strip()
    if not raw:
        await update.message.reply_text(_list_habits_text())
        return

    if not parse_recurring_text(raw):
        await update.message.reply_text(
            "Format: .navika svaki dan u 22:00 pisi knjigu ili .navika svaki ponedjeljak u 08:00 pregled"
        )
        return

    try:
        hid = add_recurring_habit(raw, db_path=HABITS_DB)
    except ValueError as exc:
        await update.message.reply_text(str(exc))
        return
    await update.message.reply_text(f"Dodana navika #{hid}.")


async def _reply_navike(update: Update):
    if not update.message:
        return
    await update.message.reply_text(_list_habits_text())


async def _reply_navika_gotovo(update: Update, args: list[str]):
    if not update.message:
        return

    if not args or not args[0].isdigit():
        await update.message.reply_text("Upotreba: .navika_gotovo <id>")
        return

    hid = int(args[0])
    now_local = datetime.now(TZ).replace(tzinfo=None)
    streak = mark_habit_done(hid, now=now_local, db_path=HABITS_DB)
    if streak is None:
        await update.message.reply_text(f"Nema aktivne navike #{hid}.")
        return
    await update.message.reply_text(f"Navika #{hid} označena kao završena. Trenutni streak: {streak}.")


async def _reply_biljeske(update: Update):
    if not update.message:
        return

    notes = db.get_recent_notes(limit=10)
    if not notes:
        await update.message.reply_text("Nema sačuvanih bilješki.")
        return

    lines = ["Zadnje bilješke:"]
    for n in reversed(notes):
        lines.append(f"{n['id']}. {n['text']}")
    await update.message.reply_text("\n".join(lines))


async def _reply_podsjeti(update: Update, args: list[str]):
    if not update.message:
        return

    raw = " ".join(args).strip()
    if not raw:
        pending = list_pending_reminders()
        if not pending:
            await update.message.reply_text(
                "Nema aktivnih podsjetnika. Primjer: .podsjeti za 20 min nazovi doktora"
            )
            return
        lines = ["Aktivni podsjetnici:"]
        for rid, text, due_iso in pending:
            due_str = datetime.fromisoformat(due_iso).astimezone(TZ).strftime("%Y-%m-%d %H:%M")
            lines.append(f"- #{rid} {due_str}: {text}")
        await update.message.reply_text("\n".join(lines))
        return

    due_at, task_text = parse_reminder_text(raw, tz_name="Europe/Sarajevo")
    if not due_at:
        await update.message.reply_text(
            "Nisam prepoznao vrijeme. Probaj: 'za 15 min', 'za 2 sata', 'sutra u 09:00'."
        )
        return

    rid = add_reminder(task_text, due_at)
    await update.message.reply_text(
        f"Podsjetnik #{rid} zakazan za {due_at.strftime('%Y-%m-%d %H:%M')}: {task_text}"
    )


async def _reply_email(update: Update):
    if not update.message:
        return
    summary = await asyncio.to_thread(fetch_important_emails_summary, 5)
    await update.message.reply_text(summary)


async def _reply_sedmica(update: Update, args: list[str]):
    if not update.message:
        return

    days = 7
    if args and args[0].isdigit():
        days = max(1, min(90, int(args[0])))

    digest = extensions.weekly_digest(days=days)
    exp_status = extensions.exports_status()
    await update.message.reply_text(f"{digest}\n- {exp_status}")


async def _reply_izvoz(update: Update, args: list[str]):
    if not update.message:
        return

    only_book = any(a.lower() in ("knjiga", "knjige", "ideje", "book") for a in args)
    month = next((a for a in args if re.fullmatch(r"\d{4}-\d{2}", a)), None)

    md_path, csv_path = export_month_files(
        month_str=month,
        moj_os_db=MOJ_OS_DB,
        out_dir=str(BASE_DIR / "data" / "exports"),
        only_book_ideas=only_book,
    )

    with open(md_path, "rb") as f_md:
        await update.message.reply_document(
            document=f_md,
            filename=Path(md_path).name,
        )

    if csv_path and not only_book:
        with open(csv_path, "rb") as f_csv:
            await update.message.reply_document(
                document=f_csv,
                filename=Path(csv_path).name,
            )


async def _reply_notion(update: Update, args: list[str]):
    if not update.message:
        return

    if not is_notion_configured():
        await update.message.reply_text(
            "Notion nije konfigurisan u .env (NOTION_TOKEN / NOTION_PAGE_ID)."
        )
        return

    custom_text = " ".join(args).strip()
    if custom_text:
        sent_at = update.message.date.astimezone(TZ).strftime("%Y-%m-%d %H:%M")
        ok, msg = append_notion_entry("biljeska", custom_text, created_at=sent_at)
        await update.message.reply_text(
            "Bilješka poslana u Notion." if ok else f"Greška pri slanju u Notion: {msg}"
        )
        return

    notes = db.get_recent_notes(limit=1)
    if not notes:
        await update.message.reply_text("Nema bilješki za slanje u Notion.")
        return

    n = notes[0]
    ok, msg = append_notion_entry("biljeska", n["text"], created_at=n["created_at"])
    await update.message.reply_text(
        f"Poslana zadnja bilješka u Notion (#{n['id']})."
        if ok
        else f"Greška pri slanju u Notion: {msg}"
    )


async def _reply_mjeseci(update: Update, args: list[str]):
    if not update.message:
        return

    month = args[0] if args and re.fullmatch(r"\d{4}-\d{2}", args[0]) else None
    await update.message.reply_text(extensions.month_comparison(month))


async def _reply_fokus(update: Update, args: list[str]):
    if not update.message:
        return

    if not args:
        await update.message.reply_text(extensions.format_focus_text())
        return

    if args[0].lower() == "gotovo" and len(args) > 1 and args[1].isdigit():
        done_goal = extensions.complete_focus_goal(int(args[1]))
        if done_goal:
            await update.message.reply_text(f"Završen fokus: {done_goal}")
        else:
            await update.message.reply_text("Nema fokus cilja pod tim rednim brojem.")
        return

    raw = " ".join(args)
    goals = [part.strip() for part in re.split(r"[|;]", raw) if part.strip()]
    saved = extensions.set_focus_goals(goals)
    if not saved:
        await update.message.reply_text("Upotreba: .fokus cilj1 | cilj2 | cilj3")
        return
    await update.message.reply_text("Sačuvan fokus:\n" + "\n".join(f"- {g}" for g in saved))


async def _reply_nadji(update: Update, args: list[str]):
    if not update.message:
        return

    query = " ".join(args).strip()
    if not query:
        await update.message.reply_text("Upotreba: .nadji <pojam>")
        return

    results = db.search_entries(query, limit=5)
    tasks = results["tasks"]
    notes = results["notes"]
    expenses = results["expenses"]

    if not tasks and not notes and not expenses:
        await update.message.reply_text(f"Nema rezultata za: {query}")
        return

    lines = [f"Rezultati za '{query}':"]

    if tasks:
        lines.append("\nObaveze:")
        for t in tasks:
            status = "GOTOVO" if t["done"] else "OTVORENO"
            lines.append(f"- #{t['id']} [{status}] {t['text']}")

    if notes:
        lines.append("\nBilješke:")
        for n in notes:
            lines.append(f"- #{n['id']} {n['text']} ({n['created_at']})")

    if expenses:
        lines.append("\nTroškovi:")
        for e in expenses:
            lines.append(f"- #{e['id']} {e['item']} ({e['amount']:.2f} KM, {e['created_at']})")

    await update.message.reply_text("\n".join(lines))


async def _reply_obrisi(update: Update, args: list[str]):
    if not update.message or not update.effective_user:
        return

    if not args:
        sid = create_session(update.effective_user.id, _get_db_path())
        text, kb = render_picker(sid, update.effective_user.id)
        await update.message.reply_text(text, reply_markup=kb, parse_mode="Markdown")
        return

    if len(args) < 2 or not args[1].isdigit():
        await update.message.reply_text(
            "Upotreba: .obrisi ili .obrisi <podsjetnik|biljeska|obaveza|trosak> <id>"
        )
        return

    kind = _normalize_delete_kind(args[0])
    entry_id = int(args[1])

    if kind == "podsjetnik":
        ok = _delete_reminder_by_id(entry_id)
        await update.message.reply_text(
            f"Obrisan podsjetnik #{entry_id}."
            if ok
            else f"Nije pronađen unos (podsjetnik #{entry_id})."
        )
        return

    result = db.delete_entry(kind, entry_id)
    if result:
        await update.message.reply_text(result)
    else:
        await update.message.reply_text(f"Nije pronađen unos ({kind} #{entry_id}).")


async def on_delete_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not query or not query.data or not is_allowed(update):
        return

    await query.answer()
    user_id = query.from_user.id
    parts = query.data.split(":")
    if len(parts) < 3 or parts[0] != "del":
        return

    action, sid = parts[1], parts[2]

    if action == "t" and len(parts) == 5:
        toggle_item(sid, user_id, parts[3], int(parts[4]))
        text, kb = render_picker(sid, user_id)
        await query.edit_message_text(text, reply_markup=kb, parse_mode="Markdown")
    elif action == "f" and len(parts) == 4:
        set_filter(sid, user_id, parts[3])
        text, kb = render_picker(sid, user_id)
        await query.edit_message_text(text, reply_markup=kb, parse_mode="Markdown")
    elif action == "c":
        count, labels = delete_selected(sid, user_id)
        msg = (
            f"Obrisano ({count}):\n" + "\n".join(labels)
            if count
            else "Nema označenih stavki za brisanje."
        )
        await query.edit_message_text(msg)
    elif action == "x":
        cancel_session(sid, user_id)
        await query.edit_message_text("Brisanje otkazano.")


async def _reply_ispravi(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    args: list[str],
):
    if not update.message:
        return

    new_text = " ".join(args).strip()
    if not new_text:
        await update.message.reply_text("Upotreba: .ispravi <tačan tekst zadnje glasovne>")
        return

    prev_text = context.user_data.get("last_voice_transcript")
    if not prev_text:
        await update.message.reply_text("Nema sačuvane glasovne poruke za ispravku.")
        return

    db.undo_last_entry()
    sent_at = update.message.date.astimezone(TZ).strftime("%Y-%m-%d %H:%M")
    normalized = normalize_book_idea_transcript(new_text) or new_text
    reply = process_input(normalized, created_at=sent_at)
    tags = extensions.extract_tags(normalized)
    tag_line = f"\nTagovi: {', '.join(f'#{t}' for t in tags)}" if tags else ""
    book_line = "\nKategorija: ideja za knjigu" if is_book_idea(normalized) else ""
    alert_line = _maybe_budget_alert(normalized, reply, month_str=sent_at[:7])

    context.user_data["last_voice_transcript"] = normalized
    context.user_data["last_voice_created_at"] = sent_at
    await update.message.reply_text(
        f"Ispravljeno u: {normalized}\n\n{reply}{tag_line}{book_line}{alert_line}",
        reply_markup=_voice_reclassify_keyboard(),
    )


async def _reply_zadnje(update: Update):
    if not update.message:
        return

    notes = db.get_recent_notes(limit=5)
    tasks = db.get_open_tasks()

    lines = ["Zadnje bilješke:"]
    if notes:
        for n in notes:
            lines.append(f"- #{n['id']} {n['text']} ({n['created_at']})")
    else:
        lines.append("Nema bilješki.")

    lines.append("\nOtvorene obaveze:")
    if tasks:
        for t in tasks[:5]:
            lines.append(f"- #{t['id']} {t['text']}")
    else:
        lines.append("Nema otvorenih obaveza.")

    await update.message.reply_text("\n".join(lines))


async def _reply_danas(update: Update):
    if not update.message:
        return

    tasks = db.get_open_tasks()
    lines = ["Otvorene obaveze:"]
    if tasks:
        for t in tasks:
            lines.append(f"{t['id']}. {t['text']}")
    else:
        lines.append("Nema otvorenih obaveza.")

    day_expenses, day_total = db.get_day_expenses()
    lines.append(f"\nDanas troškovi: {day_total:.2f} KM")
    for e in day_expenses[:5]:
        lines.append(f"- {e['item']} ({e['amount']:.2f} KM)")

    day_notes = db.get_day_notes(limit=5)
    lines.append("\nDanašnje bilješke:")
    if day_notes:
        for n in day_notes:
            lines.append(f"- #{n['id']} {n['text']}")
    else:
        lines.append("Nema bilješki za danas.")

    _, month_total = db.get_month_expenses()
    lines.append(f"\nOvaj mjesec: {month_total:.2f} KM")
    await update.message.reply_text("\n".join(lines))


async def _reply_ocisti_downloads(update: Update, args: list[str]):
    if not update.message:
        return

    apply = bool(args and args[0].lower() == "apply")
    try:
        actions = clean_downloads(apply=apply)
    except FileNotFoundError as exc:
        await update.message.reply_text(str(exc))
        return

    if not actions:
        await update.message.reply_text("Downloads je vec uredan (nema fajlova za premjestanje).")
        return

    mode = "PRIMIJENJENO" if apply else "DRY-RUN"
    lines = [f"Downloads [{mode}] — {len(actions)} fajlova:"]
    for src, dst, category in actions[:20]:
        lines.append(f"- {src.name} -> {category}/{dst.name}")
    if len(actions) > 20:
        lines.append(f"... i jos {len(actions) - 20} fajlova.")
    if not apply:
        lines.append("\nZa premjestanje posalji: .ocisti_downloads apply")

    await update.message.reply_text("\n".join(lines))


async def _reply_gotovo(update: Update, args: list[str]):
    if not update.message:
        return

    if not args or not args[0].isdigit():
        await update.message.reply_text("Upotreba: .gotovo <id>")
        return

    task_id = int(args[0])
    if db.complete_task(task_id):
        await update.message.reply_text(f"Obaveza #{task_id} označena kao završena.")
    else:
        await update.message.reply_text(f"Nema otvorene obaveze pod brojem #{task_id}.")


async def _reply_stat(update: Update, args: list[str]):
    if not update.message:
        return

    if args and re.fullmatch(r"\d{4}-\d{2}", args[0]):
        month = args[0]
        rows, total = db.get_month_expenses(month)
        if not rows:
            await update.message.reply_text(f"Nema troškova za {month}.")
            return
        lines = [f"Troškovi za {month} ({total:.2f} KM):"]
        for r in rows[:15]:
            lines.append(f"- {r['item']} ({r['amount']:.2f} KM)")
        if len(rows) > 15:
            lines.append(f"... i još {len(rows) - 15} stavki.")
        await update.message.reply_text("\n".join(lines))
        return

    stats = db.get_monthly_stats(limit=6)
    if not stats:
        await update.message.reply_text("Nema zabilježenih troškova.")
        return

    lines = ["Statistika po mjesecima:"]
    for row in stats:
        lines.append(f"- {row['month']}: {row['total']:.2f} KM ({row['count']} stavki)")
    lines.append("\nDetalji mjeseca: .stat YYYY-MM")
    await update.message.reply_text("\n".join(lines))


async def cmd_pomoc(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_allowed(update) or not update.message:
        return
    await _reply_pomoc(update)


async def cmd_knjiga(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_allowed(update) or not update.message:
        return
    await _reply_knjiga(update, context.args or [])


async def cmd_budzet(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_allowed(update) or not update.message:
        return
    await _reply_budzet(update, context.args or [])


async def cmd_navika(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_allowed(update) or not update.message:
        return
    await _reply_navika(update, context.args or [])


async def cmd_navike(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_allowed(update) or not update.message:
        return
    await _reply_navike(update)


async def cmd_navika_gotovo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_allowed(update) or not update.message:
        return
    await _reply_navika_gotovo(update, context.args or [])


async def cmd_biljeske(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_allowed(update) or not update.message:
        return
    await _reply_biljeske(update)


async def cmd_podsjeti(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_allowed(update) or not update.message:
        return
    await _reply_podsjeti(update, context.args or [])


async def cmd_email(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_allowed(update) or not update.message:
        return
    await _reply_email(update)


async def cmd_sedmica(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_allowed(update) or not update.message:
        return
    await _reply_sedmica(update, context.args or [])


async def cmd_izvoz(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_allowed(update) or not update.message:
        return
    await _reply_izvoz(update, context.args or [])


async def cmd_notion(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_allowed(update) or not update.message:
        return
    await _reply_notion(update, context.args or [])


async def cmd_mjeseci(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_allowed(update) or not update.message:
        return
    await _reply_mjeseci(update, context.args or [])


async def cmd_fokus(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_allowed(update) or not update.message:
        return
    await _reply_fokus(update, context.args or [])


async def cmd_nadji(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_allowed(update) or not update.message:
        return
    await _reply_nadji(update, context.args or [])


async def cmd_obrisi(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_allowed(update) or not update.message:
        return
    await _reply_obrisi(update, context.args or [])


async def cmd_ispravi(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_allowed(update) or not update.message:
        return
    await _reply_ispravi(update, context, context.args or [])


async def cmd_zadnje(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_allowed(update) or not update.message:
        return
    await _reply_zadnje(update)


async def cmd_danas(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_allowed(update) or not update.message:
        return
    await _reply_danas(update)


async def cmd_ocisti_downloads(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_allowed(update) or not update.message:
        return
    await _reply_ocisti_downloads(update, context.args or [])


async def cmd_gotovo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_allowed(update) or not update.message:
        return
    await _reply_gotovo(update, context.args or [])


async def cmd_stat(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_allowed(update) or not update.message:
        return
    await _reply_stat(update, context.args or [])


async def job_morning_digest(context: ContextTypes.DEFAULT_TYPE):
    if not config.ALLOWED_USER_ID:
        return
    parts = [extensions.morning_digest_text()]
    if is_email_configured():
        email_sum = await asyncio.to_thread(fetch_important_emails_summary, 3)
        parts.append(email_sum)
    await context.bot.send_message(
        chat_id=int(config.ALLOWED_USER_ID),
        text="\n\n".join(parts),
    )


async def job_check_reminders(context: ContextTypes.DEFAULT_TYPE):
    if not config.ALLOWED_USER_ID:
        return
    due = pop_due_reminders()
    for rid, text, _ in due:
        await context.bot.send_message(
            chat_id=int(config.ALLOWED_USER_ID),
            text=f"Podsjetnik #{rid}: {text}",
        )


async def job_check_habits(context: ContextTypes.DEFAULT_TYPE):
    if not config.ALLOWED_USER_ID:
        return
    now_local = datetime.now(TZ).replace(tzinfo=None)
    due = pop_due_habits(now=now_local, db_path=HABITS_DB)
    for hid, title, streak in due:
        await context.bot.send_message(
            chat_id=int(config.ALLOWED_USER_ID),
            text=f"Navika #{hid}: {title} (streak: {streak}) — potvrdi sa .navika_gotovo {hid}",
        )


async def on_dot_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_allowed(update) or not update.message or not update.message.text:
        return

    parts = update.message.text.strip().split()
    cmd = parts[0].lower()
    args = parts[1:]

    if cmd == ".pomoc":
        await _reply_pomoc(update)
        return
    if cmd == ".knjiga":
        await _reply_knjiga(update, args)
        return
    if cmd in (".budzet", ".budžet"):
        await _reply_budzet(update, args)
        return
    if cmd == ".navika":
        await _reply_navika(update, args)
        return
    if cmd == ".navike":
        await _reply_navike(update)
        return
    if cmd == ".navika_gotovo":
        await _reply_navika_gotovo(update, args)
        return
    if cmd in (".biljeske", ".bilješke"):
        await _reply_biljeske(update)
        return
    if cmd == ".podsjeti":
        await _reply_podsjeti(update, args)
        return
    if cmd == ".email":
        await _reply_email(update)
        return
    if cmd == ".sedmica":
        await _reply_sedmica(update, args)
        return
    if cmd == ".izvoz":
        await _reply_izvoz(update, args)
        return
    if cmd == ".notion":
        await _reply_notion(update, args)
        return
    if cmd == ".mjeseci":
        await _reply_mjeseci(update, args)
        return
    if cmd == ".fokus":
        await _reply_fokus(update, args)
        return
    if cmd == ".nadji":
        await _reply_nadji(update, args)
        return
    if cmd == ".obrisi":
        await _reply_obrisi(update, args)
        return
    if cmd == ".ispravi":
        await _reply_ispravi(update, context, args)
        return
    if cmd == ".zadnje":
        await _reply_zadnje(update)
        return
    if cmd == ".danas":
        await _reply_danas(update)
        return
    if cmd == ".ocisti_downloads":
        await _reply_ocisti_downloads(update, args)
        return
    if cmd == ".gotovo":
        await _reply_gotovo(update, args)
        return
    if cmd == ".stat":
        await _reply_stat(update, args)
        return

    sent_at = update.message.date.astimezone(TZ).strftime("%Y-%m-%d %H:%M")
    reply = process_input(update.message.text, created_at=sent_at)
    alert_line = _maybe_budget_alert(update.message.text, reply, month_str=sent_at[:7])
    await update.message.reply_text(f"{reply}{alert_line}")


async def on_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_allowed(update) or not update.message or not update.message.text:
        return

    sent_at = update.message.date.astimezone(TZ).strftime("%Y-%m-%d %H:%M")
    reply = process_input(update.message.text, created_at=sent_at)
    alert_line = _maybe_budget_alert(update.message.text, reply, month_str=sent_at[:7])
    await update.message.reply_text(f"{reply}{alert_line}")


async def on_voice(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_allowed(update) or not update.message or not update.message.voice:
        return

    tmp_dir = BASE_DIR / "data" / "tmp_voice"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    ogg_path = tmp_dir / f"{update.message.message_id}.ogg"

    try:
        tg_file = None
        for attempt in range(3):
            try:
                tg_file = await update.message.voice.get_file(
                    read_timeout=30,
                    write_timeout=30,
                )
                break
            except TimedOut:
                if attempt == 2:
                    raise
                await asyncio.sleep(1.5 * (attempt + 1))

        await tg_file.download_to_drive(custom_path=str(ogg_path))
        from modules.voice_transcriber import transcribe_audio

        transcript = await asyncio.to_thread(transcribe_audio, ogg_path)
    finally:
        if ogg_path.exists():
            ogg_path.unlink(missing_ok=True)

    if not transcript:
        await update.message.reply_text("Nisam uspio prepoznati govor.")
        return

    reminder_raw = _normalize_voice_reminder(transcript)
    if reminder_raw:
        due_at, task_text = parse_reminder_text(reminder_raw, tz_name="Europe/Sarajevo")
        if due_at:
            rid = add_reminder(task_text, due_at)
            await update.message.reply_text(
                f"Čuo sam: {transcript}\n\nPodsjetnik #{rid} zakazan za {due_at.strftime('%Y-%m-%d %H:%M')}: {task_text}"
            )
            return

    book_normalized = normalize_book_idea_transcript(transcript)
    input_text = book_normalized or transcript

    sent_at = update.message.date.astimezone(TZ).strftime("%Y-%m-%d %H:%M")
    reply = process_input(input_text, created_at=sent_at)
    tags = extensions.extract_tags(input_text)
    tag_line = f"\nTagovi: {', '.join(f'#{t}' for t in tags)}" if tags else ""
    book_line = "\nKategorija: ideja za knjigu" if is_book_idea(input_text) else ""
    alert_line = _maybe_budget_alert(input_text, reply, month_str=sent_at[:7])

    context.user_data["last_voice_transcript"] = input_text
    context.user_data["last_voice_created_at"] = sent_at

    await update.message.reply_text(
        f"Čuo sam: {transcript}\n\n{reply}{tag_line}{book_line}{alert_line}",
        reply_markup=_voice_reclassify_keyboard(),
    )


async def on_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not query or not is_allowed(update):
        return

    await query.answer()
    data = query.data or ""

    if data == "undo:last":
        result = db.undo_last_entry() or "Nema unosa za poništavanje."
    elif data.startswith("reclass:"):
        target_kind = data.split(":", 1)[1]
        result = db.reclassify_last_entry(target_kind)
    else:
        return

    base_text = query.message.text if query.message and query.message.text else ""
    updated_text = f"{base_text}\n\n[{result}]" if base_text else result
    try:
        await query.edit_message_text(updated_text)
    except Exception:
        if query.message:
            await query.message.reply_text(result)


async def on_error(update: object, context: ContextTypes.DEFAULT_TYPE):
    logging.exception("Greska u Telegram botu", exc_info=context.error)
    if isinstance(update, Update) and update.message:
        try:
            await update.message.reply_text("Doslo je do greske pri obradi poruke.")
        except Exception:
            pass


def main():
    if not config.BOT_TOKEN:
        raise SystemExit("Upisi BOT_TOKEN u .env fajl!")

    db.init_db()
    extensions.init_extensions_tables()
    init_reminders_db()
    init_budgets_db(MOJ_OS_DB)
    init_recurring_db(HABITS_DB)

    request = HTTPXRequest(
        connect_timeout=15.0,
        read_timeout=30.0,
        write_timeout=30.0,
        pool_timeout=30.0,
    )
    app = (
        Application.builder()
        .token(config.BOT_TOKEN)
        .request(request)
        .build()
    )
    app.add_handler(CommandHandler("pomoc", cmd_pomoc))
    app.add_handler(CommandHandler("knjiga", cmd_knjiga))
    app.add_handler(CommandHandler("budzet", cmd_budzet))
    app.add_handler(CommandHandler("navika", cmd_navika))
    app.add_handler(CommandHandler("navike", cmd_navike))
    app.add_handler(CommandHandler("navika_gotovo", cmd_navika_gotovo))
    app.add_handler(CommandHandler("biljeske", cmd_biljeske))
    app.add_handler(CommandHandler("podsjeti", cmd_podsjeti))
    app.add_handler(CommandHandler("email", cmd_email))
    app.add_handler(CommandHandler("sedmica", cmd_sedmica))
    app.add_handler(CommandHandler("izvoz", cmd_izvoz))
    app.add_handler(CommandHandler("notion", cmd_notion))
    app.add_handler(CommandHandler("mjeseci", cmd_mjeseci))
    app.add_handler(CommandHandler("fokus", cmd_fokus))
    app.add_handler(CommandHandler("nadji", cmd_nadji))
    app.add_handler(CommandHandler("obrisi", cmd_obrisi))
    app.add_handler(CommandHandler("ispravi", cmd_ispravi))
    app.add_handler(CommandHandler("zadnje", cmd_zadnje))
    app.add_handler(CommandHandler("danas", cmd_danas))
    app.add_handler(CommandHandler("ocisti_downloads", cmd_ocisti_downloads))
    app.add_handler(CommandHandler("gotovo", cmd_gotovo))
    app.add_handler(CommandHandler("stat", cmd_stat))
    app.add_handler(CallbackQueryHandler(on_delete_callback, pattern=r"^del:"))
    app.add_handler(CallbackQueryHandler(on_callback, pattern=r"^(reclass:|undo:last$)"))
    app.add_handler(MessageHandler(filters.TEXT & filters.Regex(re.compile(r"^\.")), on_dot_command))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_message))
    app.add_handler(MessageHandler(filters.VOICE, on_voice))
    app.add_error_handler(on_error)

    if app.job_queue and config.ALLOWED_USER_ID:
        app.job_queue.run_daily(
            job_morning_digest,
            time=time(hour=8, minute=0, tzinfo=TZ),
            name="morning_digest",
        )
        app.job_queue.run_repeating(
            job_check_reminders,
            interval=30,
            first=10,
            name="check_reminders",
        )
        app.job_queue.run_repeating(
            job_check_habits,
            interval=30,
            first=15,
            name="check_habits",
        )

    print("Telegram bot radi...")
    app.run_polling()


if __name__ == "__main__":
    main()
