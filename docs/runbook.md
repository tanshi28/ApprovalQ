# ApprovalQ Runbook & Incident Response

## 1. Health & Observability Endpoints
- **Health check:** `GET /health` — verifies the database responds (`SELECT 1`). Returns HTTP `200` when healthy or `503` if SQLite is unreachable.
- **Metrics dashboard:** `GET /admin/metrics` (or `GET /api/metrics`) — shows total messages, pending cards, total LLM calls, error count, average latency, tokens, and estimated USD cost.
- **Logs:** Structured JSON lines on stdout with PII masked (`[PHONE_MASKED]`, `[EMAIL_MASKED]`). Filter by `request_id` or `level="ERROR"`.

## 2. Four-Step Production Incident Workflow
1. **Acknowledge:** Confirm the user's symptom (e.g., slow cards, failed upload, login error) and check `/health` + `/admin/metrics`.
2. **Inspect:** Check structured logs for the `request_id`, HTTP status codes (`422`, `429`, `500`), and `llm_calls` `error_type`. Reproduce safely in a local/staging database copy (`APP_ENV=development`).
3. **Identify Root Cause:** Isolate whether the failure is in API validation, LLM timeout/budget limit, CSV reference data, or SQLite lock.
4. **Fix & Rollback:** Fix only the root cause, add a regression test in `pytest`, verify CI passes, deploy, and keep the previous Docker image tag ready to roll back if errors recur.

## 3. Common Failure Cases
- **`LLM_API_KEY` missing or API timeout:** `agent.py` catches the error, logs `success=0` to `llm_calls`, and routes the message to `needs_info` so nothing is silently dropped.
- **Daily LLM budget hit (`DAILY_LLM_CALL_LIMIT`):** New messages are queued for manual owner review until the next UTC day or limit increase.
- **`POST /admin/reset` returns `403`:** Expected in `APP_ENV=production`. Set `APP_ENV=development` only in local/test environments.
- **Signed link returns `403`:** Either expired (`LINK_EXPIRY_MINUTES`), already used once, tampered with, or opened while logged in as a user other than `bound_user`.
