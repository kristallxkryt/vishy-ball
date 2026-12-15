from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "select_fipi_position_quotas", ROOT / "scripts/select_fipi_position_quotas.py"
)
selector = importlib.util.module_from_spec(spec)
assert spec and spec.loader
spec.loader.exec_module(selector)


def test_selects_at_most_100_verified_tasks_per_position_and_never_uses_suggestions(tmp_path):
    queue_dir = tmp_path / "queues"
    queue_dir.mkdir()
    structure = {
        "subjects": {
            "demo": {
                "exam_numbers": [
                    {"exam_number": 1, "topics": ["topic-a"]},
                    {"exam_number": 2, "topics": ["topic-b"]},
                ]
            }
        }
    }
    items = []
    mappings = {}
    for index in range(105):
        qid = f"A{index:03d}"
        items.append({"qid": qid})
        mappings[qid] = {
            "exam_number": 1,
            "topic": "topic-a",
            "classification_method": "unique_official_kes_code_position",
            "validation_status": "auto_accepted_by_rule",
        }
    for index in range(2):
        qid = f"B{index}"
        items.append({"qid": qid})
        mappings[qid] = {
            "exam_number": 2,
            "topic": "topic-b",
            "review_status": "human_verified",
            "verified_by": "subject-expert",
        }
    items.extend([{"qid": "SUGGESTION"}, {"qid": "NO-MAP"}])
    mappings["SUGGESTION"] = {
        "exam_number": 1,
        "topic": "topic-a",
        "review_priority": "strong_candidate",
        "requires_human_confirmation": True,
    }
    (queue_dir / "demo_review_queue.json").write_text(
        __import__("json").dumps({"subject_code": "demo", "items": items}),
        encoding="utf-8",
    )

    report = selector.build_quota_report(
        queue_dir,
        {"subjects": {"demo": mappings}},
        structure,
        limit_per_position=100,
    )
    subject = report["subjects"]["demo"]
    assert subject["positions"]["1"]["available_verified"] == 105
    assert subject["positions"]["1"]["selected"] == 100
    assert subject["positions"]["1"]["over_quota"] == 5
    assert subject["positions"]["2"]["available_verified"] == 2
    assert subject["positions"]["2"]["selected"] == 2
    assert subject["positions"]["2"]["shortfall"] == 98
    assert subject["rejected_or_invalid_mappings"] == 1
    assert subject["unclassified_or_unapproved"] == 1
    assert len(report["selected_qids"]["demo"]["1"]) == 100
    assert "SUGGESTION" not in report["selected_qids"]["demo"]["1"]
    assert report["answer_keys_verified"] is False
    assert report["sqlite_modified"] is False


def test_quota_selector_rejects_topic_outside_official_position(tmp_path):
    queue_dir = tmp_path / "queues"
    queue_dir.mkdir()
    (queue_dir / "demo_review_queue.json").write_text(
        '{"subject_code":"demo","items":[{"qid":"Q1"}]}',
        encoding="utf-8",
    )
    report = selector.build_quota_report(
        queue_dir,
        {"subjects": {"demo": {"Q1": {
            "exam_number": 1,
            "topic": "not-official",
            "classification_method": "unique_official_kes_code_position",
            "validation_status": "auto_accepted_by_rule",
        }}}},
        {"subjects": {"demo": {"exam_numbers": [{"exam_number": 1, "topics": ["official"]}]}}},
    )
    assert report["subjects"]["demo"]["positions"]["1"]["available_verified"] == 0
    assert report["subjects"]["demo"]["rejected_or_invalid_mappings"] == 1
