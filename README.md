<div align="center">

```text
 ███╗   ███╗ ██████╗      ██╗      ██████╗ ███████╗
 ████╗ ████║██╔═══██╗     ██║     ██╔═══██╗██╔════╝
 ██╔████╔██║██║   ██║     ██║     ██║   ██║███████╗
 ██║╚██╔╝██║██║   ██║██   ██║     ██║   ██║╚════██║
 ██║ ╚═╝ ██║╚██████╔╝╚█████╔╝     ╚██████╔╝███████║
 ╚═╝     ╚═╝ ╚═════╝  ╚════╝       ╚═════╝ ╚══════╝
```

### Your life, one message away.

**Tiki** is a personal CLI + Telegram assistant that turns plain sentences into tasks, expenses, notes and reminders, and tells you what actually matters in your inbox.

<br>

[![Python 3.12](https://img.shields.io/badge/python-3.12-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/)
[![Docker](https://img.shields.io/badge/docker-compose-2496ED?style=for-the-badge&logo=docker&logoColor=white)](https://docs.docker.com/compose/)
[![SQLite](https://img.shields.io/badge/storage-SQLite-003B57?style=for-the-badge&logo=sqlite&logoColor=white)](https://www.sqlite.org/)
[![Telegram](https://img.shields.io/badge/interface-Telegram-26A5E4?style=for-the-badge&logo=telegram&logoColor=white)](https://core.telegram.org/bots/api)
[![Whisper](https://img.shields.io/badge/voice-faster--whisper-111111?style=for-the-badge&logo=openai&logoColor=white)](https://github.com/SYSTRAN/faster-whisper)
[![Local First](https://img.shields.io/badge/privacy-local--first-2ea44f?style=for-the-badge&logo=gnuprivacyguard&logoColor=white)](#-privacy--git-hygiene)

<br>

[**Quick Start**](#-quick-start) · [**Features**](#-features) · [**Commands**](#-commands) · [**Architecture**](#-architecture) · [**Configuration**](#-configuration)

</div>

---

## ✨ Why moj_os?

> Type like you talk. Tiki figures out the rest.

No forms, no dropdowns, no apps to open. Write `kafa 3.5` and it's an expense. Write `! zovi zubara` and it's a task. Send a voice message and it's transcribed **offline**, on your machine, then filed in the right place.

```text
┌─────────────────────────────────────────────────────────────┐
│  you   ▸  kafa 3.5                                          │
│  Tiki  ▸  ☕ Expense saved: 3.50 KM                          │
│                                                             │
│  you   ▸  ! zovi zubara                                     │
│  Tiki  ▸  ✅ Task added                                      │
│                                                             │
│  you   ▸  .podsjeti za 15 min  izvadi veš                   │
│  Tiki  ▸  ⏰ Reminder set                                    │
│                                                             │
│  you   ▸  🎤 (voice message)                                 │
│  Tiki  ▸  📝 Transcribed locally, pick a category below     │
└─────────────────────────────────────────────────────────────┘
```

<sub>Illustrative conversation. Exact replies may differ.</sub>

---

## 🚀 Features

<table>
<tr>
<td width="50%" valign="top">

### 🧠 Natural-language capture
Parses expenses (`KM`, `EUR`, number words), reminders (`za 15 min`, `sutra u 09:00`), tasks and notes from free text.

<sub><code>core/parser.py</code></sub>

</td>
<td width="50%" valign="top">

### 🗄️ SQLite state & undo
Search, reclassification, exports and daily focus goals, all backed by a single local database.

<sub><code>core/db.py</code> · <code>core/extensions.py</code> · <code>modules/reminders.py</code></sub>

</td>
</tr>
<tr>
<td width="50%" valign="top">

### 🤖 Telegram bot
`.dot` and `/slash` commands, inline voice reclassification, scheduled reminders and a morning digest.

<sub><code>interfaces/telegram_bot.py</code></sub>

</td>
<td width="50%" valign="top">

### 📬 Multi-account email digest
Surfaces human and work mail over IMAP while filtering out OTPs, security alerts and promos.

<sub><code>modules/email_digest.py</code></sub>

</td>
</tr>
<tr>
<td width="50%" valign="top">

### 🎙️ Local voice transcription
Offline speech-to-text via `faster-whisper` and `ffmpeg`. Your voice never leaves your machine.

<sub><code>modules/voice_transcriber.py</code></sub>

</td>
<td width="50%" valign="top">

### 🧹 Safe housekeeping
Downloads cleanup that is **dry-run by default**, plus rolling SQLite backups.

<sub><code>modules/downloads_cleaner.py</code> · <code>scripts/backup.db.ps1</code></sub>

</td>
</tr>
<tr>
<td width="50%" valign="top">

### ☑️ Interactive `.obrisi` picker
Inline checkbox menu (`☐` / `☑`) with filters (`All`, `⏰`, `✅`, `📝`, `💸`) for bulk-deleting reminders, tasks, notes and expenses. Direct deletion (`.obrisi <kind> <id>`) still works.

<sub><code>interfaces/telegram_bot.py</code></sub>

</td>
<td width="50%" valign="top">

### 🗣️ Voice reminders
Transcripts like `podsjeti me ...` are normalized and scheduled straight as reminders, instead of being saved as plain notes.

<sub><code>modules/voice_transcriber.py</code> · <code>modules/reminders.py</code></sub>

</td>
</tr>
</table>

---

## 🆕 v2 upgrade

<table>
<tr>
<td width="50%" valign="top">

### 💰 Category budgets
`.budzet` / `/budzet` shows the monthly overview and sets limits in KM. After every expense, Tiki warns you once you cross the **80%** threshold.

<sub><code>modules/budgets_v2.py</code></sub>

</td>
<td width="50%" valign="top">

### 🔥 Recurring habits & streaks
`.navika`, `.navike` and `.navika_gotovo <id>`, backed by a background check (`job_check_habits`) and its own database.

<sub><code>modules/recurring_v2.py</code> · <code>data/habits_v2.db</code></sub>

</td>
</tr>
<tr>
<td width="50%" valign="top">

### 📖 Book ideas & separate exports
`.knjiga <text>` captures an idea, and `.izvoz knjige [YYYY-MM]` exports the book notes separately as Markdown.

<sub><code>modules/smart_helpers.py</code></sub>

</td>
<td width="50%" valign="top">

### 💾 Backup & Docker
Local backup of the SQLite databases (`data/moj_os.db`, `data/reminders.db`) into `backups/` before rebuilding the `tiki-bot` container.

<sub><code>scripts/backup_db.ps1</code> · <code>docker-compose.yml</code></sub>

</td>
</tr>
</table>

---

## 🏗️ Architecture

```mermaid
flowchart LR
    U([👤 You]) -->|text / voice| TG[Telegram Bot]
    U -->|terminal| CLI[CLI]

    TG --> P{{core/parser}}
    CLI --> P

    TG -.->|voice| W[faster-whisper + ffmpeg]
    W --> P

    P --> DB[(SQLite)]
    DB <--> R[Reminders]
    DB <--> E[Exporter]
    DB <--> N[Notion Sync]

    IMAP[(IMAP accounts)] --> D[Email Digest]
    D --> TG
    R --> TG
```

<details>
<summary><b>📁 Project layout</b></summary>

<br>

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
│   ├── budgets_v2.py
│   ├── recurring_v2.py
│   ├── smart_helpers.py
│   └── voice_transcriber.py
├── scripts/
│   ├── backup.db.ps1
│   └── backup_db.ps1
├── .dockerignore
├── .gitignore
├── Dockerfile
└── docker-compose.yml
```

</details>

---

## ⚡ Quick Start

### 🖥️ CLI

```bash
python -m interfaces.cli "kafa 3.5"
python -m interfaces.cli "! zovi zubara"
python -m interfaces.cli danas
```

### 🐳 Docker (Telegram Bot)

```bash
cp .env.example .env     # add your BOT_TOKEN
docker compose up -d --build
```

That's it. Open Telegram, say hi to your bot, and type `.pomoc`.

---

## 🎮 Commands

| | Group | Commands |
| :-: | --- | --- |
| 📊 | **Overview** | `.danas` · `.sedmica` · `.mjeseci [YYYY-MM]` · `.stat [YYYY-MM]` |
| 📝 | **Entries** | `.biljeske` · `.zadnje` · `.nadji <query>` · `.gotovo <id>` · `.obrisi` (picker) · `.obrisi <kind> <id>` |
| 🎯 | **Focus & reminders** | `.fokus [a \| b \| c]` · `.podsjeti [when + text]` |
| 💰 | **Budgets & habits** | `.budzet` · `.navika` · `.navike` · `.navika_gotovo <id>` |
| 📖 | **Book** | `.knjiga <text>` · `.izvoz knjige [YYYY-MM]` |
| 🔧 | **Tools & sync** | `.email` · `.notion [text]` · `.ispravi <text>` · `.ocisti_downloads [apply]` · `.pomoc` |

---

## ⚙️ Configuration

| Variable | Purpose | Required |
| --- | --- | :-: |
| `BOT_TOKEN` | Telegram Bot API token | ✅ bot |
| `ALLOWED_USER_ID` | Restrict bot access to your Telegram user ID | ⭐ recommended |
| `WHISPER_MODEL` | `faster-whisper` model size (`small` default) | ➖ |
| `WHISPER_LANGUAGE` | Language code or `auto` (`bs` default) | ➖ |
| `IMAP_ACCOUNTS` | Semicolon or newline list: `host:port:user:pass` | ➖ |
| `IMAP_HOST`, `IMAP_PORT`, `IMAP_USER`, `IMAP_PASS` | Single IMAP account fallback | ➖ |
| `NOTION_TOKEN`, `NOTION_PAGE_ID` | Sync notes to Notion | ➖ |

> [!TIP]
> Always set `ALLOWED_USER_ID`. Without it, anyone who finds your bot can talk to it.

---

## 🔒 Privacy & Git Hygiene

Everything runs on your machine. Local runtime data stays out of Git and the Docker build context via `.gitignore` and `.dockerignore`:

| Ignored | What it is |
| --- | --- |
| `.env` | Secrets and tokens |
| `data/*.db*` | Your SQLite databases (including `habits_v2.db`) |
| `backups/` | Rolling DB backups |
| `exports/` | Exported data |
| `hf_cache/` | Downloaded Whisper models |
| `data/tmp_voice/` | Temporary voice files |

---

<div align="center">

**Built with ☕ and a lot of `kafa 3.5`**

</div>