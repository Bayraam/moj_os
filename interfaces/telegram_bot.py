import logging
import re
from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes, MessageHandler, filters
from core import config, db
from core.config import BASE_DIR
from core.parser import process_input
from modules.downloads_cleaner import clean_downloads

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)


def is_allowed(update: Update) -> bool:
    if not config.ALLOWED_USER_ID:
        return True
    user = update.effective_user
    return user is not None and str(user.id) == config.ALLOWED_USER_ID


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


async def cmd_danas(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_allowed(update) or not update.message:
        return
    await _reply_danas(update)


async def cmd_ocisti_downloads(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_allowed(update) or not update.message:
        return
    await _reply_ocisti_downloads(update, context.args or [])


async def on_dot_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_allowed(update) or not update.message or not update.message.text:
        return

    parts = update.message.text.strip().split()
    cmd = parts[0].lower()
    args = parts[1:]

    if cmd == ".danas":
        await _reply_danas(update)
        return
    if cmd == ".ocisti_downloads":
        await _reply_ocisti_downloads(update, args)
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
    await update.message.reply_text(f"Čuo sam: {transcript}\n\n{reply}")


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
    app = Application.builder().token(config.BOT_TOKEN).build()
    app.add_handler(CommandHandler("danas", cmd_danas))
    app.add_handler(CommandHandler("ocisti_downloads", cmd_ocisti_downloads))
    app.add_handler(MessageHandler(filters.TEXT & filters.Regex(re.compile(r"^\.")), on_dot_command))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_message))
    app.add_handler(MessageHandler(filters.VOICE, on_voice))
    app.add_error_handler(on_error)

    print("Telegram bot radi...")
    app.run_polling()


if __name__ == "__main__":
    main()
