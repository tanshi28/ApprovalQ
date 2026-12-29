"""Unit tests for deterministic checks in tools.py, ingest.py, and masking.py."""

import ingest
import masking
import tools


def test_availability_and_clash():
    inventory = tools.load_inventory()
    ok = tools.check_availability("drill machine", 2, "Site B", inventory)
    assert ok["status"] == "available"

    partial = tools.check_availability("drill machine", 5, "Site B", inventory)
    assert partial["status"] == "partial"

    unknown = tools.check_availability("hilti breaker", 1, "Site B", inventory)
    assert unknown["status"] == "unknown_item"

    clash = tools.check_clash(
        "drill machine",
        "2026-12-12",
        "Site D",
        [{"item": "drill machine", "needed_by": "2026-12-12", "to_site": "Site A"}],
    )
    assert clash["has_clash"] is True
    assert clash["clashing_site"] == "Site A"


def test_totals_with_dawan_ji_return_and_mismatch():
    # Real case: 60000 + 24000 - 3000 = 81000 vs stated 187000 (mismatch)
    res_mismatch = tools.check_totals(
        [("lab. payment", 60000), ("side karcha", 24000), ("dawan ji return", 3000)],
        stated_total=187000,
    )
    assert res_mismatch["computed_total"] == 81000
    assert res_mismatch["mismatch"] is True

    # Real case: 87800 - 13500 - 11000 = 63300 (matches)
    res_ok = tools.check_totals(
        [("lab. payment", 87800), ("lab. karcha", -13500), ("bhiya ji lab.", -11000)],
        stated_total=63300,
    )
    assert res_ok["computed_total"] == 63300
    assert res_ok["mismatch"] is False


def test_supplier_fuzzy_matching():
    suppliers = tools.load_suppliers()
    m1 = tools.match_supplier("grag saplayer", suppliers)
    assert m1["matched"] is True
    assert m1["canonical_id"] == "Supplier B"

    m2 = tools.match_supplier("Supplier D", suppliers)
    assert m2["matched"] is True
    assert m2["canonical_id"] == "Supplier B"

    unknown = tools.match_supplier("Unknown Vendor XYZ", suppliers)
    assert unknown["matched"] is False


def test_whatsapp_parser_and_masking():
    sample = (
        "12/12/2026, 10:32 am - Supervisor 1: Site B se 2 drill machine chahiye\n"
        "kal subah\n"
        "12/12/2026, 10:35 am - Supervisor 2: ok"
    )
    parsed = ingest.parse_whatsapp_export(sample)
    assert len(parsed) == 2
    assert "kal subah" in parsed[0]["text"]
    assert parsed[0]["idempotency_key"] != parsed[1]["idempotency_key"]

    masked = masking.mask_text("Call 9876543210 or mail test@example.com")
    assert "9876543210" not in masked
    assert "test@example.com" not in masked


def test_find_affected_from_call():
    open_cards = [
        {
            "id": 7,
            "sender": "Supervisor 2",
            "summary": "Transfer: 2 drill machine (Site B -> Site A)",
            "raw_text": "Site B se 2 drill machine Site A bhej do",
            "status": "needs_info",
            "flags": ["low_confidence"],
            "details": {
                "item": "drill machine",
                "from_site": "Site B",
                "to_site": "Site A",
            },
        }
    ]
    supervisors = tools.load_site_supervisors()
    inventory = tools.load_inventory()

    affected = tools.find_affected_from_call(
        spoken_with="Client A",
        summary="Cleared on call: confirm drill machine shift from Site B to Site A tomorrow.",
        open_approvals=open_cards,
        site_supervisors=supervisors,
        inventory=inventory,
    )
    recipients = {p["recipient"] for p in affected}
    assert "Supervisor 2" in recipients
    assert "Supervisor 1" in recipients
    assert "Client A" in recipients
    # Card #7 was needs_info so affected entries should flag clarification
    sup2 = next(p for p in affected if p["recipient"] == "Supervisor 2")
    assert sup2["needs_clarification"] is True
    assert sup2["approval_id"] == 7
