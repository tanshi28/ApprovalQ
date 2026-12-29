# ApprovalQ Architecture

## End-to-End Request & Call-Context Flow

```mermaid
flowchart TD
    A["WhatsApp .txt Export / Web Form"] --> B["ingest.py / dispatcher.py\nParse + SHA-256 Idempotency"]
    T["Telegram Bot (telegram_bot.py)\nLive Supervisor Messages / /where / /call"] --> B
    B --> C{"Duplicate?"}
    C -- Yes --> D["Skip Duplicate"]
    C -- No --> E["agent.py: Gemini Extract JSON\n+ Injection Scan + Schema Check"]
    E --> F["tools.py: Plain-Python Checks\n(Availability, Clash, Totals, Supplier Match)"]
    F --> G["Rule-Based Confidence + Flags"]
    G --> H{"Chatter?"}
    H -- Yes --> I["Log & Filter Out"]
    H -- No --> J["Create Owner Approval Card\n(awaiting_owner / needs_info)"]
    J --> K["Owner Decision\n(Web Dashboard / Signed Link / Telegram Buttons)"]
    K -- Approved --> L["Write movement_log or ledger\n+ Prepare Draft Replies (Owner Sends)"]
    K -- Rejected / Ask --> M["Prepare Draft Reply (Owner Sends)"]

    P["Owner Phone-Call Update\n(Dashboard Form or Telegram /call)"] --> Q["tools.py: find_affected_from_call\nMatch Open Cards & Site Supervisors"]
    Q --> R["call_updates & call_notifications\nPer-Person Drafts (needs_clarification flag)"]
    R --> S["Owner Approves / Skips Each Draft\n(Never Auto-Sent)"]
```

## Five-Layer Observability & Hardening Design
1. **Channels & UI (`templates/`, `telegram_bot.py`):** Server-rendered Jinja2 HTML dashboard plus optional live Telegram Bot API long-polling pilot with owner-only inline buttons.
2. **API / Gateway (`main.py`):** Pydantic HTTP `422` validation, HMAC session cookie auth, sliding-window rate limiting (`30/min`), `X-Request-ID` middleware, and `/health` DB connectivity check.
3. **LLM Layer (`agent.py`):** Untrusted-input framing, regex prompt-injection detection, 30s timeout, `429`/`503` retries, daily call budget cap (`200/day`), optional two-pass routing (`v1` -> `v2`), and safe fallback to `unclear`.
4. **Deterministic Business Tools (`tools.py`, `links.py`):** Inventory availability, same-date clashes, balance arithmetic (`dawan ji return` subtracted), fuzzy supplier matching (`Supplier B` / `D`), rule-based confidence, affected-people matching after phone calls, and HMAC single-use expiring approval links.
5. **Storage & Logging (`database.py`, `masking.py`):** Plain `sqlite3` persistence (`messages`, `extractions`, `approvals`, `movement_log`, `ledger`, `llm_calls`, `overrides`, `link_tokens`, `call_updates`, `call_notifications`), PII-masked JSON logs, and `/admin/metrics` cost/latency dashboard.
