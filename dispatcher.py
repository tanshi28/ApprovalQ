"""Workflow router: idempotency, checks, owner cards, drafts, and movement/ledger writes."""

from typing import Any, Callable

import agent
import config
import database
import ingest
import tools
from masking import log_event
from schemas import ExtractionResult


def _build_transfer_draft(fields: dict[str, Any], outcome: str) -> str:
    item = fields.get("item") or "item"
    qty = fields.get("quantity") or "?"
    from_site = fields.get("from_site") or "source site"
    to_site = fields.get("to_site") or "target site"
    when = fields.get("needed_by") or "soon"
    if outcome == "approved":
        return (
            f"To {from_site} Supervisor: Please send {qty} {item} to {to_site} ({when}). "
            f"To {to_site} Supervisor: Approved, please confirm receipt once received."
        )
    if outcome == "rejected":
        return (
            f"To {to_site} Supervisor: Transfer request for {qty} {item} "
            f"from {from_site} is not approved."
        )
    return (
        f"To {to_site} Supervisor: Please confirm exact item, quantity, "
        f"and source site for {item}."
    )


def _build_summary_and_draft(
    sender: str,
    extraction: ExtractionResult,
    checks: dict[str, Any],
    flags: list[str],
) -> tuple[str, str]:
    fields = extraction.fields
    if extraction.message_type == "transfer_request":
        item = fields.get("item") or "unknown item"
        qty = fields.get("quantity") or "?"
        from_site = fields.get("from_site") or "?"
        to_site = fields.get("to_site") or "?"
        summary = f"Transfer: {qty} {item} ({from_site} -> {to_site}) requested by {sender}"
        draft = _build_transfer_draft(fields, "approved")
        return summary, draft

    if extraction.message_type == "supplier_note":
        supplier = fields.get("supplier") or "Unnamed payee/supplier"
        totals = checks.get("totals", {})
        computed = totals.get("computed_total", 0)
        stated = totals.get("stated_total")
        if totals.get("mismatch"):
            summary = f"Note Check ({supplier}): MISMATCH computed {computed} vs stated {stated}"
            draft = (
                f"To {sender}: Balance check shows {computed} instead of {stated}. "
                "Please verify lines."
            )
        else:
            summary = f"Note Check ({supplier}): Total {computed}"
            draft = f"To {sender}: Noted {supplier} amount {computed} for owner review."
        return summary, draft

    if extraction.message_type == "owner_question":
        q = fields.get("question") or "Owner decision needed"
        where_info = checks.get("where_is")
        if where_info:
            draft = (
                f"To {sender}: Last logged transfer for {where_info['item']} was to "
                f"{where_info['to_site']} on {where_info['created_at'][:10]}."
            )
        else:
            draft = f"To {sender}: Owner will confirm shortly on: {q}"
        return f"Question from {sender}: {q}", draft

    question = extraction.clarification_question or "Please clarify item, quantity, and site."
    return f"Needs clarification ({sender})", f"To {sender}: {question}"


def process_incoming_message(
    sender: str,
    text: str,
    timestamp: str,
    idempotency_key: str | None = None,
    version: str = "v1",
    use_two_pass: bool = False,
    llm_fn: Callable[[str, str, str], tuple[str, int, int]] | None = None,
    db_path: str | None = None,
    request_id: str = "",
) -> dict[str, Any]:
    """Process one incoming message end to end without sending anything externally."""
    key = idempotency_key or ingest.make_idempotency_key(sender, timestamp, text)
    message_id, is_new = database.save_message_if_new(
        idempotency_key=key,
        sender=sender,
        raw_text=text,
        msg_timestamp=timestamp,
        db_path=db_path,
    )
    if not is_new:
        log_event("duplicate_message_skipped", request_id=request_id, message_id=message_id)
        return {"message_id": message_id, "duplicate": True, "status": "already_processed"}

    extraction = agent.extract_message(
        text=text,
        timestamp=timestamp,
        message_id=message_id,
        version=version,
        use_two_pass=use_two_pass,
        llm_fn=llm_fn,
        db_path=db_path,
    )
    database.update_message_status(message_id, "extracted", db_path=db_path)

    known_sites = tools.load_sites()
    inventory = tools.load_inventory()
    suppliers = tools.load_suppliers()

    checks: dict[str, Any] = {}
    flags: list[str] = []

    if extraction.prompt_injection_detected:
        flags.append("prompt_injection_attempt")

    if extraction.message_type == "transfer_request":
        fields = extraction.fields
        norm_from = tools.normalize_site_name(fields.get("from_site"), known_sites)
        norm_to = tools.normalize_site_name(fields.get("to_site"), known_sites)
        if fields.get("from_site") and not norm_from:
            flags.append("unknown_from_site")
        if fields.get("to_site") and not norm_to:
            flags.append("unknown_to_site")
        fields["from_site"] = norm_from or fields.get("from_site")
        fields["to_site"] = norm_to or fields.get("to_site")

        avail = tools.check_availability(
            fields.get("item"), fields.get("quantity"), fields.get("from_site"), inventory
        )
        pending = database.list_pending_transfers(db_path=db_path)
        clash = tools.check_clash(
            fields.get("item"), fields.get("needed_by"), fields.get("to_site"), pending
        )
        checks = {"availability": avail, "clash": clash}
        if avail["status"] != "available":
            flags.append(f"inventory_{avail['status']}")
        if clash["has_clash"]:
            flags.append(f"clash_with_{clash['clashing_site']}")

    elif extraction.message_type == "supplier_note":
        fields = extraction.fields
        totals = tools.check_totals(fields.get("lines", []), fields.get("stated_total"))
        sup_match = tools.match_supplier(fields.get("supplier"), suppliers)
        checks = {"totals": totals, "supplier_match": sup_match}
        if totals["mismatch"]:
            flags.append("arithmetic_mismatch")
        if fields.get("supplier") and not sup_match["matched"]:
            flags.append("unknown_supplier")
        elif sup_match.get("role") == "unknown_role":
            flags.append("ambiguous_contact_role")

    elif extraction.message_type == "owner_question":
        # Check movement_log if the supervisor is asking where a tool currently is
        if "kahan" in text.lower() or "where" in text.lower():
            for row in inventory:
                if row["item"].lower() in text.lower():
                    last_move = database.where_is(row["item"], db_path=db_path)
                    if last_move:
                        checks["where_is"] = last_move
                    break

    confidence = tools.compute_rule_confidence(
        message_type=extraction.message_type,
        missing_fields=extraction.missing_fields,
        checks=checks,
        needs_clarification=extraction.needs_clarification,
        prompt_injection=extraction.prompt_injection_detected,
    )
    if confidence < config.CONFIDENCE_THRESHOLD:
        flags.append("low_confidence")

    database.save_extraction(
        message_id=message_id,
        message_type=extraction.message_type,
        fields=extraction.fields,
        checks=checks,
        confidence=confidence,
        flags=flags,
        db_path=db_path,
    )
    database.update_message_status(message_id, "checked", db_path=db_path)

    if extraction.message_type == "chatter" and not extraction.prompt_injection_detected:
        database.update_message_status(message_id, "ignored_chatter", db_path=db_path)
        return {
            "message_id": message_id,
            "duplicate": False,
            "message_type": "chatter",
            "status": "ignored_chatter",
        }

    initial_status = (
        "needs_info"
        if (extraction.needs_clarification or confidence < config.CONFIDENCE_THRESHOLD)
        else "awaiting_owner"
    )
    summary, draft_reply = _build_summary_and_draft(sender, extraction, checks, flags)
    details = dict(extraction.fields)
    details["_checks"] = checks

    approval_id = database.create_approval(
        message_id=message_id,
        message_type=extraction.message_type,
        summary=summary,
        details=details,
        draft_reply=draft_reply,
        confidence=confidence,
        flags=flags,
        status=initial_status,
        db_path=db_path,
    )
    database.update_message_status(message_id, initial_status, db_path=db_path)
    return {
        "message_id": message_id,
        "approval_id": approval_id,
        "duplicate": False,
        "message_type": extraction.message_type,
        "confidence": confidence,
        "flags": flags,
        "status": initial_status,
    }


def apply_owner_decision(
    approval_id: int,
    decision: str,
    actor: str,
    note: str = "",
    db_path: str | None = None,
) -> dict[str, Any]:
    """Execute owner Approve/Reject/Ask decision; only human action writes movement_log or ledger."""
    if decision not in ("approved", "rejected", "needs_info"):
        raise ValueError(f"Unsupported decision: {decision}")

    card = database.get_approval(approval_id, db_path=db_path)
    if not card:
        return {"ok": False, "error": "Approval card not found."}

    details = card["details"]
    final_draft = (
        _build_transfer_draft(details, decision)
        if card["message_type"] == "transfer_request"
        else card["draft_reply"]
    )
    updated = database.decide_approval(
        approval_id=approval_id,
        new_status=decision,
        decision_by=actor,
        decision_note=note,
        draft_reply=final_draft,
        db_path=db_path,
    )
    if not updated:
        return {"ok": False, "error": "Approval card was already decided."}

    if decision == "approved" and card["message_type"] == "transfer_request":
        database.add_movement(
            approval_id=approval_id,
            category=details.get("category") or "tool",
            item=details.get("item") or "unknown",
            quantity=details.get("quantity"),
            from_site=details.get("from_site"),
            to_site=details.get("to_site") or "unknown",
            needed_by=details.get("needed_by"),
            approved_by=actor,
            db_path=db_path,
        )
    elif decision == "approved" and card["message_type"] == "supplier_note":
        totals = details.get("_checks", {}).get("totals", {})
        database.add_ledger_entry(
            approval_id=approval_id,
            supplier=details.get("supplier"),
            lines=details.get("lines", []),
            stated_total=details.get("stated_total"),
            computed_total=int(totals.get("computed_total", 0)),
            mismatch=bool(totals.get("mismatch", False)),
            approved_by=actor,
            db_path=db_path,
        )

    return {"ok": True, "approval_id": approval_id, "status": decision, "draft_reply": final_draft}


def process_call_update(
    spoken_with: str,
    summary: str,
    actor: str,
    db_path: str | None = None,
    request_id: str = "",
) -> dict[str, Any]:
    """Save an owner phone-call update and create draft alerts for affected people."""
    call_id = database.save_call_update(
        spoken_with=spoken_with,
        summary=summary,
        created_by=actor,
        db_path=db_path,
    )
    open_cards = database.list_open_approvals_with_sender(db_path=db_path)
    site_supervisors = tools.load_site_supervisors()
    inventory = tools.load_inventory()

    affected = tools.find_affected_from_call(
        spoken_with=spoken_with,
        summary=summary,
        open_approvals=open_cards,
        site_supervisors=site_supervisors,
        inventory=inventory,
    )
    saved_notifications: list[dict[str, Any]] = []
    for person in affected:
        notif_id = database.save_call_notification(
            call_update_id=call_id,
            approval_id=person["approval_id"],
            recipient=person["recipient"],
            reason=person["reason"],
            needs_clarification=person["needs_clarification"],
            draft_message=person["draft_message"],
            db_path=db_path,
        )
        saved_notifications.append({"id": notif_id, **person, "status": "awaiting_owner"})

    log_event(
        "call_update_logged",
        request_id=request_id,
        call_update_id=call_id,
        affected_count=len(saved_notifications),
    )
    return {
        "call_update_id": call_id,
        "spoken_with": spoken_with,
        "affected_count": len(saved_notifications),
        "notifications": saved_notifications,
    }


def apply_call_notification_decision(
    notif_id: int,
    decision: str,
    actor: str,
    db_path: str | None = None,
) -> dict[str, Any]:
    """Owner approves or skips sending a drafted call-update message (never auto-sent)."""
    if decision not in ("approved", "rejected"):
        raise ValueError(f"Unsupported notification decision: {decision}")

    updated = database.decide_call_notification(
        notif_id=notif_id,
        new_status=decision,
        decision_by=actor,
        db_path=db_path,
    )
    if not updated:
        return {"ok": False, "error": "Draft notification not found or already decided."}
    return {
        "ok": True,
        "notification_id": notif_id,
        "recipient": updated["recipient"],
        "status": updated["status"],
        "draft_message": updated["draft_message"],
    }
