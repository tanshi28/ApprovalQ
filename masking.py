"""PII masking and structured JSON logging utilities."""

import json
import logging
import re
from datetime import datetime, timezone
from typing import Any


# Patterns for phone numbers, emails, and large rupee amounts in logs
_PHONE_RE = re.compile(r"(?:\+?91[\s-]?)?[6-9]\d{2}[\dxX]{5,7}\d{1,2}|\b\d{10}\b")
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_AMOUNT_RE = re.compile(r"\b\d{4,}(?:/-)?\b")


def mask_text(text: str, mask_amounts: bool = False) -> str:
    """Replace phone numbers, emails (and optionally amounts) before writing logs."""
    if not text:
        return ""
    cleaned = _PHONE_RE.sub("[PHONE_MASKED]", text)
    cleaned = _EMAIL_RE.sub("[EMAIL_MASKED]", cleaned)
    if mask_amounts:
        cleaned = _AMOUNT_RE.sub("[AMOUNT_MASKED]", cleaned)
    return cleaned


def mask_dict(data: dict[str, Any]) -> dict[str, Any]:
    """Return a shallow copy of a log dictionary with string fields masked."""
    masked: dict[str, Any] = {}
    for key, value in data.items():
        if isinstance(value, str):
            masked[key] = mask_text(value)
        elif isinstance(value, dict):
            masked[key] = mask_dict(value)
        else:
            masked[key] = value
    return masked


def _get_logger() -> logging.Logger:
    logger = logging.getLogger("approvalq")
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(message)s"))
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
    return logger


_LOGGER = _get_logger()


def log_event(
    event: str,
    level: str = "INFO",
    request_id: str = "",
    duration_ms: float | None = None,
    **extra: Any,
) -> dict[str, Any]:
    """Emit one structured JSON log line with PII masked."""
    payload: dict[str, Any] = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "level": level.upper(),
        "event": event,
        "request_id": request_id,
    }
    if duration_ms is not None:
        payload["duration"] = f"{round(duration_ms, 2)}ms"
    payload.update(mask_dict(extra))

    line = json.dumps(payload, ensure_ascii=False)
    log_fn = getattr(_LOGGER, level.lower(), _LOGGER.info)
    log_fn(line)
    return payload
