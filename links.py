"""Signed, single-use, expiring approval links using standard-library HMAC."""

import base64
import hashlib
import hmac
import json
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

import config
import database


def _sign(payload_b64: str, secret_key: str) -> str:
    sig = hmac.new(
        secret_key.encode("utf-8"),
        payload_b64.encode("utf-8"),
        hashlib.sha256,
    ).digest()
    return base64.urlsafe_b64encode(sig).decode("ascii").rstrip("=")


def create_signed_link_token(
    approval_id: int,
    action: str,
    bound_user: str,
    expiry_minutes: int | None = None,
    secret_key: str | None = None,
    db_path: str | None = None,
) -> str:
    """Create a signed, expiring, single-use token stored in link_tokens."""
    minutes = expiry_minutes if expiry_minutes is not None else config.LINK_EXPIRY_MINUTES
    expires_at = datetime.now(timezone.utc) + timedelta(minutes=minutes)
    token_id = secrets.token_urlsafe(16)

    database.create_link_token(
        token_id=token_id,
        approval_id=approval_id,
        action=action,
        bound_user=bound_user,
        expires_at=expires_at.isoformat(),
        db_path=db_path,
    )

    payload = {
        "tid": token_id,
        "aid": approval_id,
        "act": action,
        "usr": bound_user,
        "exp": expires_at.isoformat(),
    }
    raw_bytes = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    payload_b64 = base64.urlsafe_b64encode(raw_bytes).decode("ascii").rstrip("=")
    sig = _sign(payload_b64, secret_key or config.APP_SECRET_KEY)
    return f"{payload_b64}.{sig}"


def verify_and_consume_link_token(
    token: str,
    current_user: str,
    now: datetime | None = None,
    secret_key: str | None = None,
    db_path: str | None = None,
) -> tuple[bool, str, dict[str, Any] | None]:
    """Verify signature, expiry, bound user, and single-use status before consuming."""
    if "." not in token:
        return False, "Malformed approval link.", None

    payload_b64, given_sig = token.split(".", 1)
    expected_sig = _sign(payload_b64, secret_key or config.APP_SECRET_KEY)
    if not hmac.compare_digest(given_sig, expected_sig):
        return False, "Invalid or tampered approval link.", None

    padded = payload_b64 + "=" * (-len(payload_b64) % 4)
    try:
        payload = json.loads(base64.urlsafe_b64decode(padded).decode("utf-8"))
    except (ValueError, json.JSONDecodeError):
        return False, "Corrupted approval link payload.", None

    if payload.get("usr") != current_user:
        return False, "Link is bound to a different user.", None

    current_time = now or datetime.now(timezone.utc)
    expires_at = datetime.fromisoformat(payload["exp"])
    if current_time > expires_at:
        return False, "Approval link has expired.", None

    consumed = database.consume_link_token(payload["tid"], db_path=db_path)
    if not consumed:
        return False, "Approval link was already used or does not exist.", None

    return True, "ok", payload
