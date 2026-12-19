
```markdown
# moj_os

Personal CLI and Telegram assistant (Tiki) for tasks, expenses, notes, reminders, multi-account email digests, and local voice transcription.

## Highlights

- **Natural-language parsing** (`core/parser.py`) for expenses (`KM`, `EUR`, number words), reminders (`za 15 min`, `sutra u 09:00`), tasks, and notes.
- **SQLite storage** (`core/db.py`, `core/extensions.py`, `modules/reminders.py`) with undo, reclassification, search, exports, and daily focus goals.
- **Telegram bot** (`interfaces/telegram_bot.py`) with `.dot` and `/slash` commands, inline voice reclassification, scheduled reminders, and morning digest.
- **Multi-account IMAP digest** (`modules/email_digest.py`) prioritizing human/work mail while filtering out OTP, security alerts, and promos.
- **Local Whisper transcription** (`modules/voice_transcriber.py`) via `faster-whisper` + `ffmpeg`.
- **Safe housekeeping** (`modules/downloads_cleaner.py` with dry-run default, `scripts/backup.db.ps1` with retention).

## Project Layout

```text
moj_os/
├── core/
│   ├── config.py
│   ├── db.py
│   ├── extensions.py
│   └── parser.py
├── interfaces/
│   ├── cli.py
│   └── telegram_bot.py
├── modules/
│   ├── downloads_cleaner.py
│   ├── email_digest.py
│   ├── exporter.py
│   ├── notion_sync.py
│   ├── reminders.py
│   └── voice_transcriber.py
├── scripts/
│   └── backup.db.ps1
├── Dockerfile
├── docker-compose.yml
├── .dockerignore
└── .gitignore
```

## Quick Start

### Local (CLI)

```bash
python -m interfaces.cli "kafa 3.5"
python -m interfaces.cli "! zovi zubara"
python -m interfaces.cli danas
```

### Docker (Telegram Bot)

```bash
cp .env.example .env   # fill BOT_TOKEN, ALLOWED_USER_ID, optional IMAP / Notion vars
docker compose up -d --build
```

## Environment Variables

| Variable | Purpose | Required |
| --- | --- | --- |
| `BOT_TOKEN` | Telegram Bot API token | Yes (bot) |
| `ALLOWED_USER_ID` | Restrict bot access to your Telegram user ID | Recommended |
| `WHISPER_MODEL` | `faster-whisper` model size (default: `small`) | No |
| `WHISPER_LANGUAGE` | Transcription language code or `auto` (default: `bs`) | No |
| `IMAP_ACCOUNTS` | Semicolon/newline list: `host:port:user:pass` | No |
| `IMAP_HOST`, `IMAP_PORT`, `IMAP_USER`, `IMAP_PASS` | Single IMAP account fallback | No |
| `NOTION_TOKEN`, `NOTION_PAGE_ID` | Auto-sync notes to Notion | No |

## Core Commands

- **Daily overview:** `.danas`, `.sedmica`, `.mjeseci [YYYY-MM]`, `.stat [YYYY-MM]`
- **Entries:** `.biljeske`, `.zadnje`, `.nadji <query>`, `.gotovo <id>`, `.obrisi <kind> <id>`
- **Focus & reminders:** `.fokus [a | b | c]`, `.podsjeti [when + text]`
- **Integrations & tools:** `.email`, `.notion [text]`, `.ispravi <text>`, `.ocisti_downloads [apply]`, `.pomoc`

## Security Notes

Keep local state out of Git: `.env`, `data/*.db*`, `backups/`, `exports/`, `hf_cache/`, and `data/tmp_voice/` are ignored via `.gitignore` and `.dockerignore`.
```
