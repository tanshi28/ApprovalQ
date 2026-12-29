"""API acceptance tests covering health, validation, auth, idempotency, and HITL approval."""

import json

from fastapi.testclient import TestClient

import config
import database
import dispatcher
import main


def _setup_test_app(tmp_path, monkeypatch):
    db_file = str(tmp_path / "test_api.db")
    monkeypatch.setattr(config, "DATABASE_PATH", db_file)
    monkeypatch.setattr(config, "APP_ENV", "development")
    database.init_db(db_file)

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
                        "needed_by": "2026-12-12",
                    },
                    "missing_fields": [],
                    "needs_clarification": False,
                    "clarification_question": None,
                    "llm_self_confidence": 0.9,
                }
            ),
            100,
            40,
        )

    orig_extract = dispatcher.agent.extract_message
    monkeypatch.setattr(
        dispatcher.agent,
        "extract_message",
        lambda **kwargs: orig_extract(
            text=kwargs["text"],
            timestamp=kwargs["timestamp"],
            message_id=kwargs.get("message_id"),
            llm_fn=fake_llm,
            db_path=kwargs.get("db_path"),
        ),
    )
    return TestClient(main.app), db_file


def test_health_and_validation_and_auth(tmp_path, monkeypatch):
    client, _ = _setup_test_app(tmp_path, monkeypatch)

    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["database"] == "connected"

    # Unauthenticated API access is rejected
    unauth = client.post("/api/messages", json={"sender": "Sup", "text": "hello"})
    assert unauth.status_code == 401

    # Login as owner
    login = client.post(
        "/login",
        data={"username": config.OWNER_USERNAME, "password": config.OWNER_PASSWORD},
        follow_redirects=False,
    )
    assert login.status_code == 303

    # Blank text triggers HTTP 422 Pydantic validation error
    bad = client.post("/api/messages", json={"sender": "Sup", "text": "   "})
    assert bad.status_code == 422


def test_idempotency_and_hitl_approval_and_reset_guard(tmp_path, monkeypatch):
    client, _ = _setup_test_app(tmp_path, monkeypatch)
    client.post(
        "/login",
        data={"username": config.OWNER_USERNAME, "password": config.OWNER_PASSWORD},
    )

    payload = {
        "sender": "Supervisor 1",
        "text": "Site B se 2 drill machine Site A bhej do kal",
        "timestamp": "2026-12-11T09:10:00",
        "idempotency_key": "msg-unique-001",
    }
    first = client.post("/api/messages", json=payload)
    assert first.status_code == 200
    first_data = first.json()
    assert first_data["duplicate"] is False
    approval_id = first_data["approval_id"]

    # Repeating the exact same message must not create a second card
    dup = client.post("/api/messages", json=payload)
    assert dup.status_code == 200
    assert dup.json()["duplicate"] is True

    # Movement log is empty before human approval
    assert database.list_movements() == []

    # Owner approves -> movement_log written
    decide = client.post(
        f"/api/approvals/{approval_id}/decide",
        data={"decision": "approved", "note": "send tomorrow"},
    )
    assert decide.status_code == 200
    assert len(database.list_movements()) == 1

    # Reset is blocked in production
    monkeypatch.setattr(config, "APP_ENV", "production")
    blocked = client.post("/admin/reset")
    assert blocked.status_code == 403


def test_call_update_finds_affected_and_requires_owner_approval(tmp_path, monkeypatch):
    client, _ = _setup_test_app(tmp_path, monkeypatch)
    client.post(
        "/login",
        data={"username": config.OWNER_USERNAME, "password": config.OWNER_PASSWORD},
    )

    # Create a pending request from Supervisor 2 touching Site B and Site A
    msg = client.post(
        "/api/messages",
        json={
            "sender": "Supervisor 2",
            "text": "Site B se 2 drill machine Site A bhej do kal",
            "timestamp": "2026-12-11T09:10:00",
            "idempotency_key": "msg-call-001",
        },
    )
    assert msg.status_code == 200

    # Blank call update fails Pydantic HTTP 422 validation
    bad_call = client.post(
        "/api/call-updates",
        json={"spoken_with": "   ", "summary": "cleared"},
    )
    assert bad_call.status_code == 422

    # Valid call update matches pending card and generates draft messages
    call_res = client.post(
        "/api/call-updates",
        json={
            "spoken_with": "Client A",
            "summary": "Cleared on call: confirm drill machine move at Site B tomorrow.",
        },
    )
    assert call_res.status_code == 200
    body = call_res.json()
    assert body["affected_count"] >= 2
    recipients = {n["recipient"] for n in body["notifications"]}
    assert "Supervisor 2" in recipients
    assert "Supervisor 1" in recipients

    # Approving one draft succeeds once; double-approve is blocked
    notif_id = body["notifications"][0]["id"]
    ok1 = client.post(
        f"/api/call-notifications/{notif_id}/decide",
        data={"decision": "approved"},
    )
    assert ok1.status_code == 200
    assert ok1.json()["status"] == "approved"

    ok2 = client.post(
        f"/api/call-notifications/{notif_id}/decide",
        data={"decision": "approved"},
    )
    assert ok2.status_code == 400
