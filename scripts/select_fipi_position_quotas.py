"""Select a deterministic, provenance-checked quota per official EGE position.

This is a metadata-only selection report. It never writes to SQLite and does not
turn ranked suggestions into accepted classifications.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path


def read_json(path: Path) -> dict:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"{path} must contain a JSON object")
    return payload


def is_accepted_mapping(entry: dict, allowed_topics: dict[int, set[str]]) -> bool:
    number = entry.get("exam_number")
    topic = str(entry.get("topic") or "").strip()
    if not isinstance(number, int) or isinstance(number, bool) or number not in allowed_topics:
        return False
    if topic not in allowed_topics[number]:
        return False
    accepted_auto_methods = {
        "unique_official_kes_code_position",
        "official_fipi_page_position",
        "official_literature_specification_task_form",
        "official_math_basic_specification_task_form",
        "official_math_profile_specification_task_form",
        "official_math_specification_task_form",
        "official_biology_specification_task_form",
        "official_informatics_specification_task_form",
        "official_russian_specification_task_form",
        "official_physics_specification_task_form",
        "official_chemistry_specification_task_form",
        "official_history_specification_task_form",
        "official_geography_specification_task_form",
        "official_social_studies_specification_task_form",
        "official_language_writing_task_form",
    }
    auto = (
        entry.get("validation_status") == "auto_accepted_by_rule"
        and entry.get("classification_method") in accepted_auto_methods
    )
    human = (
        entry.get("review_status") == "human_verified"
        and bool(str(entry.get("verified_by") or "").strip())
    )
    return auto or human


def build_quota_report(
    classifications: dict,
    structure: dict,
    limit_per_position: int = 100,
) -> dict:
    if limit_per_position < 1:
        raise ValueError("limit_per_position must be positive")
    subject_structures = structure.get("subjects", {})
    classification_subjects = classifications.get("subjects", {})
    stats_source = classifications.get("statistics", {})
    suggestions_source = classifications.get("suggestions", {})
    subjects_report: dict[str, dict] = {}
    selected: dict[str, dict[str, list[str]]] = {}

    for subject, mappings in sorted(classification_subjects.items()):
        if subject not in subject_structures or not isinstance(mappings, dict):
            continue
        official_positions = subject_structures[subject].get("exam_numbers", [])
        allowed_topics = {
            group["exam_number"]: {
                *(str(topic).strip() for topic in group.get("topics", []) if str(topic).strip()),
                *([str(group.get("title") or "").strip()] if str(group.get("title") or "").strip() else []),
            }
            for group in official_positions
            if isinstance(group, dict)
            and isinstance(group.get("exam_number"), int)
            and not isinstance(group.get("exam_number"), bool)
        }

        grouped: dict[int, list[str]] = {}
        rejected_mapping = 0
        for qid, entry in mappings.items():
            if not isinstance(entry, dict) or not is_accepted_mapping(entry, allowed_topics):
                rejected_mapping += 1
                continue
            grouped.setdefault(entry["exam_number"], []).append(str(qid))

        subject_stats = stats_source.get(subject, {}) if isinstance(stats_source, dict) else {}
        queue_items = int(subject_stats.get("queue", len(mappings)))
        oral_excluded = int(subject_stats.get("oral_excluded", 0))
        suggestion_count = len(suggestions_source.get(subject, {})) if isinstance(suggestions_source, dict) else 0
        auto_or_human_count = sum(len(qids) for qids in grouped.values())
        unclassified_without_suggestion = max(
            0,
            queue_items - oral_excluded - auto_or_human_count - suggestion_count - rejected_mapping,
        )

        subject_selected: dict[str, list[str]] = {}
        position_counts: dict[str, dict] = {}
        for number in sorted(allowed_topics):
            qids = sorted(set(grouped.get(number, [])))
            chosen = qids[:limit_per_position]
            subject_selected[str(number)] = chosen
            position_counts[str(number)] = {
                "available_verified": len(qids),
                "selected": len(chosen),
                "shortfall": max(0, limit_per_position - len(chosen)),
                "over_quota": max(0, len(qids) - limit_per_position),
            }
        selected[subject] = subject_selected
        subjects_report[subject] = {
            "queue_items": queue_items,
            "oral_excluded": oral_excluded,
            "verified_mappings": auto_or_human_count,
            "review_suggestions_not_selected": suggestion_count,
            "unclassified_without_suggestion": unclassified_without_suggestion,
            "rejected_or_invalid_mappings": rejected_mapping,
            "positions": position_counts,
            "selected_total": sum(len(values) for values in subject_selected.values()),
        }

    return {
        "schema_version": 1,
        "policy": "Only deterministic or explicitly human-verified mappings to official exam positions are selected. Ranked suggestions are never selected.",
        "limit_per_position": limit_per_position,
        "subjects": subjects_report,
        "selected_qids": selected,
        "answer_keys_verified": False,
        "sqlite_modified": False,
    }


def completion_errors(report: dict, structure: dict) -> list[str]:
    """Return every subject/official position that has fewer than its target."""
    errors: list[str] = []
    target = int(report.get("limit_per_position", 100))
    expected_subjects = structure.get("subjects", {})
    actual_subjects = report.get("subjects", {})
    for subject, subject_data in sorted(expected_subjects.items()):
        if subject not in actual_subjects:
            errors.append(f"{subject}: no classification inventory")
            continue
        actual_positions = actual_subjects[subject].get("positions", {})
        for position in subject_data.get("exam_numbers", []):
            number = position.get("exam_number")
            if not isinstance(number, int) or isinstance(number, bool):
                continue
            counts = actual_positions.get(str(number))
            if counts is None:
                errors.append(f"{subject} task {number}: missing from quota report")
            elif int(counts.get("selected", 0)) < target:
                errors.append(
                    f"{subject} task {number}: {counts.get('selected', 0)}/{target} "
                    f"(shortfall {counts.get('shortfall', target)})"
                )
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description="Select exactly N verified tasks per official EGE position when available.")
    parser.add_argument("--classifications", type=Path, required=True)
    parser.add_argument("--structure", type=Path, default=Path("data/bank/exam_structure_2027.json"))
    parser.add_argument("--limit-per-position", type=int, default=100)
    parser.add_argument("--output", type=Path, default=Path("fipi-position-quota.json"))
    parser.add_argument(
        "--require-complete",
        action="store_true",
        help="Exit with status 2 unless every official position in every subject has the full quota.",
    )
    args = parser.parse_args()
    if args.limit_per_position < 1:
        parser.error("--limit-per-position must be positive")
    structure = read_json(args.structure)
    report = build_quota_report(
        read_json(args.classifications),
        structure,
        args.limit_per_position,
    )
    errors = completion_errors(report, structure)
    report["completion"] = {
        "target_per_position": args.limit_per_position,
        "complete": not errors,
        "shortfall_count": len(errors),
        "shortfalls": errors,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    totals = {
        "subjects": len(report["subjects"]),
        "selected": sum(value["selected_total"] for value in report["subjects"].values()),
        "shortfall_positions": sum(
            1
            for value in report["subjects"].values()
            for position in value["positions"].values()
            if position["shortfall"] > 0
        ),
        "sqlite_modified": False,
    }
    totals["complete"] = not errors
    totals["shortfall_positions"] = len(errors)
    print(json.dumps(totals, ensure_ascii=False, indent=2))
    if args.require_complete and errors:
        print("INCOMPLETE: every listed position must contain the full verified quota.")
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
