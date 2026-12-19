import email
from email.header import decode_header
import email.message
import html
import imaplib
import os
import re

# Fokus na ljudske poruke, poslove, rokove i sastanke (bez OTP/security)
PRIORITY_KEYWORDS = (
    "interview", "meeting", "sastanak", "rok", "deadline",
    "reply", "odgovor", "ponuda", "offer", "project", "projekat",
)

# Poruke koje ne želiš da prolaze kroz Telegram
BLOCKED_KEYWORDS = (
    "otp", "one-time", "verification code", "kod za potvrdu",
    "reset password", "password reset", "security alert", "2fa",
    "login attempt", "sign-in", "recover",
)

BLOCKED_SENDERS = (
    "noreply", "no-reply", "donotreply", "newsletter", "marketing", "promo",
)

# 0 = prikazuje samo pošiljaoca i naslov (bez tijela emaila u Telegramu)
SHOW_BODY_CHARS = 0


def _load_accounts() -> list[tuple[str, int, str, str]]:
    raw_multi = os.getenv("IMAP_ACCOUNTS", "").strip()
    accounts: list[tuple[str, int, str, str]] = []

    if raw_multi:
        for entry in re.split(r"[;\n]+", raw_multi):
            entry = entry.strip()
            if not entry:
                continue
            parts = [p.strip() for p in entry.split(":")]
            if len(parts) < 4:
                continue
            host = parts[0]
            port = int(parts[1] or "993")
            user = parts[2]
            password = ":".join(parts[3:])
            if host and user and password:
                accounts.append((host, port, user, password))
        if accounts:
            return accounts

    host = os.getenv("IMAP_HOST", "").strip()
    user = os.getenv("IMAP_USER", "").strip()
    password = os.getenv("IMAP_PASS", "").strip()
    port = int(os.getenv("IMAP_PORT", "993"))
    if host and user and password:
        return [(host, port, user, password)]
    return []


def is_email_configured() -> bool:
    return len(_load_accounts()) > 0


def _decode_mime(value: str | None) -> str:
    if not value:
        return ""
    parts = decode_header(value)
    out = []
    for chunk, enc in parts:
        if isinstance(chunk, bytes):
            out.append(chunk.decode(enc or "utf-8", errors="replace"))
        else:
            out.append(str(chunk))
    return "".join(out).strip()


def _decode_part(part: email.message.Message) -> str:
    payload = part.get_payload(decode=True)
    if not isinstance(payload, bytes):
        return ""
    return payload.decode(part.get_content_charset() or "utf-8", errors="replace")


def _strip_html(raw_html: str) -> str:
    cleaned = re.sub(r"<(style|script)[^>]*>.*?</\1>", " ", raw_html, flags=re.S | re.I)
    cleaned = re.sub(r"<[^>]+>", " ", cleaned)
    return html.unescape(cleaned)


def _extract_body(msg: email.message.Message) -> str:
    html_fallback = ""

    if msg.is_multipart():
        for part in msg.walk():
            ctype = part.get_content_type()
            disp = str(part.get("Content-Disposition") or "")
            if "attachment" in disp.lower():
                continue
            if ctype == "text/plain":
                text = _decode_part(part).strip()
                if text:
                    return text
            elif ctype == "text/html" and not html_fallback:
                html_fallback = _decode_part(part)
    else:
        ctype = msg.get_content_type()
        if ctype == "text/plain":
            return _decode_part(msg)
        if ctype == "text/html":
            html_fallback = _decode_part(msg)

    if html_fallback:
        return _strip_html(html_fallback)
    return ""


def _fetch_account_emails(
    host: str,
    port: int,
    user: str,
    password: str,
) -> tuple[list[tuple[int, str, str, str, str]], int, int, str | None]:
    items: list[tuple[int, str, str, str, str]] = []
    account_label = user.split("@")[0]
    filtered_out = 0

    try:
        with imaplib.IMAP4_SSL(host, port, timeout=20) as mail:
            mail.login(user, password)
            mail.select("INBOX")
            status, data = mail.search(None, "UNSEEN")
            if status != "OK" or not data or not data[0]:
                return [], 0, 0, None

            ids = data[0].split()[-25:]
            for msg_id in reversed(ids):
                st, msg_data = mail.fetch(msg_id, "(RFC822)")
                if st != "OK" or not msg_data:
                    continue
                raw = msg_data[0][1] if isinstance(msg_data[0], tuple) else None
                if not raw:
                    continue
                msg = email.message_from_bytes(raw)
                sender = _decode_mime(msg.get("From"))
                subject = _decode_mime(msg.get("Subject")) or "(bez naslova)"
                body = re.sub(r"\s+", " ", _extract_body(msg)).strip()[:300]

                hay = f"{sender} {subject} {body}".lower()
                sender_low = sender.lower()

                if any(s in sender_low for s in BLOCKED_SENDERS):
                    filtered_out += 1
                    continue
                if any(k in hay for k in BLOCKED_KEYWORDS):
                    filtered_out += 1
                    continue

                score = sum(2 for kw in PRIORITY_KEYWORDS if kw in hay)
                snippet = body[:SHOW_BODY_CHARS] if SHOW_BODY_CHARS > 0 else ""
                items.append((score, account_label, sender, subject, snippet))

            return items, len(ids), filtered_out, None
    except Exception as exc:
        return [], 0, 0, f"{account_label}: {exc}"


def fetch_important_emails_summary(limit: int = 5) -> str:
    accounts = _load_accounts()
    if not accounts:
        return "Email nije konfigurisan (dodaj IMAP_ACCOUNTS ili IMAP_HOST, IMAP_USER, IMAP_PASS u .env)."

    all_scored: list[tuple[int, str, str, str, str]] = []
    total_scanned = 0
    total_filtered = 0
    errors: list[str] = []

    for host, port, user, password in accounts:
        items, count, filtered_out, err = _fetch_account_emails(host, port, user, password)
        total_scanned += count
        total_filtered += filtered_out
        all_scored.extend(items)
        if err:
            errors.append(err)

    if not all_scored and errors:
        return "Greška pri čitanju emaila: " + " | ".join(errors)

    if not all_scored:
        if total_filtered > 0:
            return f"Nema važnih nepročitanih emailova (sakriveno {total_filtered} sistemskih/promo poruka)."
        return "Nema nepročitanih emailova."

    all_scored.sort(key=lambda x: x[0], reverse=True)
    top = all_scored[:limit]

    lines = [f"📬 Najbitniji nepročitani emailovi ({len(top)}/{total_scanned}, {len(accounts)} računa):"]
    for score, account_label, sender, subject, snippet in top:
        badge = "🔥 " if score >= 2 else "• "
        short_sender = sender.split("<")[0].strip().strip('"')[:26]
        lines.append(f"{badge}[{account_label}] {short_sender}: {subject}")
        if snippet:
            lines.append(f"   {snippet}")

    if total_filtered > 0:
        lines.append(f"\n🔒 Sakriveno: {total_filtered} (OTP/security/noreply/promo)")
    if errors:
        lines.append("\n⚠️ Greške na računima: " + " | ".join(errors))

    return "\n".join(lines)
