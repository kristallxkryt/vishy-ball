"""Select a deterministic, provenance-checked quota per official EGE position.

This is a metadata-only selection report. It never writes to SQLite and does not
turn ranked suggestions into accepted classifications.
"""
from __future__ import annotations

import argparse
import json
from collections import defaultdict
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
    auto = (
        entry.get("validation_status") == "auto_accepted_by_rule"
        and entry.get("classification_method") == "unique_official_kes_code_position"
    )
    human = (
        entry.get("review_status") == "human_verified"
        and bool(str(entry.get("verified_by") or "").strip())
    )
    return auto or human


def build_quota_report(
    queue_dir: Path,
    classifications: dict,
    structure: dict,
    limit_per_position: int = 100,
) -> dict:
    if limit_per_position < 1:
        raise ValueError("limit_per_position must be positive")
    subject_structures = structure.get("subjects", {})
    classification_subjects = classifications.get("subjects", {})
    subjects_report: dict[str, dict] = {}
    selected: dict[str, dict[str, list[str]]] = {}

    for queue_path in sorted(queue_dir.glob("*_review_queue.json")):
        queue = read_json(queue_path)
        subject = str(queue.get("subject_code") or "")
        if not subject or subject not in subject_structures:
            continue
        official_positions = subject_structures[subject].get("exam_numbers", [])
        allowed_topics = {
            group["exam_number"]: set(str(topic).strip() for topic in group.get("topics", []) if str(topic).strip())
            for group in official_positions
            if isinstance(group, dict)
            and isinstance(group.get("exam_number"), int)
            and not isinstance(group.get("exam_number"), bool)
        }
        mappings = classification_subjects.get(subject, {})
        if not isinstance(mappings, dict):
            mappings = {}

        grouped: dict[int, list[str]] = defaultdict(list)
        unclassified = 0
        rejected_mapping = 0
        seen_qids: set[str] = set()
        for item in queue.get("items", []):
            if not isinstance(item, dict):
                continue
            qid = str(item.get("qid") or "").strip()
            if not qid or qid in seen_qids:
                continue
            seen_qids.add(qid)
            entry = mappings.get(qid)
            if not isinstance(entry, dict):
                unclassified += 1
                continue
            if not is_accepted_mapping(entry, allowed_topics):
                rejected_mapping += 1
                continue
            grouped[entry["exam_number"]].append(qid)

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
            "queue_items": len(queue.get("items", [])),
            "unique_qids": len(seen_qids),
            "unclassified_or_unapproved": unclassified,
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


def main() -> int:
    parser = argparse.ArgumentParser(description="Select up to N verified tasks per official EGE position.")
    parser.add_argument("--queues-dir", type=Path, required=True)
    parser.add_argument("--classifications", type=Path, required=True)
    parser.add_argument("--structure", type=Path, default=Path("data/bank/exam_structure_2027.json"))
    parser.add_argument("--limit-per-position", type=int, default=100)
    parser.add_argument("--output", type=Path, default=Path("fipi-position-quota.json"))
    args = parser.parse_args()
    if args.limit_per_position < 1:
        parser.error("--limit-per-position must be positive")
    report = build_quota_report(
        args.queues_dir,
        read_json(args.classifications),
        read_json(args.structure),
        args.limit_per_position,
    )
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
    print(json.dumps(totals, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
