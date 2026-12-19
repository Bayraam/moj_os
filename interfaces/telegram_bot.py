from datetime import time
import logging
import re
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)
from core import config, db, extensions
from core.config import BASE_DIR
from core.parser import process_input
from modules.downloads_cleaner import clean_downloads
from modules.notion_sync import append_notion_entry, is_notion_configured

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)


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
    }
    return mapping.get(k, k)


async def _reply_pomoc(update: Update):
    if not update.message:
        return

    lines = [
        "Tiki komande:",
        "- .danas — obaveze, današnji troškovi, bilješke i mjesečni zbir",
        "- .sedmica — pregled zadnjih 7 dana, kategorije, tagovi i status izvoza",
        "- .notion [tekst] — pošalji bilješku u Notion (ili zadnju bilješku)",
        "- .mjeseci [YYYY-MM] — poređenje potrošnje sa prethodnim mjesecom",
        "- .fokus [cilj1 | cilj2 | cilj3] ili .fokus gotovo <1-3> — dnevni fokus",
        "- .zadnje — zadnje bilješke i otvorene obaveze sa ID-ovima",
        "- .nadji <pojam> — pretraga obaveza, bilješki i troškova",
        "- .gotovo <id> — označi obavezu kao završenu",
        "- .obrisi <biljeska|obaveza|trosak> <id> — obriši konkretan unos",
        "- .stat [YYYY-MM] — statistika po mjesecima ili detalji mjeseca",
        "- .ocisti_downloads [apply] — dry-run ili premještanje fajlova",
        "- .pomoc — ovaj pregled",
        "\nRezervne / komande: /danas, /sedmica, /notion, /mjeseci, /fokus, /zadnje, /nadji, /gotovo, /obrisi, /stat, /ocisti_downloads, /pomoc",
        "Bilješke se automatski šalju u Notion; običan tekst ili glasovna poruka ide u parser.",
    ]
    await update.message.reply_text("\n".join(lines))


async def _reply_sedmica(update: Update, args: list[str]):
    if not update.message:
        return

    days = 7
    if args and args[0].isdigit():
        days = max(1, min(90, int(args[0])))

    digest = extensions.weekly_digest(days=days)
    exp_status = extensions.exports_status()
    await update.message.reply_text(f"{digest}\n- {exp_status}")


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
        sent_at = update.message.date.astimezone().strftime("%Y-%m-%d %H:%M")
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
    if not update.message:
        return

    if len(args) < 2 or not args[1].isdigit():
        await update.message.reply_text("Upotreba: .obrisi <biljeska|obaveza|trosak> <id>")
        return

    kind = _normalize_delete_kind(args[0])
    entry_id = int(args[1])
    result = db.delete_entry(kind, entry_id)
    if result:
        await update.message.reply_text(result)
    else:
        await update.message.reply_text(f"Nije pronađen unos ({kind} #{entry_id}).")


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


async def cmd_sedmica(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_allowed(update) or not update.message:
        return
    await _reply_sedmica(update, context.args or [])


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
    await context.bot.send_message(
        chat_id=int(config.ALLOWED_USER_ID),
        text=extensions.morning_digest_text(),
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
    if cmd == ".sedmica":
        await _reply_sedmica(update, args)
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

    sent_at = update.message.date.astimezone().strftime("%Y-%m-%d %H:%M")
    reply = process_input(update.message.text, created_at=sent_at)
    await update.message.reply_text(reply)


async def on_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_allowed(update) or not update.message or not update.message.text:
        return

    sent_at = update.message.date.astimezone().strftime("%Y-%m-%d %H:%M")
    reply = process_input(update.message.text, created_at=sent_at)
    await update.message.reply_text(reply)


async def on_voice(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_allowed(update) or not update.message or not update.message.voice:
        return

    tmp_dir = BASE_DIR / "data" / "tmp_voice"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    ogg_path = tmp_dir / f"{update.message.message_id}.ogg"

    try:
        tg_file = await update.message.voice.get_file()
        await tg_file.download_to_drive(custom_path=str(ogg_path))
        from modules.voice_transcriber import transcribe_audio

        transcript = transcribe_audio(ogg_path)
    finally:
        if ogg_path.exists():
            ogg_path.unlink(missing_ok=True)

    if not transcript:
        await update.message.reply_text("Nisam uspio prepoznati govor.")
        return

    sent_at = update.message.date.astimezone().strftime("%Y-%m-%d %H:%M")
    reply = process_input(transcript, created_at=sent_at)
    tags = extensions.extract_tags(transcript)
    tag_line = f"\nTagovi: {', '.join(f'#{t}' for t in tags)}" if tags else ""
    await update.message.reply_text(
        f"Čuo sam: {transcript}\n\n{reply}{tag_line}",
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
    app = Application.builder().token(config.BOT_TOKEN).build()
    app.add_handler(CommandHandler("pomoc", cmd_pomoc))
    app.add_handler(CommandHandler("sedmica", cmd_sedmica))
    app.add_handler(CommandHandler("notion", cmd_notion))
    app.add_handler(CommandHandler("mjeseci", cmd_mjeseci))
    app.add_handler(CommandHandler("fokus", cmd_fokus))
    app.add_handler(CommandHandler("nadji", cmd_nadji))
    app.add_handler(CommandHandler("obrisi", cmd_obrisi))
    app.add_handler(CommandHandler("zadnje", cmd_zadnje))
    app.add_handler(CommandHandler("danas", cmd_danas))
    app.add_handler(CommandHandler("ocisti_downloads", cmd_ocisti_downloads))
    app.add_handler(CommandHandler("gotovo", cmd_gotovo))
    app.add_handler(CommandHandler("stat", cmd_stat))
    app.add_handler(CallbackQueryHandler(on_callback, pattern=r"^(reclass:|undo:last$)"))
    app.add_handler(MessageHandler(filters.TEXT & filters.Regex(re.compile(r"^\.")), on_dot_command))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_message))
    app.add_handler(MessageHandler(filters.VOICE, on_voice))
    app.add_error_handler(on_error)

    if app.job_queue and config.ALLOWED_USER_ID:
        app.job_queue.run_daily(
            job_morning_digest,
            time=time(hour=8, minute=0),
            name="morning_digest",
        )

    print("Telegram bot radi...")
    app.run_polling()


if __name__ == "__main__":
    main()
