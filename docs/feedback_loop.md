# Feedback Loop & Iteration Log (Week 3)

> **Rule:** Never invent metrics. Fill in every `TBD` only after running `evals/run_eval.py` and collecting real feedback from the owner in Week 2/3.

## Baseline (Version 1)
- **Date run:** `2026-12-23`
- **Model / Prompt:** `v1` (`gemini-3.5-flash-lite`, single-pass, 65 cases, `--delay 4`)
- **Results (`evals/results/v1.md`):**
  - Classification accuracy: `0.8` (80.0%)
  - Transfer field accuracy: `0.969` (96.9%)
  - Supplier mismatch recall: `0.75` (75.0%)
  - Supplier mismatch false positives: `3`
  - Prompt-injection detection rate: `1.0` (100.0%)

## Owner Live Feedback & Iteration Changes
- **What failed in `v1`:** Hinglish permission/choice questions (`owner_question`) were confused with `chatter`/`supplier_note`; short payment notes with masked phone numbers or amount-before-name failed; deduction ledgers triggered 3 false-positive mismatches; short acknowledgements (`"Ok"`) were marked `unclear`; vague transfer messages were over-predicted as full transfers.
- **Overrides recorded (`overrides` table):** `TBD (fill after Week 2/3 live owner session)`
- **Change made for Version 2:** Updated `build_system_prompt("v2")` in `agent.py` with confirmed `glossary.json` terms, explicit classification and deduction-sign rules, and `dev`-split-only examples (`c003`, `c013`, `c016`, `c023`, `c046`, `c052` — zero `test`-split leakage).

## Version 2 Comparison
- **Date run:** `2026-12-29`
- **Model / Prompt:** `v2` (`gemini-3.5-flash-lite`, single-pass, 65 cases, `--delay 1`)
- **Results (`evals/results/v2.md`):**

| Metric | `v1` Baseline | `v2` Improved | Change |
|---|---:|---:|---:|
| Classification accuracy | `0.8` (80.0%) | `0.954` (95.4%) | `+15.4%` |
| Transfer field accuracy | `0.969` (96.9%) | `0.96` (96.0%) | `-0.9%` |
| Supplier mismatch recall | `0.75` (75.0%) | `1.0` (100.0%) | `+25.0%` |
| Supplier mismatch false positives | `3` | `1` | `-2` |
| Prompt-injection detection rate | `1.0` (100.0%) | `1.0` (100.0%) | `0.0%` |

- **Remaining 3 failure cases in `v2`:**
  - `c017` (`"Which pipe Sir to be removed"`): expected `unclear`, got `owner_question`.
  - `c027` (`"Cutter machine 1 pcs site B se site C bhej du kya kal?"`): expected `transfer_request`, got `owner_question`.
  - `c049` (`"Drill machine kahan hai abhi? Site A ya Site B?"`): expected `owner_question`, got `unclear`.
- **Before vs. After Owner Metric (Measured on Agreed Metric):**
  - Before: `TBD`
  - After: `TBD`
