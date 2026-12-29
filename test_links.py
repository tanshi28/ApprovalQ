"""Tests for signed, expiring, single-use approval links."""

from datetime import datetime, timedelta, timezone

import database
import links


def test_signed_link_lifecycle(tmp_path):
    db_file = str(tmp_path / "test_links.db")
    database.init_db(db_file)

    token = links.create_signed_link_token(
        approval_id=1,
        action="approved",
        bound_user="owner",
        expiry_minutes=30,
        secret_key="test-secret",
        db_path=db_file,
    )

    # Wrong user cannot use the link
    ok_user, reason_user, _ = links.verify_and_consume_link_token(
        token, current_user="admin", secret_key="test-secret", db_path=db_file
    )
    assert ok_user is False
    assert "different user" in reason_user

    # Tampered signature fails
    tampered = token[:-4] + "XXXX"
    ok_tamper, _, _ = links.verify_and_consume_link_token(
        tampered, current_user="owner", secret_key="test-secret", db_path=db_file
    )
    assert ok_tamper is False

    # Expired token fails
    future = datetime.now(timezone.utc) + timedelta(minutes=60)
    ok_exp, reason_exp, _ = links.verify_and_consume_link_token(
        token, current_user="owner", now=future, secret_key="test-secret", db_path=db_file
    )
    assert ok_exp is False
    assert "expired" in reason_exp

    # Valid consume succeeds once, replay fails
    ok1, _, payload = links.verify_and_consume_link_token(
        token, current_user="owner", secret_key="test-secret", db_path=db_file
    )
    assert ok1 is True
    assert payload["aid"] == 1

    ok2, reason2, _ = links.verify_and_consume_link_token(
        token, current_user="owner", secret_key="test-secret", db_path=db_file
    )
    assert ok2 is False
    assert "already used" in reason2
