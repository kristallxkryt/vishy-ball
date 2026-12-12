"""Conservative, deterministic auto-classification for FIPI review queues.

Only maps a task when an official KES fragment matches an official 2027
exam-structure topic (exact/contained match), optionally constrained by the
position explicitly parsed from FIPI metadata. Ambiguous cases are left out.
This script never generates or guesses answer keys and never writes to SQLite.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from collections import Counter
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
OFFICIAL_INDEX = "https://fipi.ru/ege/demoversii-specifikacii-kodifikatory"
TRUSTED_HOSTS = {"fipi.ru", "www.fipi.ru", "ege.fipi.ru", "doc.fipi.ru"}


def normalize(value: str) -> str:
    value = unicodedata.normalize("NFKC", str(value)).casefold().replace("ё", "е")
    return re.sub(r"[^a-zа-я0-9]+", " ", value).strip()


def load_json(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"{path}: expected a JSON object")
    return data


def official_topics(structure: dict, subject: str) -> dict[int, list[str]]:
    subject_data = structure.get("subjects", {}).get(subject, {})
    result: dict[int, list[str]] = {}
    for group in subject_data.get("exam_numbers", []):
        number = group.get("exam_number")
        if not isinstance(number, int) or isinstance(number, bool):
            continue
        topics = [str(x).strip() for x in group.get("topics", []) if str(x).strip()]
        if topics:
            result[number] = topics
    return result


def extract_kes_codes(values: list[str]) -> list[str]:
    codes: list[str] = []
    for value in values:
        for code in re.findall(r"(?<!\\d)(\\d+(?:\\.\\d+){1,3})(?![\\d.])", str(value)):
            if code not in codes:
                codes.append(code)
    return codes


def classify_item(item: dict, allowed: dict[int, list[str]]) -> tuple[dict | None, str]:
    kes_values = item.get("kes") or []
    if not isinstance(kes_values, list) or not any(str(x).strip() for x in kes_values):
        return None, "missing_kes"
    codes = extract_kes_codes(kes_values)
    if not codes:
        return None, "missing_kes_code"

    detected = item.get("parser_detected_exam_number")
    if detected is None:
        detected = item.get("exam_number")
    if detected is not None:
        if not isinstance(detected, int) or isinstance(detected, bool) or detected not in allowed:
            return None, "invalid_detected_exam_number"
        candidate_numbers = [detected]
    else:
        candidate_numbers = list(allowed)

    code_positions: dict[str, set[int]] = {}
    code_topics: dict[str, dict[int, str]] = {}
    for code in codes:
        positions: set[int] = set()
        topics_for_code: dict[int, str] = {}
        code_pattern = re.compile(rf"(?<!\\d){re.escape(code)}(?![\\d.])")
        for number in candidate_numbers:
            for topic in allowed[number]:
                if code_pattern.search(topic):
                    positions.add(number)
                    topics_for_code.setdefault(number, topic)
        code_positions[code] = positions
        code_topics[code] = topics_for_code

    if any(not positions for positions in code_positions.values()):
        return None, "kes_code_not_in_official_structure"
    if any(len(positions) > 1 for positions in code_positions.values()):
        return None, "ambiguous_kes_code_position"

    resolved_numbers = {next(iter(positions)) for positions in code_positions.values()}
    if len(resolved_numbers) != 1:
        return None, "kes_codes_point_to_different_positions"

    number = next(iter(resolved_numbers))
    topic = next((code_topics[code][number] for code in codes if number in code_topics[code]), "")
    if not topic:
        return None, "missing_official_topic_for_kes_code"

    return {
        "exam_number": number,
        "topic": topic,
        "source_url": OFFICIAL_INDEX,
        "classification_method": "unique_official_kes_code_position",
        "classification_evidence": "Every KES code occurs in exactly one matching official 2027 exam position",
        "kes_codes": codes,
        "requires_human_review": False,
        "validation_status": "auto_accepted_by_rule",
    }, "auto_classified"


def main() -> int:
    parser = argparse.ArgumentParser(description="Conservative FIPI KES auto-classifier (no DB writes).")
    parser.add_argument("--input-dir", required=True, help="Directory containing *_review_queue.json files")
    parser.add_argument("--structure", default=str(ROOT / "data/bank/exam_structure_2027.json"))
    parser.add_argument("--output", default=str(ROOT / "data/bank/fipi_auto_classifications.json"))
    args = parser.parse_args()

    structure = load_json(Path(args.structure))
    # Never carry forward legacy mappings: their semantic review provenance is unknown.
    # This output contains only classifications produced by this run.
    merged: dict[str, dict] = {}
    stats: dict[str, dict] = {}

    for queue_path in sorted(Path(args.input_dir).glob("*_review_queue.json")):
        queue = load_json(queue_path)
        subject = str(queue.get("subject_code") or "")
        allowed = official_topics(structure, subject)
        if not subject or not allowed:
            stats[queue_path.name] = {"status": "skipped_unknown_subject", "items": 0}
            continue
        target = merged.setdefault(subject, {})
        counts: Counter[str] = Counter()
        for item in queue.get("items", []):
            qid = str(item.get("qid", "")).strip()
            if not qid or qid in target:
                counts["already_classified"] += 1
                continue
            entry, status = classify_item(item, allowed)
            counts[status] += 1
            if entry:
                target[qid] = entry
        stats[subject] = {"queue": len(queue.get("items", [])), **dict(counts)}

    output = {
        "schema_version": 1,
        "source": OFFICIAL_INDEX,
        "status": "provisional_automated_classification",
        "policy": "Only KES codes that map uniquely to one official 2027 exam position are accepted by this deterministic rule; ambiguous, missing, or conflicting codes remain exceptions. This is not a probability score or a claim that the answer is verified. All other items are omitted for exception handling. Legacy mappings are never copied into this output because their review provenance is unknown.",
        "subjects": merged,
        "statistics": stats,
        "answer_keys_verified": False,
        "sqlite_modified": False,
    }
    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(output, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(out), "subjects": stats,
                      "total_mappings": sum(len(v) for v in merged.values())},
                     ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
