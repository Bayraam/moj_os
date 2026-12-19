moj_os

Personal Telegram assistant and local workflow (tasks, expenses, notes, reminders, voice input, Notion sync, and email digests) running in Docker.

Key Features

Natural text & voice input: parses notes, expenses, and tasks (core/parser.py, interfaces/telegram_bot.py) and transcribes voice messages (modules/voice_transcriber.py).

Reminders: schedules and periodically checks notifications in a SQLite database (modules/reminders.py, Europe/Sarajevo timezone).

Privacy-focused multi-account IMAP digest: fetches unread messages across accounts while filtering OTP/security/promo senders and using SHOW_BODY_CHARS = 0 (sender and subject only in Telegram, no email bodies).

Reports & utilities: monthly stats, month-over-month comparisons, daily focus, .notion syncing, and Downloads cleanup (modules/notion_sync.py, modules/downloads_cleaner.py, modules/exporter.py).

Project Structure

core/ — config, database (db.py), extensions, and parser

interfaces/ — Telegram bot and CLI

modules/ — email_digest.py, reminders.py, voice_transcriber.py, notion_sync.py, downloads_cleaner.py, exporter.py

scripts/ — helper scripts (e.g. backup_db.ps1)

docker-compose.yml, Dockerfile, .env.example

Configuration (.env)

Never commit .env (already ignored in .gitignore). For multiple Gmail accounts, use Google App Passwords (16 characters, no spaces) on a single line:

BOT_TOKEN=
ALLOWED_USER_ID=
IMAP_ACCOUNTS=imap.gmail.com:993:account1@gmail.com:APP_PASS_1;imap.gmail.com:993:account2@gmail.com:APP_PASS_2
NOTION_TOKEN=
NOTION_PAGE_ID=

Running (Docker Compose)

docker compose up -d --build

If you only changed .env:

docker compose up -d --force-recreate

Telegram Commands

Both .command and /command forms are supported:

.danas — open tasks, today's expenses, notes, and monthly total

.biljeske / .zadnje — recent entries with IDs

.sedmica — weekly summary and export status

.mjeseci [YYYY-MM] / .stat [YYYY-MM] — spending comparison and statistics

.fokus [goal1 | goal2 | goal3] / .fokus gotovo <1-3> — daily focus

.nadji <query> — search across the database

.gotovo <id> / .obrisi <biljeska|obaveza|trosak> <id> — manage entries

.ispravi <text> — re-process the last voice message

.podsjeti [time + text] — list or schedule reminders

.email — digest of top unread emails

.notion [text] — send a note to Notion

.ocisti_downloads [apply] — dry-run or move files

.pomoc — command list

Security & Privacy

Keep all secrets, tokens, and personal data strictly in .env, and keep local data/caches (data/, backups/, hf_cache/) out of Git.

Set ALLOWED_USER_ID so only your Telegram account can trigger commands.

If a password or token ever enters Git history, revoke and rotate it (deleting it in a new commit is not enough).