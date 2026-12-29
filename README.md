# ApprovalQ

**ApprovalQ** is an FDE-style AI approval and tracking assistant built for a family-run, multi-site construction company. Site supervisors send messy Hinglish WhatsApp messages all day (tool/material/labour transfers, supplier balances, and quick questions) while the owner is in meetings. ApprovalQ extracts structured details, verifies inventory availability and balance math in plain Python, and shows the owner short Approve / Reject / Ask cards. Approved transfers are written to a movement log.

> **Human-in-the-Loop Guarantee:** ApprovalQ never sends external messages, never changes real stock automatically, and never triggers payments.

---

## Run Locally in Under 10 Minutes

1. **Create a virtual environment and install dependencies:**
   ```bash
   python -m venv .venv
   # Windows PowerShell:
   .venv\Scripts\Activate.ps1
   # Linux/macOS:
   source .venv/bin/activate

   pip install -r requirements.txt
   ```

2. **Configure environment variables:**
   ```bash
   copy .env.example .env   # Linux/macOS: cp .env.example .env
   ```
   Set `APP_SECRET_KEY`, `OWNER_PASSWORD`, `ADMIN_PASSWORD`, and your `LLM_API_KEY` inside `.env`.

3. **Run tests (mocked LLM — no API calls needed):**
   ```bash
   flake8 .
   pytest -v
   ```

4. **Start the web dashboard:**
   ```bash
   uvicorn main:app --reload
   ```
   Open `http://localhost:8000` and log in with `OWNER_USERNAME` / `OWNER_PASSWORD` from `.env`.

5. **Run the evaluation script (requires `LLM_API_KEY` in `.env`):**
   ```bash
   python evals/run_eval.py --version v1
   ```
   Results are saved to `evals/results/v1.json` and `evals/results/v1.md`.

6. **Run with Docker:**
   ```bash
   docker compose up -d --build
   ```

7. **Run the live Telegram Bot pilot (optional, works alongside the dashboard):**
   1. Open Telegram, message `@BotFather`, run `/newbot`, and copy the token.
   2. Add `TELEGRAM_BOT_TOKEN=your_token` to `.env`.
   3. Run `python telegram_bot.py`, message `/myid` to your bot from the owner's phone, and put that number in `TELEGRAM_OWNER_CHAT_ID=` inside `.env`, then restart `python telegram_bot.py`.
   4. Commands supported:
      - Any Hinglish message → queued as an approval card sent to the owner with **Approve / Reject / Ask Info** buttons.
      - `/where <item>` → checks the last approved location in `movement_log`.
      - `/call Client A | Cleared pipe shift at Site B tomorrow` (owner-only) → logs phone-call context and finds affected people with drafts.

---

## File-by-File Guide (Plain-English Summary)

| File | Responsibility |
|---|---|
| `config.py` | Reads `.env` settings, model names, timeouts, token prices, and daily call limits. |
| `schemas.py` | Pydantic models for input validation (HTTP `422`) and structured LLM JSON outputs. |
| `masking.py` | Masks phone numbers/emails and writes structured JSON logs. |
| `database.py` | Plain `sqlite3` tables and CRUD helpers (`messages`, `approvals`, `movement_log`, `ledger`, `llm_calls`, `link_tokens`, `overrides`, `call_updates`, `call_notifications`). |
| `ingest.py` | Parses WhatsApp `.txt` exports and computes SHA-256 `idempotency_key` hashes. |
| `tools.py` | Deterministic plain-Python checks (`check_availability`, `check_clash`, `check_totals`, `match_supplier`, `compute_rule_confidence`, `find_affected_from_call`). |
| `agent.py` | Calls the LLM with `glossary.json`, checks for prompt injections, validates JSON schemas, logs token cost/latency, and falls back safely on errors. |
| `links.py` | Creates and verifies HMAC-signed, single-use, expiring approval links. |
| `dispatcher.py` | Connects ingest -> extraction -> checks -> owner approval cards -> `movement_log` / `ledger` writes -> call-context updates. |
| `telegram_bot.py` | Live Telegram Bot API long-polling pilot (inline Approve/Reject buttons, `/where`, `/call`, `/myid`). |
| `main.py` | FastAPI server: `/health`, login cookies, dashboard, `/api/messages`, `/api/upload-whatsapp`, `/api/call-updates`, `/admin/metrics`, and env-gated `/admin/reset`. |
| `evals/run_eval.py` | Runs `data/cases.jsonl` and generates versioned evaluation reports. |

---

## Out of Scope / Next Steps
- Client change/dispute tracking (`PCC` / `waterproofing` arguments)
- Full daily worker attendance and payroll engine
- Quote PDF OCR and automated bank/UPI payouts
- Live WhatsApp Business API integration (requires Meta business verification)
