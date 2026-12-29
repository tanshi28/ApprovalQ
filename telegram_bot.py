"""Simple Telegram Bot integration for ApprovalQ (live phone pilot).

Uses the official Telegram Bot API over plain httpx (no extra libraries).
Run separately alongside the dashboard:
    python telegram_bot.py
"""

import time
from datetime import datetime, timezone
from typing import Any, Callable

import httpx

import config
import database
import dispatcher
from masking import log_event


def _api_url(method: str, token: str | None = None) -> str:
    bot_token = token or config.TELEGRAM_BOT_TOKEN
    return f"https://api.telegram.org/bot{bot_token}/{method}"


def send_telegram_message(
    chat_id: str | int,
    text: str,
    reply_markup: dict[str, Any] | None = None,
    token: str | None = None,
) -> dict[str, Any]:
    """Send a message via Telegram Bot API with timeout and safe error return."""
    bot_token = token or config.TELEGRAM_BOT_TOKEN
    if not bot_token:
        raise RuntimeError("TELEGRAM_BOT_TOKEN is not set in .env.")

    payload: dict[str, Any] = {"chat_id": str(chat_id), "text": text}
    if reply_markup:
        payload["reply_markup"] = reply_markup

    with httpx.Client(timeout=15.0) as client:
        resp = client.post(_api_url("sendMessage", bot_token), json=payload)
        resp.raise_for_status()
        return resp.json()


def answer_callback(
    callback_query_id: str,
    text: str,
    token: str | None = None,
) -> None:
    """Acknowledge an inline button tap in Telegram so the spinner stops."""
    bot_token = token or config.TELEGRAM_BOT_TOKEN
    if not bot_token:
        return
    with httpx.Client(timeout=10.0) as client:
        client.post(
            _api_url("answerCallbackQuery", bot_token),
            json={"callback_query_id": callback_query_id, "text": text},
        )


def _format_owner_card(card: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    """Format an approval card and inline Approve / Reject / Ask Info buttons."""
    flags_text = ", ".join(card["flags"]) if card["flags"] else "none"
    text = (
        f"ApprovalQ Card #{card['id']}\n"
        f"Type: {card['message_type']}\n"
        f"Status: {card['status']}\n"
        f"Confidence: {card['confidence']}\n"
        f"Flags: {flags_text}\n\n"
        f"{card['summary']}\n\n"
        f"Draft (never auto-sent):\n{card['draft_reply']}"
    )
    keyboard = {
        "inline_keyboard": [
            [
                {"text": "Approve", "callback_data": f"decide:{card['id']}:approved"},
                {"text": "Reject", "callback_data": f"decide:{card['id']}:rejected"},
                {"text": "Ask Info", "callback_data": f"decide:{card['id']}:needs_info"},
            ]
        ]
    }
    return text, keyboard


def handle_update(
    update: dict[str, Any],
    send_fn: Callable[..., Any] = send_telegram_message,
    answer_fn: Callable[..., Any] = answer_callback,
    db_path: str | None = None,
    llm_fn: Callable[[str, str, str], tuple[str, int, int]] | None = None,
) -> dict[str, Any]:
    """Process one incoming Telegram update (message or owner button click)."""
    owner_chat_id = str(config.TELEGRAM_OWNER_CHAT_ID or "").strip()

    # 1. Owner clicked Approve / Reject / Ask Info on a Telegram card
    if "callback_query" in update:
        cb = update["callback_query"]
        cb_id = cb.get("id", "")
        from_chat = str(cb.get("message", {}).get("chat", {}).get("id", ""))
        data = cb.get("data", "")

        # Hard HITL guardrail: only the configured owner chat can approve/reject
        if not owner_chat_id or from_chat != owner_chat_id:
            answer_fn(cb_id, "Only the owner can approve or reject.")
            return {"handled": "unauthorized_callback"}

        parts = data.split(":")
        if len(parts) != 3 or parts[0] != "decide":
            answer_fn(cb_id, "Invalid action.")
            return {"handled": "invalid_callback"}

        approval_id = int(parts[1])
        decision = parts[2]
        res = dispatcher.apply_owner_decision(
            approval_id=approval_id,
            decision=decision,
            actor="owner",
            note="Decided via Telegram",
            db_path=db_path,
        )
        if not res["ok"]:
            answer_fn(cb_id, res["error"])
            return {"handled": "decision_failed", "error": res["error"]}

        answer_fn(cb_id, f"Saved: {decision}")
        send_fn(
            from_chat,
            f"Card #{approval_id} marked '{decision}'.\n"
            f"Draft reply (review & send manually):\n{res['draft_reply']}",
        )
        return {"handled": "decision_saved", "approval_id": approval_id, "status": decision}

    # 2. Normal text message sent to the bot
    msg = update.get("message")
    if not msg or not msg.get("text"):
        return {"handled": "ignored"}

    chat_id = str(msg["chat"]["id"])
    sender = msg.get("from", {}).get("first_name") or f"Telegram-{chat_id}"
    text = msg["text"].strip()
    update_id = str(update.get("update_id", ""))
    ts = datetime.now(timezone.utc).isoformat()

    # Helper command: /myid (so owner can easily find their TELEGRAM_OWNER_CHAT_ID)
    if text == "/myid":
        send_fn(chat_id, f"Your Telegram Chat ID is: {chat_id}")
        return {"handled": "myid", "chat_id": chat_id}

    # Helper command: /where <item> (reads movement_log)
    if text.lower().startswith("/where "):
        item_query = text[7:].strip()
        last = database.where_is(item_query, db_path=db_path)
        if last:
            reply = (
                f"Last logged move for '{last['item']}': "
                f"{last['to_site']} on {last['created_at'][:10]} "
                f"(approved by {last['approved_by']})."
            )
        else:
            reply = f"No approved movement found for '{item_query}'."
        send_fn(chat_id, reply)
        return {"handled": "where_is", "found": bool(last)}

    # Owner command: /call <who> | <summary> (logs off-app phone call update)
    if text.lower().startswith("/call "):
        if not owner_chat_id or chat_id != owner_chat_id:
            send_fn(chat_id, "Only the owner can log phone call updates.")
            return {"handled": "unauthorized_call_update"}
        body = text[6:].strip()
        if "|" not in body:
            send_fn(chat_id, "Format: /call Client A | Cleared pipe shift at Site B tomorrow")
            return {"handled": "call_format_error"}
        spoken_with, summary = [part.strip() for part in body.split("|", 1)]
        res = dispatcher.process_call_update(
            spoken_with=spoken_with,
            summary=summary,
            actor="owner",
            db_path=db_path,
        )
        lines = [
            f"Call update saved ({res['affected_count']} affected person/people):"
        ]
        for n in res["notifications"]:
            tag = " [NEEDS CLARIFICATION]" if n["needs_clarification"] else ""
            lines.append(f"- {n['recipient']}{tag}: {n['draft_message']}")
        lines.append("\nApprove/skip each draft in the web dashboard (never auto-sent).")
        send_fn(chat_id, "\n".join(lines))
        return {"handled": "call_update", "affected_count": res["affected_count"]}

    # Otherwise treat as incoming supervisor/supplier message through main agent pipeline
    result = dispatcher.process_incoming_message(
        sender=sender,
        text=text,
        timestamp=ts,
        idempotency_key=f"tg-{update_id}" if update_id else None,
        llm_fn=llm_fn,
        db_path=db_path,
    )
    if result.get("duplicate"):
        return {"handled": "duplicate"}

    if result.get("status") == "ignored_chatter":
        return {"handled": "ignored_chatter"}

    approval_id = result.get("approval_id")
    if approval_id and owner_chat_id:
        card = database.get_approval(approval_id, db_path=db_path)
        if card:
            card_text, keyboard = _format_owner_card(card)
            send_fn(owner_chat_id, card_text, reply_markup=keyboard)

    if chat_id != owner_chat_id:
        send_fn(
            chat_id,
            "Received. Your request is queued for owner review (nothing is approved yet).",
        )
    return {"handled": "processed", "approval_id": approval_id}


def run_polling(poll_interval: float = 2.0) -> None:
    """Long-poll Telegram getUpdates locally (no public webhook URL needed)."""
    if not config.TELEGRAM_BOT_TOKEN:
        raise SystemExit("Set TELEGRAM_BOT_TOKEN in .env first.")

    database.init_db()
    offset = 0
    log_event("telegram_polling_started")
    print("ApprovalQ Telegram bot started. Press Ctrl+C to stop.")

    while True:
        try:
            with httpx.Client(timeout=30.0) as client:
                resp = client.get(
                    _api_url("getUpdates"),
                    params={"offset": offset, "timeout": 20},
                )
                resp.raise_for_status()
                updates = resp.json().get("result", [])

            for update in updates:
                offset = int(update["update_id"]) + 1
                handle_update(update)
        except KeyboardInterrupt:
            print("\nTelegram bot stopped.")
            break
        except httpx.HTTPError as exc:
            log_event("telegram_poll_error", level="WARNING", error=type(exc).__name__)
            time.sleep(poll_interval)


if __name__ == "__main__":
    run_polling()
