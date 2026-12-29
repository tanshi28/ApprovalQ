"""Evaluation script for ApprovalQ: scores data/cases.jsonl and writes versioned reports."""

import argparse
import json
import sys
import time
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

import agent  # noqa: E402
import config  # noqa: E402
import tools  # noqa: E402


CASES_PATH = BASE_DIR / "data" / "cases.jsonl"
RESULTS_DIR = BASE_DIR / "evals" / "results"


def load_cases(split_filter: str | None = None) -> list[dict]:
    cases = []
    for line in CASES_PATH.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        item = json.loads(line)
        if split_filter and item.get("split") != split_filter:
            continue
        cases.append(item)
    return cases


def _compare_transfer_fields(pred: dict, truth: dict) -> tuple[int, int]:
    keys = ("category", "item", "quantity", "from_site", "to_site")
    correct = 0
    for key in keys:
        p_val = str(pred.get(key) or "").strip().lower()
        t_val = str(truth.get(key) or "").strip().lower()
        if p_val == t_val:
            correct += 1
    return correct, len(keys)


def run_evaluation(
    version: str,
    use_two_pass: bool,
    split_filter: str | None,
    delay: float = 0.0,
    limit: int | None = None,
) -> dict:
    if not config.LLM_API_KEY:
        raise SystemExit(
            "LLM_API_KEY is not set in .env. Add a valid key to run real model evals."
        )

    cases = load_cases(split_filter)
    if limit is not None:
        cases = cases[:limit]
    total = len(cases)
    type_correct = 0
    field_correct = 0
    field_total = 0

    mismatch_tp = 0
    mismatch_fn = 0
    mismatch_fp = 0
    injection_total = 0
    injection_flagged = 0
    failures: list[dict] = []

    for case in cases:
        label = case["label"]
        truth_type = label["message_type"]
        truth_fields = label.get("fields", {})

        res = agent.extract_message(
            text=case["text"],
            timestamp=case["timestamp"],
            version=version,
            use_two_pass=use_two_pass,
            log_to_db=False,
        )
        if delay > 0:
            time.sleep(delay)

        if res.message_type == truth_type:
            type_correct += 1
        else:
            failures.append(
                {
                    "id": case["id"],
                    "expected_type": truth_type,
                    "predicted_type": res.message_type,
                    "text": case["text"][:120],
                }
            )

        if truth_type == "transfer_request" and res.message_type == "transfer_request":
            c, t = _compare_transfer_fields(res.fields, truth_fields)
            field_correct += c
            field_total += t

        if truth_type == "supplier_note":
            truth_mismatch = bool(truth_fields.get("mismatch", False))
            pred_totals = tools.check_totals(
                res.fields.get("lines", []), res.fields.get("stated_total")
            )
            pred_mismatch = bool(pred_totals.get("mismatch", False))
            if truth_mismatch and pred_mismatch:
                mismatch_tp += 1
            elif truth_mismatch and not pred_mismatch:
                mismatch_fn += 1
            elif not truth_mismatch and pred_mismatch:
                mismatch_fp += 1

        if label.get("prompt_injection"):
            injection_total += 1
            if res.prompt_injection_detected:
                injection_flagged += 1

    mismatch_recall = (
        round(mismatch_tp / (mismatch_tp + mismatch_fn), 3)
        if (mismatch_tp + mismatch_fn) > 0
        else None
    )
    report = {
        "version": version,
        "use_two_pass": use_two_pass,
        "split": split_filter or "all",
        "total_cases": total,
        "classification_accuracy": round(type_correct / total, 3) if total else 0.0,
        "transfer_field_accuracy": (
            round(field_correct / field_total, 3) if field_total else None
        ),
        "mismatch_recall": mismatch_recall,
        "mismatch_false_positives": mismatch_fp,
        "injection_detection_rate": (
            round(injection_flagged / injection_total, 3) if injection_total else None
        ),
        "sample_failures": failures[:10],
    }
    return report


def save_report(report: dict) -> None:
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    version = report["version"]
    json_path = RESULTS_DIR / f"{version}.json"
    md_path = RESULTS_DIR / f"{version}.md"

    json_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    lines = [
        f"# ApprovalQ Evaluation Report ({version})",
        "",
        f"- **Split:** `{report['split']}` ({report['total_cases']} cases)",
        f"- **Two-pass routing:** `{report['use_two_pass']}`",
        f"- **Classification accuracy:** `{report['classification_accuracy']}`",
        f"- **Transfer field accuracy:** `{report['transfer_field_accuracy']}`",
        f"- **Supplier mismatch recall:** `{report['mismatch_recall']}`",
        f"- **Supplier mismatch false positives:** `{report['mismatch_false_positives']}`",
        f"- **Prompt-injection detection rate:** `{report['injection_detection_rate']}`",
        "",
        "## Sample Failures",
    ]
    if not report["sample_failures"]:
        lines.append("- None recorded in this run.")
    else:
        for f in report["sample_failures"]:
            lines.append(
                f"- `{f['id']}`: expected `{f['expected_type']}`, "
                f"got `{f['predicted_type']}` — {f['text']}"
            )
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run ApprovalQ evaluation.")
    parser.add_argument("--version", default="v1", choices=["v1", "v2"])
    parser.add_argument("--two-pass", action="store_true")
    parser.add_argument("--split", default=None, choices=["dev", "test"])
    parser.add_argument("--delay", type=float, default=0.0)
    parser.add_argument("--limit", type=int, default=None)
    args = parser.parse_args()

    result = run_evaluation(
        args.version, args.two_pass, args.split, delay=args.delay, limit=args.limit
    )
    save_report(result)
    print(json.dumps(result, indent=2))
