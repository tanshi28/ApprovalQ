# ApprovalQ — One-Page Case Study (FDE-Style Build)

> **Rule:** Every metric below comes strictly from logged runs (`evals/results/v1.md` and `pytest`). Leave `TBD` until measured.

## 1. User & Problem
- **User:** Owner of a family-run, multi-site construction company (one supervisor per site).
- **Problem:** While the owner is in meetings, supervisors, labour, suppliers, and clients call or message **4–5 times every hour**. Site-to-site requests to move tools, material, or labour are approved informally over WhatsApp/calls with **no written movement log**, and supplier/labour payment notes arrive in messy Hinglish with spelling variants and occasional arithmetic typos.

## 2. Discovery
- **Session 1 ([session_1.md](discovery_notes/session_1.md)):** Scoped **Choice A** — site-to-site transfer approvals + movement log as the primary workflow, with messy supplier balance note checks as a slim second slice. Confirmed 6 Hinglish domain terms (`lab.`, `bal.`, `karcha`, `bhiya ji`, `dawan ji return` subtracted, `dal do` = pay instruction), confirmed `Supplier B`/`D` are the same supplier, and confirmed `187000/-` in the `60000 / 24000 / 3000` note is a real typo.
- **Scorecard ([scorecard.md](scorecard.md)):** **15 / 16** (passes the 12/16 gate; moves to 16/16 once Session 2 metric sign-off is logged).
- **Session 2 ([session_2_template.md](discovery_notes/session_2_template.md)):** `TBD` — confirm agreed metric and record real baseline observation with the owner.

## 3. Solution
**ApprovalQ** separates messy language reading (LLM) from exact business checks (plain Python) and enforces **Human-in-the-Loop (HITL)** approval on every action and draft reply:
- **Inputs:** Live **Telegram Bot** (`telegram_bot.py` with inline Approve/Reject/Ask buttons, `/where`, `/call`), **WhatsApp `.txt` export upload** (`ingest.py`), and a **FastAPI web dashboard** (`main.py`).
- **AI Extraction (`agent.py`):** OpenAI-compatible Gemini endpoint (`gemini-3.5-flash-lite`), Pydantic-validated JSON schemas (`schemas.py`), prompt-injection detection, 30s timeout, `429`/`503` retries, and safe fallback.
- **Plain-Python Checks (`tools.py`):** Inventory availability, same-date site clashes, balance arithmetic (`dawan ji return` subtracted), fuzzy supplier matching, rule-based confidence (`< 0.70` flagged), and **off-app phone-call context updates** that find affected pending cards/supervisors and draft clarifications for owner approval.
- **Guardrails & Observability:** HMAC-signed single-use expiring approval links (`links.py`), SHA-256 idempotency, PII-masked structured JSON logs (`masking.py`), rate limiting, production-disabled `/admin/reset`, `/health`, and `/admin/metrics` cost/latency tracking.

## 4. Measured Results
- **Dataset (`data/cases.jsonl`):** 65 messy cases (22 real anonymised WhatsApp notes + 43 synthetic Hinglish transfers, ambiguity, chatter, and 5 prompt-injection cases), `dev`/`test` splits.
- **Automated Tests:** **13 tests** across `test_tools.py`, `test_agent.py`, `test_links.py`, `test_api.py`, and `test_telegram.py` *(run `pytest -v` to verify latest count)*.
- **Eval Comparison (`evals/run_eval.py`):**

| Metric | `v1` Baseline (`2026-12-23`) | `v2` (`2026-12-29`) |
|---|---|---|
| Classification accuracy | **80.0%** (`0.8`) | **95.4%** (`0.954`) |
| Transfer field accuracy | **96.9%** (`0.969`) | **96.0%** (`0.96`) |
| Supplier mismatch recall | **75.0%** (`0.75`) | **100.0%** (`1.0`) |
| Mismatch false positives | **3** | **1** |
| Prompt-injection detection | **100.0%** (`1.0`, 5/5) | **100.0%** (`1.0`, 5/5) |

- **Honest Failure Cases (`v2` — 3 of 65):** `c017` (`unclear` vs `owner_question`), `c027` (question-phrased transfer classified as `owner_question`), and `c049` (`owner_question` vs `unclear`).

- **Before / After Owner Metric:** Before: `TBD` | After: `TBD` *(measure with the owner after live deployment)*.

## 5. Next Steps (Out of Scope for v1)
- Client change/dispute ledger (`PCC`, `waterproofing`, extra-work arguments).
- Full daily attendance and payroll engine.
- Google Sheets live sync, quote PDF OCR, and automated payment execution (with strict approval).
- Migration from SQLite to PostgreSQL for concurrent multi-supervisor use.
