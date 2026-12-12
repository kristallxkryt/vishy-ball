"""Measure AI rubric advice against human-scored validation examples.

This report is diagnostic only. It never authorizes automatic grading.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from statistics import mean


def calibrate(payload: dict, min_samples: int = 30) -> dict:
    records = payload.get("records")
    if not isinstance(records, list):
        raise ValueError("Calibration input must contain a records array")
    split = str(payload.get("split") or "")
    if split != "validation":
        raise ValueError("Calibration data must be explicitly marked split='validation'")

    by_criterion: dict[str, list[dict]] = {}
    for record in records:
        if not isinstance(record, dict):
            continue
        criteria = record.get("criteria")
        if not isinstance(criteria, list):
            continue
        for item in criteria:
            if not isinstance(item, dict):
                continue
            criterion_id = str(item.get("criterion_id") or "").strip()
            human = item.get("human_score")
            ai = item.get("ai_score")
            maximum = item.get("max_score")
            if (
                not criterion_id
                or any(not isinstance(value, (int, float)) or isinstance(value, bool) for value in (human, ai, maximum))
                or maximum < 0
                or not 0 <= human <= maximum
                or not 0 <= ai <= maximum
            ):
                continue
            by_criterion.setdefault(criterion_id, []).append({
                "human": float(human),
                "ai": float(ai),
                "max": float(maximum),
            })

    summary = {}
    for criterion_id, values in sorted(by_criterion.items()):
        errors = [item["ai"] - item["human"] for item in values]
        absolute = [abs(error) for error in errors]
        summary[criterion_id] = {
            "samples": len(values),
            "mae": round(mean(absolute), 4),
            "mean_bias": round(mean(errors), 4),
            "exact_match_rate": round(sum(error == 0 for error in errors) / len(errors), 4),
            "within_one_point_rate": round(sum(abs(error) <= 1 for error in errors) / len(errors), 4),
            "sufficient_sample_size": len(values) >= min_samples,
        }
    overall_values = [value for values in by_criterion.values() for value in values]
    overall_errors = [item["ai"] - item["human"] for item in overall_values]
    overall = {
        "criterion_scores": len(overall_values),
        "mae": round(mean(abs(error) for error in overall_errors), 4) if overall_errors else None,
        "exact_match_rate": round(sum(error == 0 for error in overall_errors) / len(overall_errors), 4) if overall_errors else None,
    }
    return {
        "status": "diagnostic_only",
        "split": split,
        "records": len(records),
        "min_samples_per_criterion": min_samples,
        "overall": overall,
        "criteria": summary,
        "auto_grade_allowed": False,
        "human_confirmation_required": True,
        "note": "Metrics are not a release approval. A separate human decision, subject-specific validation and ongoing monitoring are required before changing grading policy.",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Calibrate AI rubric advice against human scores.")
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=Path("data/bank/ai_rubric_calibration_report.json"))
    parser.add_argument("--min-samples", type=int, default=30)
    args = parser.parse_args()
    if args.min_samples < 1:
        parser.error("--min-samples must be positive")
    report = calibrate(json.loads(args.input.read_text(encoding="utf-8")), args.min_samples)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
