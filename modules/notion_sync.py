import json
import os
import urllib.error
import urllib.request
from datetime import datetime


def is_notion_configured() -> bool:
    return bool(os.getenv("NOTION_TOKEN", "").strip() and os.getenv("NOTION_PAGE_ID", "").strip())


def append_notion_entry(kind: str, text: str, created_at: str | None = None) -> tuple[bool, str]:
    token = os.getenv("NOTION_TOKEN", "").strip()
    page_id = os.getenv("NOTION_PAGE_ID", "").strip().replace("-", "")
    if not token or not page_id:
        return False, "Notion nije konfigurisan u .env"

    ts = created_at or datetime.now().strftime("%Y-%m-%d %H:%M")
    line = f"[{ts}] ({kind.upper()}) {text}"

    payload = {
        "children": [
            {
                "object": "block",
                "type": "paragraph",
                "paragraph": {
                    "rich_text": [{"type": "text", "text": {"content": line[:1900]}}],
                },
            }
        ]
    }

    req = urllib.request.Request(
        f"https://api.notion.com/v1/blocks/{page_id}/children",
        data=json.dumps(payload).encode("utf-8"),
        method="PATCH",
        headers={
            "Authorization": f"Bearer {token}",
            "Notion-Version": "2022-06-28",
            "Content-Type": "application/json",
        },
    )

    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            if 200 <= resp.status < 300:
                return True, "Upisano u Notion."
            return False, f"Notion HTTP {resp.status}"
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        return False, f"Notion greška {exc.code}: {body[:200]}"
    except Exception as exc:
        return False, f"Greška pri slanju u Notion: {exc}"

