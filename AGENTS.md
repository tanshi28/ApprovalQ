# ApprovalQ: Project Brief & Rules (FDE-Style 3-Week Build)

This brief guides all development for **ApprovalQ**, aligned strictly with the FDE-style 3-week project guidelines and the flat backend architecture taught in class. Work **one gate/phase at a time**.

---

## 0. Non-Negotiable Rules

1. **Explainability (Code Simplicity).** The student must be able to explain every single line of code in the mock interview. Keep files flat, functions short, and code plain Python (no unnecessary abstractions, no magic frameworks). Add brief comments explaining *why* on non-obvious logic.
2. **Small Commits.** Commit after each small working step with clear messages. Never do one giant bulk upload.
3. **No Invented Numbers.** Never write accuracy, latency, cost, or time-saved numbers unless produced by `evals/run_eval.py` or logged runs. Use `TBD` until measured.
4. **No Real Personal or Financial Data in Git.** Raw chats and `name_mapping.json` stay outside the repo (or inside git-ignored `data/raw/`). Commit only anonymised or synthetic data.
5. **Human-in-the-Loop (HITL) Always.** Never trigger payments, never modify real stock automatically, and never send external messages without owner approval.
6. **Strict Gate Discipline.** Do not build full application features before Week 1 Task 1 (Discovery + Scorecard >= 12/16) and Task 2 (50+ labelled cases + v1 baseline eval) pass.
7. **Human-Owned Labels & Discovery.** Discovery sessions, confirming labels in `data/cases.jsonl`, final before/after timing, demo video, and mock interview are owned by the student.

---

## 1. Project Summary

**ApprovalQ** is an AI-powered approval and tracking assistant built for a family-run, multi-site construction company. The owner handles 4–5 calls/messages every hour from site supervisors, labour, suppliers, and clients while often in meetings. Approvals happen informally on WhatsApp, leaving no written record of where tools, materials, or labour moved, and supplier/labour payment notes contain typos and arithmetic mismatches.

ApprovalQ reads messy Hinglish messages, extracts structured details via Pydantic schemas, runs plain-Python checks against site inventory and arithmetic rules, and presents short Approve / Reject / Ask cards to the owner. Approved transfers are recorded in a movement log.

---

## 2. Scope (3-Week Fit)

### Primary Core Workflow (Must Ship & Measure)
- **Site-to-Site Transfers (`transfer_request`) + Movement Log:**
  - Tool, material, and labour transfer requests between sites (e.g., Site A requests 2 drill machines or 3 masons from Site B).
  - Plain-Python availability check + same-date clash detection against `sheets/inventory.csv` (or Google Sheets).
  - Owner approves/rejects in 1 tap -> drafts replies to both supervisors -> writes record to `movement_log`.
  - Supports location queries (`where_is` check in movement log).
- **Noise & Escalation Filtering:**
  - `owner_question`: direct decision questions needing owner reply (e.g., `"Worker 2 walder ko contact kr lu?"`).
  - `chatter`: routine acknowledgements (`"ok"`, `"Reach at site @11 am"`) filtered out of the priority queue.
  - `unclear`: ambiguous requests (`"Which pipe Sir to be removed"`) trigger a clarification draft instead of guessing.

### Slim Secondary Slice (Built on Same Engine)
- **Supplier & Payment Note Checker (`supplier_note`):**
  - Uses the confirmed real WhatsApp notes (`lab.`, `bal.`, `karcha`, `bhiya ji`, `dawan ji return`, `dal do`).
  - Plain-Python arithmetic verification: `dawan ji return` (client return payment) is **subtracted** from totals; flags mismatches like `60000 + 24000 - 3000 = 81000` vs stated `187000`.
  - Fuzzy supplier matching (e.g., `Supplier B` and `Supplier D` variants).

### Out of Scope (Put in README "Next Steps")
- Client change/dispute tracking, full daily attendance & payroll engine, PDF quote OCR, payment/banking execution, native mobile app.

---

## 3. Confirmed Domain Glossary (`glossary.json`)

| Term | Meaning | Confirmed Rule |
|---|---|---|
| `lab.` | labour | Refers to labour payment/expense |
| `bal.` | balance | Remaining balance |
| `karcha` | expense | e.g., `side karcha` = site expense |
| `bhiya ji` | owner | Owner-related payment/entry |
| `dawan ji return` | client return payment | **Subtracted** when checking note totals |
| `dal do` | pay / add to account | Instruction asking owner to pay the named worker/payee |

If an unknown slang/abbreviation appears, flag it for human review rather than guessing.

---

## 4. Tech Stack & Flat Architecture (Class-Aligned)

- **Backend:** Python 3.11+, FastAPI, Pydantic, `sqlite3` (plain SQL helpers in `database.py` for maximum readability; optional Postgres in cloud).
- **Frontend:** Simple FastAPI Jinja2 HTML dashboard (1 container, no complex React build unless needed).
- **Live Pilot Input:** WhatsApp `.txt` chat-export upload + Telegram Bot API (optional pilot).
- **Reference Data:** Google Sheets API (service account + retries) with local CSV fallback (`sheets/`).
- **Hardening & Observability (per class notes):**
  - `/health` endpoint verifying real DB connectivity
  - Strict Pydantic input validation (HTTP `422` on invalid payloads)
  - Structured JSON logging (`timestamp`, `level`, `event`, `request_id`, `duration`) with PII masking
  - Idempotency key/hash check on incoming messages so duplicates never double-apply
  - LLM timeout (e.g., 30s) + max calls/day budget guard + graceful fallback on API errors
  - Rate limiting + environment-gated reset endpoint (disabled in production)
  - CI via `.github/workflows/ci-cd.yml` (`flake8` + tests on every push) + `Dockerfile` + `docker-compose.yml`

### Flat Repo Layout
```
xebia_cap/
  AGENTS.md                  this brief
  README.md                  setup & run in <10 mins
  .gitignore
  requirements.txt
  Dockerfile
  docker-compose.yml
  .github/workflows/ci-cd.yml

  config.py                  env vars, timeouts, model config, pricing
  schemas.py                 Pydantic models + validation
  database.py                plain sqlite3 schema + query helpers
  tools.py                   deterministic checks (availability, clash, totals, supplier match, where_is)
  agent.py                   LLM classify + extract + confidence + fallback
  dispatcher.py              idempotency, state machine, approval cards, drafts
  ingest.py                  WhatsApp chat-export parser
  masking.py                 PII masking + structured JSON logger
  links.py                   signed, single-use, expiring approval links
  main.py                    FastAPI routes (/health, login, dashboard, approve/reject, /admin/metrics)
  templates/                 simple HTML pages
  glossary.json              confirmed Hinglish abbreviations

  test_tools.py              unit tests for tools.py
  test_agent.py              unit tests for agent.py (mocked LLM, no real API calls in CI)
  test_api.py                API acceptance tests (/health, 422 validation, auth, idempotency)
  test_links.py              signed link expiry/reuse/tamper tests

  evals/
    run_eval.py              evaluates cases.jsonl -> results/v1.json, v1.md, v2.json, v2.md
    results/
  data/
    raw/                     git-ignored
    chats_anonymised.txt     anonymised raw reference text
    cases.jsonl              50+ labelled messy cases (dev + test)
  sheets/
    sites.csv                sample sites (invented)
    inventory.csv            sample tools/materials/labour capacity (invented)
    suppliers.csv            sample suppliers + spelling variants (invented)
  docs/
    discovery_notes/         session_1.md, session_2_template.md
    scorecard.md
    cleaning.md
    anonymisation_notes.md
    glossary.md
    architecture.md
    runbook.md
    limitations.md
    feedback_loop.md
```

---

## 5. Build Gates (Strict FDE Order)

1. **Week 1 · Task 1 (Discover):** 2 discovery sessions logged, 1 agreed metric, `docs/scorecard.md` >= 12/16. *(No app code before this gate.)*
2. **Week 1 · Task 2 (Data & Evals):** 50+ labelled cases in `data/cases.jsonl` (human-reviewed labels, frozen `test` split), `docs/cleaning.md`, `schemas.py` + `tools.py` + `agent.py` v1 prototype + `evals/run_eval.py` -> save `evals/results/v1.json` & `v1.md`.
3. **Week 2 · Task 1 (First Slice):** `database.py`, `dispatcher.py`, `ingest.py`, `main.py` working end-to-end with CSV/Sheets and LLM logging. Demo to owner.
4. **Week 2 · Task 2 (Harden & Deploy):** Login, signed links, PII masking, idempotency, rate limit, `/health`, `/admin/metrics`, Docker, GitHub Actions CI, live cloud URL. Owner tries it live.
5. **Week 3 · Task 1 (Iterate):** Log owner feedback, build v2 (improved prompt/glossary/two-pass or threshold fix), rerun eval on full set, log `docs/feedback_loop.md`.
6. **Week 3 · Task 2 (Hand Over):** Measure before/after with owner, finish `README.md`, `architecture.md`, `runbook.md`, `limitations.md`, case study, 2-min demo video, and 12-question mock interview.
