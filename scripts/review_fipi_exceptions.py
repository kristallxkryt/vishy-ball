"""Export FIPI classification exceptions for quick human confirmation.

This script only reads/writes JSON and CSV files. It never changes SQLite.
"""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from urllib.parse import urlparse

OFFICIAL_INDEX = "https://fipi.ru/ege/demoversii-specifikacii-kodifikatory"
TRUSTED_HOSTS = {"fipi.ru", "www.fipi.ru", "ege.fipi.ru", "doc.fipi.ru"}


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def export_suggestions(payload: dict, output: Path, structure: dict) -> int:
    fields = [
        "subject_code", "qid", "exception_reason", "review_priority",
        "fipi_guid", "parser_detected_exam_number", "kes_metadata",
        "candidate_1_exam_number", "candidate_1_title", "candidate_1_official_topics", "candidate_1_evidence_source", "candidate_1_score", "candidate_1_terms",
        "candidate_2_exam_number", "candidate_2_title", "candidate_2_official_topics", "candidate_2_evidence_source", "candidate_2_score", "candidate_2_terms",
        "candidate_3_exam_number", "candidate_3_title", "candidate_3_official_topics", "candidate_3_evidence_source", "candidate_3_score", "candidate_3_terms",
        "approved_exam_number", "approved_topic", "verified_by",
    ]
    priority_order = {"strong_candidate": 0, "medium_candidate": 1, "low_signal": 2}
    rows = []
    for subject, entries in sorted(payload.get("suggestions", {}).items()):
        for qid, suggestion in entries.items():
            priority = suggestion.get("review_priority", "low_signal")
            candidates = suggestion.get("candidates", [])[:3]
            row = {
                "subject_code": subject,
                "qid": qid,
                "exception_reason": suggestion.get("exception_reason", ""),
                "review_priority": priority,
                "fipi_guid": suggestion.get("fipi_guid", ""),
                "parser_detected_exam_number": suggestion.get("parser_detected_exam_number", ""),
                "kes_metadata": " | ".join(str(value) for value in suggestion.get("kes_metadata", [])),
            }
            for index, candidate in enumerate(candidates, start=1):
                row[f"candidate_{index}_exam_number"] = candidate.get("exam_number", "")
                row[f"candidate_{index}_title"] = candidate.get("title", "")
                groups = structure.get("subjects", {}).get(subject, {}).get("exam_numbers", [])
                matching_group = next(
                    (group for group in groups if group.get("exam_number") == candidate.get("exam_number")),
                    {},
                )
                row[f"candidate_{index}_official_topics"] = " | ".join(matching_group.get("topics", []))
                row[f"candidate_{index}_evidence_source"] = candidate.get("evidence_source", "kes")
                row[f"candidate_{index}_score"] = candidate.get("token_overlap_score", "")
                row[f"candidate_{index}_terms"] = ", ".join(candidate.get("matched_terms", []))
            top_score = candidates[0].get("token_overlap_score", 0) if candidates else 0
            rows.append((priority_order.get(priority, 3), -float(top_score or 0), subject, qid, row))

    rows.sort(key=lambda item: item[:4])
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for _, _, _, _, row in rows:
            writer.writerow(row)
    return len(rows)


def import_decisions(payload: dict, decisions_csv: Path, structure: dict) -> dict:
    subjects = {
        subject: dict(entries)
        for subject, entries in payload.get("subjects", {}).items()
        if isinstance(entries, dict)
    }
    structure_subjects = structure.get("subjects", {})
    accepted = 0
    rejected = []
    with decisions_csv.open("r", encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        for line_number, row in enumerate(reader, start=2):
            exam_number_raw = str(row.get("approved_exam_number") or "").strip()
            topic = str(row.get("approved_topic") or "").strip()
            verified_by = str(row.get("verified_by") or "").strip()
            subject = str(row.get("subject_code") or "").strip()
            qid = str(row.get("qid") or "").strip()
            if not (exam_number_raw and topic and verified_by and subject and qid):
                continue
            if qid not in payload.get("suggestions", {}).get(subject, {}):
                rejected.append({"line": line_number, "reason": "qid_not_in_exception_queue"})
                continue
            try:
                exam_number = int(exam_number_raw)
            except ValueError:
                rejected.append({"line": line_number, "reason": "invalid_exam_number"})
                continue
            source = urlparse(OFFICIAL_INDEX)
            if source.scheme != "https" or source.hostname not in TRUSTED_HOSTS:
                rejected.append({"line": line_number, "reason": "invalid_official_source"})
                continue
            groups = structure_subjects.get(subject, {}).get("exam_numbers", [])
            allowed_topics = {
                group.get("exam_number"): set(group.get("topics", []))
                for group in groups if isinstance(group, dict)
            }
            if exam_number not in allowed_topics or topic not in allowed_topics[exam_number]:
                rejected.append({"line": line_number, "reason": "topic_not_in_official_position"})
                continue
            entries = subjects.setdefault(subject, {})
            if qid in entries:
                rejected.append({"line": line_number, "reason": "qid_already_classified"})
                continue
            entries[qid] = {
                "exam_number": exam_number,
                "topic": topic,
                "source_url": OFFICIAL_INDEX,
                "classification_method": "human_verified",
                "validation_status": "human_verified",
                "review_status": "human_verified",
                "verified_by": verified_by,
                "answer_key_verified": False,
                "task_semantic_validation": "human_confirmed",
            }
            accepted += 1
    return {
        "schema_version": 1,
        "source": OFFICIAL_INDEX,
        "status": "combined_auto_and_human_verified_classifications",
        "subjects": subjects,
        "statistics": {
            "auto_classified": sum(len(entries) for entries in payload.get("subjects", {}).values() if isinstance(entries, dict)),
            "human_verified_added": accepted,
            "rejected_decisions": rejected,
        },
        "answer_keys_verified": False,
        "sqlite_modified": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Export or import human decisions for FIPI classification exceptions.")
    parser.add_argument("--input", type=Path, required=True, help="fipi_auto_classifications.json")
    parser.add_argument("--structure", type=Path, default=Path("data/bank/exam_structure_2027.json"))
    parser.add_argument("--export-csv", type=Path)
    parser.add_argument("--decisions-csv", type=Path)
    parser.add_argument("--output", type=Path, default=Path("data/bank/fipi_classifications_final.json"))
    args = parser.parse_args()
    payload = read_json(args.input)
    if args.export_csv:
        count = export_suggestions(payload, args.export_csv, read_json(args.structure))
        print(json.dumps({"exported_suggestions": count, "output": str(args.export_csv)}, ensure_ascii=False))
    if args.decisions_csv:
        result = import_decisions(payload, args.decisions_csv, read_json(args.structure))
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(result["statistics"], ensure_ascii=False, indent=2))
    if not args.export_csv and not args.decisions_csv:
        parser.error("Specify --export-csv and/or --decisions-csv")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
