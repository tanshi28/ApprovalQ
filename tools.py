"""Deterministic plain-Python checks for inventory, clashes, totals, and suppliers."""

import csv
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

import config


def _read_csv(filename: str, sheets_dir: Path | None = None) -> list[dict[str, str]]:
    folder = sheets_dir or config.SHEETS_DIR
    path = folder / filename
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def load_sites(sheets_dir: Path | None = None) -> set[str]:
    """Return known site names (normalized lowercase -> canonical)."""
    rows = _read_csv("sites.csv", sheets_dir)
    return {row["site_name"].strip() for row in rows if row.get("site_name")}


def load_inventory(sheets_dir: Path | None = None) -> list[dict[str, Any]]:
    """Load sample site inventory rows from CSV."""
    rows = _read_csv("inventory.csv", sheets_dir)
    items: list[dict[str, Any]] = []
    for row in rows:
        items.append(
            {
                "item": row["item"].strip(),
                "category": row["category"].strip(),
                "site": row["site"].strip(),
                "available_qty": int(row["available_qty"]),
                "unit": row["unit"].strip(),
            }
        )
    return items


def load_suppliers(sheets_dir: Path | None = None) -> list[dict[str, Any]]:
    """Load supplier canonical names and known spelling aliases."""
    rows = _read_csv("suppliers.csv", sheets_dir)
    suppliers: list[dict[str, Any]] = []
    for row in rows:
        aliases = [a.strip() for a in row.get("aliases", "").split(",") if a.strip()]
        suppliers.append(
            {
                "canonical_id": row["canonical_id"].strip(),
                "aliases": aliases,
                "role": row.get("role", "unknown_role").strip(),
            }
        )
    return suppliers


def normalize_site_name(site_name: str | None, known_sites: set[str]) -> str | None:
    """Match 'site a' or 'A' to canonical 'Site A', returning None if unknown."""
    if not site_name:
        return None
    cleaned = site_name.strip().lower()
    for site in known_sites:
        if cleaned == site.lower() or cleaned == site.lower().replace("site ", ""):
            return site
    return None


def check_availability(
    item: str | None,
    qty: int | None,
    from_site: str | None,
    inventory: list[dict[str, Any]],
) -> dict[str, Any]:
    """Check whether from_site has enough quantity of the requested item."""
    if not item:
        return {"status": "unknown_item", "available_qty": 0}

    item_lower = item.strip().lower()
    matching_item_rows = [
        row for row in inventory if row["item"].lower() == item_lower
    ]
    if not matching_item_rows:
        return {"status": "unknown_item", "available_qty": 0}

    if not from_site:
        return {"status": "unknown_site", "available_qty": 0}

    site_lower = from_site.strip().lower()
    for row in matching_item_rows:
        if row["site"].lower() == site_lower:
            avail = row["available_qty"]
            if qty is None:
                return {"status": "missing_qty", "available_qty": avail}
            if avail >= qty:
                return {"status": "available", "available_qty": avail}
            if avail > 0:
                return {"status": "partial", "available_qty": avail}
            return {"status": "unavailable", "available_qty": 0}

    return {"status": "unavailable", "available_qty": 0}


def check_clash(
    item: str | None,
    needed_by: str | None,
    to_site: str | None,
    pending_transfers: list[dict[str, Any]],
) -> dict[str, Any]:
    """Flag if another site already has a pending request for the same item on the same date."""
    if not item or not needed_by or not to_site:
        return {"has_clash": False, "clashing_site": None}

    for req in pending_transfers:
        same_item = (req.get("item") or "").strip().lower() == item.strip().lower()
        same_date = (req.get("needed_by") or "").strip() == needed_by.strip()
        other_site = (req.get("to_site") or "").strip().lower() != to_site.strip().lower()
        if same_item and same_date and other_site:
            return {"has_clash": True, "clashing_site": req.get("to_site")}

    return {"has_clash": False, "clashing_site": None}


def check_totals(
    lines: list[tuple[str, int]],
    stated_total: int | None,
) -> dict[str, Any]:
    """Verify note arithmetic. Signed amounts handle deductions like dawan ji return."""
    computed = 0
    for label, amount in lines:
        label_lower = label.lower()
        # Safety check: if caller passed a positive dawan ji return, still subtract it
        if "dawan ji return" in label_lower and amount > 0:
            computed -= amount
        else:
            computed += int(amount)

    if stated_total is None:
        return {
            "status": "no_stated_total",
            "computed_total": computed,
            "stated_total": None,
            "mismatch": False,
        }

    mismatch = computed != int(stated_total)
    return {
        "status": "mismatch" if mismatch else "ok",
        "computed_total": computed,
        "stated_total": int(stated_total),
        "mismatch": mismatch,
    }


def match_supplier(
    name: str | None,
    suppliers: list[dict[str, Any]],
    threshold: float = 0.78,
) -> dict[str, Any]:
    """Match noisy supplier spellings (e.g., grag -> Supplier B) using aliases + SequenceMatcher."""
    if not name or not name.strip():
        return {"matched": False, "canonical_id": None, "role": "unknown", "score": 0.0}

    query = name.strip().lower()
    best_score = 0.0
    best_entry: dict[str, Any] | None = None

    for entry in suppliers:
        candidates = [entry["canonical_id"]] + entry.get("aliases", [])
        for candidate in candidates:
            cand_lower = candidate.lower()
            if query == cand_lower:
                return {
                    "matched": True,
                    "canonical_id": entry["canonical_id"],
                    "role": entry["role"],
                    "score": 1.0,
                }
            score = SequenceMatcher(None, query, cand_lower).ratio()
            if score > best_score:
                best_score = score
                best_entry = entry

    if best_entry and best_score >= threshold:
        return {
            "matched": True,
            "canonical_id": best_entry["canonical_id"],
            "role": best_entry["role"],
            "score": round(best_score, 3),
        }

    return {
        "matched": False,
        "canonical_id": None,
        "role": "unknown",
        "score": round(best_score, 3),
    }


def compute_rule_confidence(
    message_type: str,
    missing_fields: list[str],
    checks: dict[str, Any],
    needs_clarification: bool,
    prompt_injection: bool,
) -> float:
    """Compute final confidence from real checks (never from the LLM's self-reported score)."""
    if prompt_injection or message_type == "unclear" or needs_clarification:
        return 0.35

    score = 0.95
    score -= 0.15 * len(missing_fields)

    if message_type == "transfer_request":
        avail_status = checks.get("availability", {}).get("status")
        if avail_status in ("unknown_item", "unknown_site", "missing_qty"):
            score -= 0.35
        elif avail_status in ("unavailable", "partial"):
            score -= 0.15
        if checks.get("clash", {}).get("has_clash"):
            score -= 0.10

    if message_type == "supplier_note":
        if checks.get("totals", {}).get("mismatch"):
            score -= 0.25
        supplier_match = checks.get("supplier_match", {})
        if supplier_match and not supplier_match.get("matched"):
            score -= 0.20
        if supplier_match.get("role") == "unknown_role":
            score -= 0.20

    return round(max(0.0, min(1.0, score)), 2)


_STOPWORDS = {
    "the", "and", "for", "with", "from", "site", "that", "this", "have", "will",
    "been", "they", "them", "about", "call", "spoke", "talked", "said", "told",
    "asks", "asked", "owner", "please", "need", "needs", "want", "wants",
    "change", "update", "cleared", "today", "tomorrow", "kal", "aaj", "bhai",
    "sir", "bhej", "karo", "krna", "hain", "hai", "nahi", "wala", "send",
}

_CLARIFY_WORDS = (
    "clarif", "confirm", "check", "verify", "which", "unclear",
    "pucho", "batao", "doubt", "pending", "question", "approve",
)


def load_site_supervisors(sheets_dir: Path | None = None) -> dict[str, str]:
    """Map canonical site name -> supervisor placeholder from sites.csv."""
    rows = _read_csv("sites.csv", sheets_dir)
    mapping: dict[str, str] = {}
    for row in rows:
        site = row.get("site_name", "").strip()
        sup = row.get("supervisor_placeholder", "").strip()
        if site and sup:
            mapping[site] = sup
    return mapping


def _extract_keywords(text: str) -> set[str]:
    cleaned = "".join(ch.lower() if ch.isalnum() else " " for ch in text)
    return {
        word
        for word in cleaned.split()
        if len(word) >= 4 and word not in _STOPWORDS
    }


def _build_call_draft(
    recipient: str, spoken_with: str, summary: str, needs_clarification: bool
) -> str:
    prefix = f"To {recipient}: Update after owner's call with {spoken_with} — {summary}"
    if needs_clarification:
        return f"{prefix} Please clarify/confirm before any action is taken."
    return f"{prefix} Please acknowledge once noted."


def find_affected_from_call(
    spoken_with: str,
    summary: str,
    open_approvals: list[dict[str, Any]],
    site_supervisors: dict[str, str],
    inventory: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Find people affected by an off-app phone call and prepare draft messages."""
    call_text = f"{spoken_with} {summary}"
    call_lower = call_text.lower()
    call_keywords = _extract_keywords(call_text)
    call_asks_clarify = any(w in call_lower for w in _CLARIFY_WORDS)

    affected: dict[str, dict[str, Any]] = {}

    def add_person(
        name: str,
        reason: str,
        needs_clarification: bool,
        approval_id: int | None = None,
    ) -> None:
        key = name.strip().lower()
        if not key:
            return
        existing = affected.get(key)
        if existing:
            if needs_clarification:
                existing["needs_clarification"] = True
            if existing["approval_id"] is None and approval_id is not None:
                existing["approval_id"] = approval_id
            if reason not in existing["reason"]:
                existing["reason"] = f"{existing['reason']}; {reason}"
            existing["draft_message"] = _build_call_draft(
                existing["recipient"],
                spoken_with,
                summary,
                existing["needs_clarification"],
            )
            return
        affected[key] = {
            "recipient": name.strip(),
            "approval_id": approval_id,
            "reason": reason,
            "needs_clarification": needs_clarification,
            "draft_message": _build_call_draft(
                name.strip(), spoken_with, summary, needs_clarification
            ),
        }

    # 1. Check open approval cards for overlapping sites, items, senders, or words
    for card in open_approvals:
        details = card.get("details", {})
        sender = card.get("sender") or ""
        card_blob = " ".join(
            str(x or "")
            for x in (
                sender,
                card.get("summary"),
                card.get("raw_text"),
                details.get("item"),
                details.get("from_site"),
                details.get("to_site"),
                details.get("supplier"),
            )
        )
        card_keywords = _extract_keywords(card_blob)

        shared_words = sorted(call_keywords & card_keywords)
        item_val = (details.get("item") or "").strip().lower()
        item_match = bool(item_val and item_val in call_lower)
        site_match = [
            site
            for site in (details.get("from_site"), details.get("to_site"))
            if site and site.lower() in call_lower
        ]
        sender_match = bool(sender and sender.lower() in call_lower)

        if not (shared_words or item_match or site_match or sender_match):
            continue

        match_bits: list[str] = []
        if sender_match:
            match_bits.append("mentioned sender")
        if site_match:
            match_bits.append(f"site {', '.join(site_match)}")
        if item_match:
            match_bits.append(f"item {details.get('item')}")
        if shared_words and not match_bits:
            match_bits.append(f"topic {', '.join(shared_words[:2])}")

        card_needs_clarify = (
            card.get("status") == "needs_info"
            or "low_confidence" in card.get("flags", [])
            or call_asks_clarify
        )
        reason = f"Pending card #{card['id']} ({', '.join(match_bits)})"
        if sender:
            add_person(sender, reason, card_needs_clarify, approval_id=card["id"])

        for site in (details.get("from_site"), details.get("to_site")):
            sup = site_supervisors.get(site or "")
            if sup:
                add_person(
                    sup,
                    f"Supervisor for {site} on card #{card['id']}",
                    card_needs_clarify,
                    approval_id=card["id"],
                )

    # 2. Any site explicitly mentioned in the call note notifies its supervisor
    for site, sup in site_supervisors.items():
        if site.lower() in call_lower:
            add_person(sup, f"Supervisor for mentioned {site}", call_asks_clarify)

    # 3. Any known item mentioned alongside a site links supervisors implicitly checked above
    _ = inventory  # kept in signature for easy future stock-owner lookup

    # 4. Always offer a confirmation draft back to spoken_with if no one else matched
    if not affected or call_asks_clarify:
        add_person(spoken_with, "Person spoken with on call", call_asks_clarify)

    return list(affected.values())
