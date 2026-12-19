
```markdown
# moj_os

[![Python 3.12](https://img.shields.io/badge/python-3.12-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Docker](https://img.shields.io/badge/docker-compose-2496ED?logo=docker&logoColor=white)](https://docs.docker.com/compose/)
[![SQLite](https://img.shields.io/badge/storage-SQLite-003B57?logo=sqlite&logoColor=white)](https://www.sqlite.org/)

Personal CLI and Telegram assistant (**Tiki**) for tasks, expenses, notes, reminders, multi-account email digests, and local voice transcription.

---

## What It Does

- **Natural-language capture** (`core/parser.py`) — parses expenses (`KM`, `EUR`, number words), reminders (`za 15 min`, `sutra u 09:00`), tasks, and notes.
- **SQLite state & undo** (`core/db.py`, `core/extensions.py`, `modules/reminders.py`) — search, reclassification, exports, and daily focus goals.
- **Telegram bot** (`interfaces/telegram_bot.py`) — `.dot` and `/slash` commands, inline voice reclassification, scheduled reminders, and morning digest.
- **Multi-account IMAP digest** (`modules/email_digest.py`) — surfaces human and work mail while filtering out OTPs, security alerts, and promos.
- **Local voice transcription** (`modules/voice_transcriber.py`) — offline speech-to-text via `faster-whisper` and `ffmpeg`.
- **Safe housekeeping** (`modules/downloads_cleaner.py`, `scripts/backup.db.ps1`) — dry-run cleanup by default and rolling SQLite backups.

---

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
├── .dockerignore
├── .gitignore
├── Dockerfile
└── docker-compose.yml
```

---

## Quick Start

### CLI

```bash
python -m interfaces.cli "kafa 3.5"
python -m interfaces.cli "! zovi zubara"
python -m interfaces.cli danas
```

### Docker (Telegram Bot)

```bash
cp .env.example .env
docker compose up -d --build
```

---

## Commands

| Group | Commands |
| --- | --- |
| **Overview** | `.danas`, `.sedmica`, `.mjeseci [YYYY-MM]`, `.stat [YYYY-MM]` |
| **Entries** | `.biljeske`, `.zadnje`, `.nadji <query>`, `.gotovo <id>`, `.obrisi <kind> <id>` |
| **Focus & reminders** | `.fokus [a \| b \| c]`, `.podsjeti [when + text]` |
| **Tools & sync** | `.email`, `.notion [text]`, `.ispravi <text>`, `.ocisti_downloads [apply]`, `.pomoc` |

---

## Configuration

| Variable | Purpose | Required |
| --- | --- | --- |
| `BOT_TOKEN` | Telegram Bot API token | Yes (bot) |
| `ALLOWED_USER_ID` | Restrict bot access to your Telegram user ID | Recommended |
| `WHISPER_MODEL` | `faster-whisper` model size (`small` default) | No |
| `WHISPER_LANGUAGE` | Language code or `auto` (`bs` default) | No |
| `IMAP_ACCOUNTS` | Semicolon or newline list: `host:port:user:pass` | No |
| `IMAP_HOST`, `IMAP_PORT`, `IMAP_USER`, `IMAP_PASS` | Single IMAP account fallback | No |
| `NOTION_TOKEN`, `NOTION_PAGE_ID` | Sync notes to Notion | No |

---

## Privacy & Git Hygiene

Local runtime data stays out of Git and Docker build context via `.gitignore` and `.dockerignore`: `.env`, `data/*.db*`, `backups/`, `exports/`, `hf_cache/`, and `data/tmp_voice/`.
```
