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


def test_selects_at_most_100_verified_tasks_per_position_and_never_uses_suggestions():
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
    mappings = {}
    for index in range(105):
        qid = f"A{index:03d}"
        mappings[qid] = {
            "exam_number": 1,
            "topic": "topic-a",
            "classification_method": "unique_official_kes_code_position",
            "validation_status": "auto_accepted_by_rule",
        }
    for index in range(2):
        qid = f"B{index}"
        mappings[qid] = {
            "exam_number": 2,
            "topic": "topic-b",
            "review_status": "human_verified",
            "verified_by": "subject-expert",
        }
    mappings["BAD"] = {
        "exam_number": 1,
        "topic": "not-official",
        "classification_method": "unique_official_kes_code_position",
        "validation_status": "auto_accepted_by_rule",
    }
    classifications = {
        "subjects": {"demo": mappings},
        "statistics": {"demo": {"queue": 110, "oral_excluded": 0}},
        "suggestions": {"demo": {"SUGGESTION": {"requires_human_confirmation": True}}},
    }

    report = selector.build_quota_report(
        classifications,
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
    assert subject["review_suggestions_not_selected"] == 1
    assert subject["unclassified_without_suggestion"] == 1
    assert len(report["selected_qids"]["demo"]["1"]) == 100
    assert "BAD" not in report["selected_qids"]["demo"]["1"]
    assert "SUGGESTION" not in report["selected_qids"]["demo"]["1"]
    assert report["answer_keys_verified"] is False
    assert report["sqlite_modified"] is False


def test_quota_selector_rejects_topic_outside_official_position():
    report = selector.build_quota_report(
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


def test_quota_selector_accepts_official_position_title_as_canonical_topic():
    report = selector.build_quota_report(
        {"subjects": {"demo": {"Q1": {
            "exam_number": 1,
            "topic": "Official title",
            "classification_method": "unique_official_kes_code_position",
            "validation_status": "auto_accepted_by_rule",
        }}}},
        {"subjects": {"demo": {"exam_numbers": [{
            "exam_number": 1,
            "title": "Official title",
            "topics": ["subtopic"],
        }]}}},
    )
    position = report["subjects"]["demo"]["positions"]["1"]
    assert position["available_verified"] == 1
    assert report["selected_qids"]["demo"]["1"] == ["Q1"]



def test_completion_errors_reports_every_missing_subject_and_position():
    structure = {
        "subjects": {
            "demo": {
                "exam_numbers": [
                    {"exam_number": 1, "title": "one", "topics": ["a"]},
                    {"exam_number": 2, "title": "two", "topics": ["b"]},
                ]
            },
            "missing": {
                "exam_numbers": [{"exam_number": 1, "title": "one", "topics": ["a"]}]
            },
        }
    }
    report = selector.build_quota_report(
        {
            "subjects": {
                "demo": {
                    "Q1": {
                        "exam_number": 1,
                        "topic": "one",
                        "classification_method": "unique_official_kes_code_position",
                        "validation_status": "auto_accepted_by_rule",
                    }
                }
            }
        },
        structure,
    )
    errors = selector.completion_errors(report, structure)
    assert any("demo task 1: 1/100" in error for error in errors)
    assert any("demo task 2: 0/100" in error for error in errors)
    assert any("missing: no classification inventory" in error for error in errors)


def test_completion_errors_is_empty_only_when_every_position_has_100():
    structure = {
        "subjects": {
            "demo": {
                "exam_numbers": [{"exam_number": 1, "title": "one", "topics": ["a"]}]
            }
        }
    }
    mappings = {
        f"Q{index:03d}": {
            "exam_number": 1,
            "topic": "one",
            "classification_method": "unique_official_kes_code_position",
            "validation_status": "auto_accepted_by_rule",
        }
        for index in range(100)
    }
    report = selector.build_quota_report(
        {"subjects": {"demo": mappings}},
        structure,
    )
    assert selector.completion_errors(report, structure) == []



def test_quota_selector_accepts_all_importer_approved_official_task_form_methods():
    methods = [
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
    ]
    mappings = {
        f"Q{index}": {
            "exam_number": 1,
            "topic": "official title",
            "classification_method": method,
            "validation_status": "auto_accepted_by_rule",
        }
        for index, method in enumerate(methods)
    }
    mappings["UNTRUSTED"] = {
        "exam_number": 1,
        "topic": "official title",
        "classification_method": "unreviewed_text_similarity",
        "validation_status": "auto_accepted_by_rule",
    }
    report = selector.build_quota_report(
        {"subjects": {"demo": mappings}},
        {"subjects": {"demo": {"exam_numbers": [{
            "exam_number": 1,
            "title": "official title",
            "topics": ["subtopic"],
        }]}}},
        limit_per_position=100,
    )
    position = report["subjects"]["demo"]["positions"]["1"]
    assert position["available_verified"] == len(methods)
    assert position["selected"] == len(methods)
    assert position["rejected_or_invalid_mappings"] == 1
    assert "UNTRUSTED" not in report["selected_qids"]["demo"]["1"]
