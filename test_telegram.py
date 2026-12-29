"""Unit tests for telegram_bot.py using fake sender callbacks (no live Telegram calls)."""

import json

import config
import database
import telegram_bot


def test_telegram_message_and_owner_button_approval(tmp_path, monkeypatch):
    db_file = str(tmp_path / "test_tg.db")
    database.init_db(db_file)
    monkeypatch.setattr(config, "TELEGRAM_OWNER_CHAT_ID", "999")

    sent: list[tuple[str, str]] = []
    answers: list[str] = []

    def fake_send(chat_id, text, reply_markup=None):
        sent.append((str(chat_id), text))

    def fake_answer(cb_id, text):
        answers.append(text)

    def fake_llm(system_prompt: str, user_prompt: str, model: str):
        return (
            json.dumps(
                {
                    "message_type": "transfer_request",
                    "fields": {
                        "category": "tool",
                        "item": "drill machine",
                        "quantity": 2,
                        "from_site": "Site B",
                        "to_site": "Site A",
                        "needed_by": "2026-12-30",
                    },
                    "missing_fields": [],
                    "needs_clarification": False,
                    "clarification_question": None,
                    "llm_self_confidence": 0.9,
                }
            ),
            90,
            35,
        )

    # 1. Supervisor sends transfer request
    res = telegram_bot.handle_update(
        {
            "update_id": 101,
            "message": {
                "chat": {"id": 111},
                "from": {"first_name": "Supervisor 1"},
                "text": "Site B se 2 drill machine Site A bhej do kal",
            },
        },
        send_fn=fake_send,
        answer_fn=fake_answer,
        db_path=db_file,
        llm_fn=fake_llm,
    )
    assert res["handled"] == "processed"
    approval_id = res["approval_id"]
    assert any(chat == "999" and "ApprovalQ Card" in text for chat, text in sent)

    # 2. Non-owner cannot approve via callback
    blocked = telegram_bot.handle_update(
        {
            "callback_query": {
                "id": "cb-1",
                "message": {"chat": {"id": 111}},
                "data": f"decide:{approval_id}:approved",
            }
        },
        send_fn=fake_send,
        answer_fn=fake_answer,
        db_path=db_file,
    )
    assert blocked["handled"] == "unauthorized_callback"
    assert database.list_movements(db_file) == []

    # 3. Owner approves -> movement_log written
    ok = telegram_bot.handle_update(
        {
            "callback_query": {
                "id": "cb-2",
                "message": {"chat": {"id": 999}},
                "data": f"decide:{approval_id}:approved",
            }
        },
        send_fn=fake_send,
        answer_fn=fake_answer,
        db_path=db_file,
    )
    assert ok["handled"] == "decision_saved"
    assert len(database.list_movements(db_file)) == 1

    # 4. /where command reads movement_log
    where_res = telegram_bot.handle_update(
        {
            "update_id": 102,
            "message": {
                "chat": {"id": 111},
                "from": {"first_name": "Supervisor 2"},
                "text": "/where drill machine",
            },
        },
        send_fn=fake_send,
        answer_fn=fake_answer,
        db_path=db_file,
    )
    assert where_res["found"] is True
    assert any("Site A" in text for _, text in sent[-1:])


def test_telegram_call_command_owner_only(tmp_path, monkeypatch):
    db_file = str(tmp_path / "test_tg_call.db")
    database.init_db(db_file)
    monkeypatch.setattr(config, "TELEGRAM_OWNER_CHAT_ID", "999")

    sent: list[tuple[str, str]] = []

    def fake_send(chat_id, text, reply_markup=None):
        sent.append((str(chat_id), text))

    res = telegram_bot.handle_update(
        {
            "update_id": 201,
            "message": {
                "chat": {"id": 999},
                "from": {"first_name": "Owner"},
                "text": "/call Client A | Confirmed pipe shift at Site B tomorrow",
            },
        },
        send_fn=fake_send,
        db_path=db_file,
    )
    assert res["handled"] == "call_update"
    assert res["affected_count"] >= 1
    assert "never auto-sent" in sent[-1][1]
