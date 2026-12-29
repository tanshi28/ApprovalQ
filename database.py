"""Plain sqlite3 database schema and helper functions for ApprovalQ."""

import json
import sqlite3
from datetime import datetime, timezone
from typing import Any

import config


def get_connection(db_path: str | None = None) -> sqlite3.Connection:
    """Open a SQLite connection returning dictionary-like rows."""
    path = db_path or config.DATABASE_PATH
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    return conn


def init_db(db_path: str | None = None) -> None:
    """Create all ApprovalQ tables if they do not exist yet."""
    conn = get_connection(db_path)
    try:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                idempotency_key TEXT UNIQUE NOT NULL,
                sender TEXT NOT NULL,
                raw_text TEXT NOT NULL,
                msg_timestamp TEXT NOT NULL,
                status TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS extractions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                message_id INTEGER NOT NULL,
                message_type TEXT NOT NULL,
                fields_json TEXT NOT NULL,
                checks_json TEXT NOT NULL,
                confidence REAL NOT NULL,
                flags_json TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS approvals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                message_id INTEGER NOT NULL,
                message_type TEXT NOT NULL,
                summary TEXT NOT NULL,
                details_json TEXT NOT NULL,
                draft_reply TEXT NOT NULL,
                confidence REAL NOT NULL,
                flags_json TEXT NOT NULL,
                status TEXT NOT NULL,
                decision_by TEXT,
                decision_note TEXT,
                created_at TEXT NOT NULL,
                decided_at TEXT
            );

            CREATE TABLE IF NOT EXISTS movement_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                approval_id INTEGER NOT NULL,
                category TEXT NOT NULL,
                item TEXT NOT NULL,
                quantity INTEGER,
                from_site TEXT,
                to_site TEXT NOT NULL,
                needed_by TEXT,
                approved_by TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS ledger (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                approval_id INTEGER NOT NULL,
                supplier TEXT,
                lines_json TEXT NOT NULL,
                stated_total INTEGER,
                computed_total INTEGER NOT NULL,
                mismatch INTEGER NOT NULL,
                approved_by TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS llm_calls (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                message_id INTEGER,
                model TEXT NOT NULL,
                pass_number INTEGER NOT NULL,
                latency_ms REAL NOT NULL,
                input_tokens INTEGER NOT NULL,
                output_tokens INTEGER NOT NULL,
                cost_usd REAL NOT NULL,
                success INTEGER NOT NULL,
                error_type TEXT,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS overrides (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                approval_id INTEGER NOT NULL,
                field_name TEXT NOT NULL,
                old_value TEXT,
                new_value TEXT,
                reason TEXT NOT NULL,
                created_by TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS link_tokens (
                token_id TEXT PRIMARY KEY,
                approval_id INTEGER NOT NULL,
                action TEXT NOT NULL,
                bound_user TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                used_at TEXT
            );

            CREATE TABLE IF NOT EXISTS call_updates (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                spoken_with TEXT NOT NULL,
                summary TEXT NOT NULL,
                created_by TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS call_notifications (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                call_update_id INTEGER NOT NULL,
                approval_id INTEGER,
                recipient TEXT NOT NULL,
                reason TEXT NOT NULL,
                needs_clarification INTEGER NOT NULL,
                draft_message TEXT NOT NULL,
                status TEXT NOT NULL,
                decision_by TEXT,
                created_at TEXT NOT NULL,
                decided_at TEXT
            );
            """
        )
        conn.commit()
    finally:
        conn.close()


def check_db_health(db_path: str | None = None) -> bool:
    """Verify real database connectivity for /health."""
    conn = get_connection(db_path)
    try:
        row = conn.execute("SELECT 1 AS ok").fetchone()
        return bool(row and row["ok"] == 1)
    finally:
        conn.close()


def reset_db(db_path: str | None = None) -> None:
    """Clear all rows (used only in development/testing, blocked in production)."""
    conn = get_connection(db_path)
    try:
        for table in (
            "call_notifications",
            "call_updates",
            "link_tokens",
            "overrides",
            "llm_calls",
            "ledger",
            "movement_log",
            "approvals",
            "extractions",
            "messages",
        ):
            conn.execute(f"DELETE FROM {table}")
        conn.commit()
    finally:
        conn.close()


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def save_message_if_new(
    idempotency_key: str,
    sender: str,
    raw_text: str,
    msg_timestamp: str,
    db_path: str | None = None,
) -> tuple[int, bool]:
    """Insert message if idempotency_key is unseen. Returns (message_id, is_new)."""
    conn = get_connection(db_path)
    try:
        existing = conn.execute(
            "SELECT id FROM messages WHERE idempotency_key = ?",
            (idempotency_key,),
        ).fetchone()
        if existing:
            return int(existing["id"]), False

        cur = conn.execute(
            """
            INSERT INTO messages
                (idempotency_key, sender, raw_text, msg_timestamp, status, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (idempotency_key, sender, raw_text, msg_timestamp, "received", _utc_now()),
        )
        conn.commit()
        return int(cur.lastrowid), True
    finally:
        conn.close()


def update_message_status(
    message_id: int, status: str, db_path: str | None = None
) -> None:
    """Update workflow state on a message."""
    conn = get_connection(db_path)
    try:
        conn.execute("UPDATE messages SET status = ? WHERE id = ?", (status, message_id))
        conn.commit()
    finally:
        conn.close()


def save_extraction(
    message_id: int,
    message_type: str,
    fields: dict[str, Any],
    checks: dict[str, Any],
    confidence: float,
    flags: list[str],
    db_path: str | None = None,
) -> int:
    """Store extraction and deterministic check output."""
    conn = get_connection(db_path)
    try:
        cur = conn.execute(
            """
            INSERT INTO extractions
                (message_id, message_type, fields_json, checks_json, confidence, flags_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                message_id,
                message_type,
                json.dumps(fields),
                json.dumps(checks),
                confidence,
                json.dumps(flags),
                _utc_now(),
            ),
        )
        conn.commit()
        return int(cur.lastrowid)
    finally:
        conn.close()


def create_approval(
    message_id: int,
    message_type: str,
    summary: str,
    details: dict[str, Any],
    draft_reply: str,
    confidence: float,
    flags: list[str],
    status: str = "awaiting_owner",
    db_path: str | None = None,
) -> int:
    """Create an owner approval card."""
    conn = get_connection(db_path)
    try:
        cur = conn.execute(
            """
            INSERT INTO approvals
                (message_id, message_type, summary, details_json, draft_reply,
                 confidence, flags_json, status, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                message_id,
                message_type,
                summary,
                json.dumps(details),
                draft_reply,
                confidence,
                json.dumps(flags),
                status,
                _utc_now(),
            ),
        )
        conn.commit()
        return int(cur.lastrowid)
    finally:
        conn.close()


def _row_to_approval(row: sqlite3.Row) -> dict[str, Any]:
    item = dict(row)
    item["details"] = json.loads(item.pop("details_json"))
    item["flags"] = json.loads(item.pop("flags_json"))
    return item


def get_approval(approval_id: int, db_path: str | None = None) -> dict[str, Any] | None:
    """Fetch a single approval card by ID."""
    conn = get_connection(db_path)
    try:
        row = conn.execute(
            "SELECT * FROM approvals WHERE id = ?", (approval_id,)
        ).fetchone()
        return _row_to_approval(row) if row else None
    finally:
        conn.close()


def list_approvals(
    status: str | None = None, db_path: str | None = None
) -> list[dict[str, Any]]:
    """Return approval cards joined with the original message, newest first."""
    conn = get_connection(db_path)
    try:
        base_sql = (
            "SELECT a.*, m.sender AS sender, m.raw_text AS raw_text, "
            "m.msg_timestamp AS msg_timestamp "
            "FROM approvals a JOIN messages m ON m.id = a.message_id "
        )
        if status:
            rows = conn.execute(
                base_sql + "WHERE a.status = ? ORDER BY a.id DESC", (status,)
            ).fetchall()
        else:
            rows = conn.execute(base_sql + "ORDER BY a.id DESC").fetchall()
        return [_row_to_approval(r) for r in rows]
    finally:
        conn.close()


def list_pending_transfers(db_path: str | None = None) -> list[dict[str, Any]]:
    """Return pending transfer details for clash checking."""
    pending = list_approvals(status="awaiting_owner", db_path=db_path)
    return [a["details"] for a in pending if a["message_type"] == "transfer_request"]


def decide_approval(
    approval_id: int,
    new_status: str,
    decision_by: str,
    decision_note: str = "",
    draft_reply: str | None = None,
    db_path: str | None = None,
) -> bool:
    """Record owner decision only if the card is still pending (prevents double-apply)."""
    conn = get_connection(db_path)
    try:
        if draft_reply is not None:
            cur = conn.execute(
                """
                UPDATE approvals
                SET status = ?, decision_by = ?, decision_note = ?,
                    draft_reply = ?, decided_at = ?
                WHERE id = ? AND status IN ('awaiting_owner', 'needs_info')
                """,
                (new_status, decision_by, decision_note, draft_reply, _utc_now(), approval_id),
            )
        else:
            cur = conn.execute(
                """
                UPDATE approvals
                SET status = ?, decision_by = ?, decision_note = ?, decided_at = ?
                WHERE id = ? AND status IN ('awaiting_owner', 'needs_info')
                """,
                (new_status, decision_by, decision_note, _utc_now(), approval_id),
            )
        conn.commit()
        return cur.rowcount == 1
    finally:
        conn.close()


def add_movement(
    approval_id: int,
    category: str,
    item: str,
    quantity: int | None,
    from_site: str | None,
    to_site: str,
    needed_by: str | None,
    approved_by: str,
    db_path: str | None = None,
) -> int:
    """Write an owner-approved transfer into movement_log."""
    conn = get_connection(db_path)
    try:
        cur = conn.execute(
            """
            INSERT INTO movement_log
                (approval_id, category, item, quantity, from_site, to_site,
                 needed_by, approved_by, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                approval_id,
                category,
                item,
                quantity,
                from_site,
                to_site,
                needed_by,
                approved_by,
                _utc_now(),
            ),
        )
        conn.commit()
        return int(cur.lastrowid)
    finally:
        conn.close()


def list_movements(db_path: str | None = None) -> list[dict[str, Any]]:
    """Return all recorded transfers, newest first."""
    conn = get_connection(db_path)
    try:
        rows = conn.execute("SELECT * FROM movement_log ORDER BY id DESC").fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def where_is(item_name: str, db_path: str | None = None) -> dict[str, Any] | None:
    """Return the latest logged site and date for an item."""
    conn = get_connection(db_path)
    try:
        row = conn.execute(
            """
            SELECT * FROM movement_log
            WHERE LOWER(item) LIKE ?
            ORDER BY id DESC LIMIT 1
            """,
            (f"%{item_name.strip().lower()}%",),
        ).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def add_ledger_entry(
    approval_id: int,
    supplier: str | None,
    lines: list[tuple[str, int]],
    stated_total: int | None,
    computed_total: int,
    mismatch: bool,
    approved_by: str,
    db_path: str | None = None,
) -> int:
    """Record an owner-approved supplier/payment note into the ledger."""
    conn = get_connection(db_path)
    try:
        cur = conn.execute(
            """
            INSERT INTO ledger
                (approval_id, supplier, lines_json, stated_total, computed_total,
                 mismatch, approved_by, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                approval_id,
                supplier,
                json.dumps(lines),
                stated_total,
                computed_total,
                1 if mismatch else 0,
                approved_by,
                _utc_now(),
            ),
        )
        conn.commit()
        return int(cur.lastrowid)
    finally:
        conn.close()


def list_ledger(db_path: str | None = None) -> list[dict[str, Any]]:
    """Return recorded supplier ledger entries, newest first."""
    conn = get_connection(db_path)
    try:
        rows = conn.execute("SELECT * FROM ledger ORDER BY id DESC").fetchall()
        result: list[dict[str, Any]] = []
        for r in rows:
            item = dict(r)
            item["lines"] = json.loads(item.pop("lines_json"))
            item["mismatch"] = bool(item["mismatch"])
            result.append(item)
        return result
    finally:
        conn.close()


def log_llm_call(
    message_id: int | None,
    model: str,
    pass_number: int,
    latency_ms: float,
    input_tokens: int,
    output_tokens: int,
    cost_usd: float,
    success: bool,
    error_type: str | None = None,
    db_path: str | None = None,
) -> None:
    """Persist LLM call latency, token usage, cost, and error status."""
    conn = get_connection(db_path)
    try:
        conn.execute(
            """
            INSERT INTO llm_calls
                (message_id, model, pass_number, latency_ms, input_tokens,
                 output_tokens, cost_usd, success, error_type, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                message_id,
                model,
                pass_number,
                round(latency_ms, 2),
                input_tokens,
                output_tokens,
                round(cost_usd, 6),
                1 if success else 0,
                error_type,
                _utc_now(),
            ),
        )
        conn.commit()
    finally:
        conn.close()


def count_llm_calls_today(db_path: str | None = None) -> int:
    """Count today's LLM calls to enforce daily budget limits."""
    today_prefix = datetime.now(timezone.utc).date().isoformat()
    conn = get_connection(db_path)
    try:
        row = conn.execute(
            "SELECT COUNT(*) AS cnt FROM llm_calls WHERE created_at LIKE ?",
            (f"{today_prefix}%",),
        ).fetchone()
        return int(row["cnt"]) if row else 0
    finally:
        conn.close()


def get_metrics_summary(db_path: str | None = None) -> dict[str, Any]:
    """Aggregate observability metrics for /admin/metrics."""
    conn = get_connection(db_path)
    try:
        row = conn.execute(
            """
            SELECT
                COUNT(*) AS total_calls,
                COALESCE(SUM(CASE WHEN success = 0 THEN 1 ELSE 0 END), 0) AS error_count,
                COALESCE(AVG(latency_ms), 0) AS avg_latency_ms,
                COALESCE(SUM(input_tokens + output_tokens), 0) AS total_tokens,
                COALESCE(SUM(cost_usd), 0) AS total_cost_usd
            FROM llm_calls
            """
        ).fetchone()
        msg_cnt = conn.execute("SELECT COUNT(*) AS cnt FROM messages").fetchone()["cnt"]
        pending_cnt = conn.execute(
            "SELECT COUNT(*) AS cnt FROM approvals WHERE status = 'awaiting_owner'"
        ).fetchone()["cnt"]
        return {
            "total_messages": int(msg_cnt),
            "pending_approvals": int(pending_cnt),
            "total_llm_calls": int(row["total_calls"]),
            "llm_error_count": int(row["error_count"]),
            "avg_latency_ms": round(float(row["avg_latency_ms"]), 2),
            "total_tokens": int(row["total_tokens"]),
            "total_cost_usd": round(float(row["total_cost_usd"]), 6),
        }
    finally:
        conn.close()


def record_override(
    approval_id: int,
    field_name: str,
    old_value: str,
    new_value: str,
    reason: str,
    created_by: str,
    db_path: str | None = None,
) -> None:
    """Log whenever the owner overrides an extracted value or flag."""
    conn = get_connection(db_path)
    try:
        conn.execute(
            """
            INSERT INTO overrides
                (approval_id, field_name, old_value, new_value, reason, created_by, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (approval_id, field_name, old_value, new_value, reason, created_by, _utc_now()),
        )
        conn.commit()
    finally:
        conn.close()


def create_link_token(
    token_id: str,
    approval_id: int,
    action: str,
    bound_user: str,
    expires_at: str,
    db_path: str | None = None,
) -> None:
    """Store a single-use approval token so replay is impossible."""
    conn = get_connection(db_path)
    try:
        conn.execute(
            """
            INSERT INTO link_tokens (token_id, approval_id, action, bound_user, expires_at, used_at)
            VALUES (?, ?, ?, ?, ?, NULL)
            """,
            (token_id, approval_id, action, bound_user, expires_at),
        )
        conn.commit()
    finally:
        conn.close()


def consume_link_token(
    token_id: str, db_path: str | None = None
) -> dict[str, Any] | None:
    """Atomically mark a link token as used; returns None if missing or already used."""
    conn = get_connection(db_path)
    try:
        row = conn.execute(
            "SELECT * FROM link_tokens WHERE token_id = ?", (token_id,)
        ).fetchone()
        if not row or row["used_at"] is not None:
            return None
        cur = conn.execute(
            "UPDATE link_tokens SET used_at = ? WHERE token_id = ? AND used_at IS NULL",
            (_utc_now(), token_id),
        )
        conn.commit()
        return dict(row) if cur.rowcount == 1 else None
    finally:
        conn.close()


def list_open_approvals_with_sender(db_path: str | None = None) -> list[dict[str, Any]]:
    """Return pending/needs_info approval cards joined with original sender and raw text."""
    conn = get_connection(db_path)
    try:
        rows = conn.execute(
            """
            SELECT a.*, m.sender AS sender, m.raw_text AS raw_text
            FROM approvals a
            JOIN messages m ON m.id = a.message_id
            WHERE a.status IN ('awaiting_owner', 'needs_info')
            ORDER BY a.id DESC
            """
        ).fetchall()
        return [_row_to_approval(r) for r in rows]
    finally:
        conn.close()


def save_call_update(
    spoken_with: str,
    summary: str,
    created_by: str,
    db_path: str | None = None,
) -> int:
    """Save an owner-entered note from an off-app phone call."""
    conn = get_connection(db_path)
    try:
        cur = conn.execute(
            """
            INSERT INTO call_updates (spoken_with, summary, created_by, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (spoken_with, summary, created_by, _utc_now()),
        )
        conn.commit()
        return int(cur.lastrowid)
    finally:
        conn.close()


def save_call_notification(
    call_update_id: int,
    approval_id: int | None,
    recipient: str,
    reason: str,
    needs_clarification: bool,
    draft_message: str,
    db_path: str | None = None,
) -> int:
    """Create a pending draft message for one person affected by a call update."""
    conn = get_connection(db_path)
    try:
        cur = conn.execute(
            """
            INSERT INTO call_notifications
                (call_update_id, approval_id, recipient, reason, needs_clarification,
                 draft_message, status, created_at)
            VALUES (?, ?, ?, ?, ?, ?, 'awaiting_owner', ?)
            """,
            (
                call_update_id,
                approval_id,
                recipient,
                reason,
                1 if needs_clarification else 0,
                draft_message,
                _utc_now(),
            ),
        )
        conn.commit()
        return int(cur.lastrowid)
    finally:
        conn.close()


def list_call_updates(db_path: str | None = None) -> list[dict[str, Any]]:
    """Return call updates (newest first) along with their affected-person draft cards."""
    conn = get_connection(db_path)
    try:
        updates = conn.execute(
            "SELECT * FROM call_updates ORDER BY id DESC"
        ).fetchall()
        results: list[dict[str, Any]] = []
        for row in updates:
            item = dict(row)
            notifs = conn.execute(
                "SELECT * FROM call_notifications WHERE call_update_id = ? ORDER BY id ASC",
                (item["id"],),
            ).fetchall()
            item["notifications"] = [
                {**dict(n), "needs_clarification": bool(n["needs_clarification"])}
                for n in notifs
            ]
            results.append(item)
        return results
    finally:
        conn.close()


def decide_call_notification(
    notif_id: int,
    new_status: str,
    decision_by: str,
    db_path: str | None = None,
) -> dict[str, Any] | None:
    """Approve or reject one draft message from a call update (never sends automatically)."""
    conn = get_connection(db_path)
    try:
        cur = conn.execute(
            """
            UPDATE call_notifications
            SET status = ?, decision_by = ?, decided_at = ?
            WHERE id = ? AND status = 'awaiting_owner'
            """,
            (new_status, decision_by, _utc_now(), notif_id),
        )
        conn.commit()
        if cur.rowcount != 1:
            return None
        row = conn.execute(
            "SELECT * FROM call_notifications WHERE id = ?", (notif_id,)
        ).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()
