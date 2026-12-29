"""WhatsApp chat-export parser and idempotency key helpers."""

import hashlib
import re
from datetime import datetime
from typing import Any


# Matches Android ("12/12/2026, 10:32 am - Name: text") and iOS ("[12/12/26, 10:32:00 AM] Name: text")
_WA_LINE_RE = re.compile(
    r"^(?:\[)?(\d{1,2}[/-]\d{1,2}[/-]\d{2,4}),\s*"
    r"(\d{1,2}:\d{2}(?::\d{2})?(?:\s*[aApP][mM])?)(?:\])?\s*[-–]?\s*"
    r"([^:]+?):\s*(.*)$"
)

_DATE_FORMATS = (
    "%d/%m/%Y %I:%M %p",
    "%d/%m/%y %I:%M %p",
    "%d/%m/%Y %I:%M:%S %p",
    "%d/%m/%y %I:%M:%S %p",
    "%d/%m/%Y %H:%M",
    "%d/%m/%y %H:%M",
    "%d-%m-%Y %H:%M",
    "%d-%m-%y %H:%M",
)


def _to_iso_timestamp(date_part: str, time_part: str) -> str:
    normalized = f"{date_part.strip()} {time_part.strip().upper()}"
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(normalized, fmt).isoformat()
        except ValueError:
            continue
    return f"{date_part.strip()} {time_part.strip()}"


def make_idempotency_key(sender: str, timestamp: str, text: str) -> str:
    """Create a deterministic hash so duplicate message uploads never double-apply."""
    raw = f"{sender.strip().lower()}|{timestamp.strip()}|{text.strip()}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def parse_whatsapp_export(content: str) -> list[dict[str, Any]]:
    """Parse raw WhatsApp .txt export text into structured message dicts."""
    messages: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None

    for raw_line in content.splitlines():
        line = raw_line.strip("\ufeff\r")
        match = _WA_LINE_RE.match(line)
        if match:
            if current is not None:
                messages.append(current)
            date_part, time_part, sender, body = match.groups()
            ts = _to_iso_timestamp(date_part, time_part)
            current = {
                "sender": sender.strip(),
                "timestamp": ts,
                "text": body.strip(),
            }
        elif current is not None and line.strip():
            # Continuation line for a multi-line WhatsApp note
            current["text"] = f"{current['text']}\n{line.strip()}"

    if current is not None:
        messages.append(current)

    for item in messages:
        item["idempotency_key"] = make_idempotency_key(
            item["sender"], item["timestamp"], item["text"]
        )
    return messages
