from __future__ import annotations

import csv
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "review_fipi_exceptions", ROOT / "scripts/review_fipi_exceptions.py"
)
review = importlib.util.module_from_spec(spec)
assert spec and spec.loader
spec.loader.exec_module(review)


def test_export_suggestions_includes_official_topics_for_fast_confirmation(tmp_path):
    payload = {
        "suggestions": {
            "russian": {
                "Q1": {
                    "exception_reason": "ambiguous",
                    "review_priority": "strong_candidate",
                    "fipi_guid": "GUID-123",
                    "parser_detected_exam_number": 4,
                    "kes_metadata": ["3.8.6 Знаки препинания", "3.8.7 Сложное предложение"],
                    "candidates": [{
                        "exam_number": 1,
                        "title": "Орфография",
                        "token_overlap_score": 0.8,
                        "matched_terms": ["орфография", "правописание"],
                    }],
                }
            }
        }
    }
    structure = {
        "subjects": {
            "russian": {
                "exam_numbers": [{"exam_number": 1, "topics": ["Правописание НЕ и НИ", "Слитное написание"]}]
            }
        }
    }
    path = tmp_path / "review.csv"
    assert review.export_suggestions(payload, path, structure) == 1
    with path.open(encoding="utf-8-sig", newline="") as stream:
        row = next(csv.DictReader(stream))
    assert row["candidate_1_official_topics"] == "Правописание НЕ и НИ | Слитное написание"
    assert row["review_priority"] == "strong_candidate"
    assert row["fipi_guid"] == "GUID-123"
    assert row["parser_detected_exam_number"] == "4"
    assert row["kes_metadata"] == "3.8.6 Знаки препинания | 3.8.7 Сложное предложение"
    assert row["candidate_1_evidence_source"] == "kes"


def test_import_human_decisions_requires_known_qid_and_exact_official_topic(tmp_path):
    payload = {
        "subjects": {},
        "suggestions": {"russian": {"Q1": {"candidates": []}}},
    }
    structure = {
        "subjects": {
            "russian": {
                "exam_numbers": [{"exam_number": 1, "topics": ["Правописание НЕ и НИ"]}]
            }
        }
    }
    path = tmp_path / "decisions.csv"
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=[
            "subject_code", "qid", "approved_exam_number", "approved_topic", "verified_by"
        ])
        writer.writeheader()
        writer.writerow({
            "subject_code": "russian", "qid": "Q1", "approved_exam_number": "1",
            "approved_topic": "Правописание НЕ и НИ", "verified_by": "teacher-review",
        })
        writer.writerow({
            "subject_code": "russian", "qid": "UNKNOWN", "approved_exam_number": "1",
            "approved_topic": "Правописание НЕ и НИ", "verified_by": "teacher-review",
        })
        writer.writerow({
            "subject_code": "russian", "qid": "Q1", "approved_exam_number": "1",
            "approved_topic": "Неверная тема", "verified_by": "teacher-review",
        })
    result = review.import_decisions(payload, path, structure)
    entry = result["subjects"]["russian"]["Q1"]
    assert entry["review_status"] == "human_verified"
    assert entry["verified_by"] == "teacher-review"
    assert result["statistics"]["human_verified_added"] == 1
    assert len(result["statistics"]["rejected_decisions"]) == 2
    assert result["sqlite_modified"] is False
