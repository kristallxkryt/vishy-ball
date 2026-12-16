from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "validate_fipi_quality", ROOT / "scripts/validate_fipi_quality.py"
)
quality = importlib.util.module_from_spec(spec)
assert spec and spec.loader
spec.loader.exec_module(quality)


def valid_structure():
    return {
        "source_index": "https://fipi.ru/ege/demoversii-specifikacii-kodifikatory",
        "subjects": {
            subject: {
                "exam_numbers": [
                    {"exam_number": 1, "topics": ["1.1 Тема"]}
                ]
            }
            for subject in quality.EXPECTED_SUBJECTS
        },
    }


def test_structure_quality_gate_accepts_all_required_subjects():
    errors, warnings, summary = quality.validate_structure(valid_structure())
    assert errors == []
    assert warnings == []
    assert len(summary) == 16


def test_structure_quality_gate_rejects_duplicate_exam_positions():
    payload = valid_structure()
    payload["subjects"]["russian"]["exam_numbers"].append(
        {"exam_number": 1, "topics": ["Другая тема"]}
    )
    errors, _, _ = quality.validate_structure(payload)
    assert any("duplicate exam_number" in error for error in errors)


def test_classification_quality_gate_requires_provenance_and_exact_topic():
    structure = valid_structure()
    good = {
        "exam_number": 1,
        "topic": "1.1 Тема",
        "source_url": "https://fipi.ru/spec",
        "classification_method": "unique_official_kes_code_position",
        "validation_status": "auto_accepted_by_rule",
        "answer_key_verified": False,
        "task_semantic_validation": "not_performed",
    }
    bad = {**good, "topic": "Не та тема", "validation_status": "legacy"}
    errors, counts = quality.validate_classifications(
        {"subjects": {"russian": {"good": good, "bad": bad}}},
        structure,
    )
    assert counts["accepted_by_rule"] == 1
    assert any("missing or invalid provenance" in error for error in errors)
    assert any("topic does not belong" in error for error in errors)



def test_classification_quality_gate_accepts_canonical_position_title():
    structure = valid_structure()
    structure["subjects"]["russian"]["exam_numbers"][0]["title"] = "Официальное название позиции"
    entry = {
        "exam_number": 1,
        "topic": "Официальное название позиции",
        "source_url": "https://fipi.ru/spec",
        "classification_method": "unique_official_kes_code_position",
        "validation_status": "auto_accepted_by_rule",
        "answer_key_verified": False,
        "task_semantic_validation": "not_performed",
    }
    errors, counts = quality.validate_classifications(
        {"subjects": {"russian": {"Q1": entry}}},
        structure,
    )
    assert errors == []
    assert counts["accepted_by_rule"] == 1


def test_queue_quality_gate_detects_duplicate_qids(tmp_path):
    import json

    queue = {
        "subject_code": "russian",
        "items": [
            {"qid": "Q1", "guid": "G1", "kes": ["1.1"]},
            {"qid": "Q1", "guid": "G2", "kes": ["1.1"]},
        ],
    }
    (tmp_path / "russian_review_queue.json").write_text(
        json.dumps(queue), encoding="utf-8"
    )
    errors, warnings, summary = quality.validate_queues(tmp_path)
    assert any("malformed/duplicate" in error for error in errors)
    assert summary["items"] == 2



def test_suggestion_quality_gate_requires_human_confirmation_and_official_position():
    structure = valid_structure()
    payload = {
        "subjects": {},
        "suggestions": {
            "russian": {
                "Q1": {
                    "exception_reason": "ambiguous",
                    "review_priority": "strong_candidate",
                    "requires_human_confirmation": True,
                    "candidates": [{
                        "exam_number": 1,
                        "token_overlap_score": 0.7,
                        "matched_terms": ["орфография", "правописание"],
                        "evidence_source": "kes",
                    }],
                }
            }
        },
    }
    errors, count = quality.validate_suggestions(payload, structure)
    assert errors == []
    assert count == 1

    payload["suggestions"]["russian"]["Q1"]["requires_human_confirmation"] = False
    errors, _ = quality.validate_suggestions(payload, structure)
    assert any("require human confirmation" in error for error in errors)



def test_official_rubric_file_passes_quality_gate():
    import json

    payload = json.loads(
        (ROOT / "data/bank/fipi_rubrics_2027.json").read_text(encoding="utf-8")
    )
    structure = json.loads((ROOT / "data/bank/exam_structure_2027.json").read_text(encoding="utf-8"))
    errors, summary = quality.validate_rubrics(payload, structure)
    assert errors == []
    assert summary["rubrics"] == 7
    assert summary["criteria"] == 32


def test_rubric_quality_gate_rejects_bad_totals_and_auto_grading():
    payload = {
        "exam_year": 2027,
        "subjects": {
            "demo": {
                "1": {
                    "source_url": "https://fipi.ru/rubric",
                    "max_score": 2,
                    "criteria": [
                        {"id": "K1", "name": "Критерий", "description": "Описание", "max_score": 1}
                    ],
                    "ai_policy": {
                        "advisory_only": True,
                        "human_confirmation_required": False,
                        "auto_grade_allowed": True,
                    },
                }
            }
        }
    }
    errors, _ = quality.validate_rubrics(payload)
    assert any("do not sum" in error for error in errors)
    assert any("must remain advisory" in error for error in errors)



def test_rubric_quality_gate_rejects_position_missing_from_official_structure():
    payload = {
        "subjects": {
            "russian": {
                "99": {
                    "source_url": "https://fipi.ru/rubric",
                    "max_score": 1,
                    "criteria": [{"id": "K1", "name": "Критерий", "description": "Описание", "max_score": 1}],
                    "ai_policy": {
                        "advisory_only": True,
                        "human_confirmation_required": True,
                        "auto_grade_allowed": False,
                    },
                }
            }
        }
    }
    structure = valid_structure()
    errors, _ = quality.validate_rubrics(payload, structure)
    assert any("not in official exam structure" in error for error in errors)



def test_oral_qids_are_separate_and_all_queue_overlaps_are_accounted(tmp_path):
    import json

    queue = {
        "subject_code": "english",
        "items": [
            {"qid": "ORAL-1", "guid": "G1"},
            {"qid": "WRITTEN-1", "guid": "G2"},
        ],
    }
    (tmp_path / "english_review_queue.json").write_text(json.dumps(queue), encoding="utf-8")
    payload = {
        "subjects": {"english": {"WRITTEN-1": {}}},
        "suggestions": {},
        "oral_excluded": {
            "english": {
                "ORAL-1": {
                    "oral_task_number": 3,
                    "classification_status": "separate_oral_part",
                }
            }
        },
    }
    oral = {
        "subjects": {
            "english": {
                "ORAL-1": {"oral_task_number": 3, "topic": "Говорение"},
                "ORAL-2": {"oral_task_number": 2, "topic": "Диалог"},
            }
        }
    }
    errors, count = quality.validate_oral_exclusions(payload, oral, tmp_path)
    assert errors == []
    assert count == 1

    payload["subjects"]["english"]["ORAL-1"] = {}
    errors, _ = quality.validate_oral_exclusions(payload, oral, tmp_path)
    assert any("mixed into written" in error for error in errors)



def test_informatics_2027_task_27_uses_single_line_two_number_format():
    import json

    structure = json.loads(
        (ROOT / "data/bank/exam_structure_2027.json").read_text(encoding="utf-8")
    )
    task = next(
        item for item in structure["subjects"]["informatics"]["exam_numbers"]
        if item["exam_number"] == 27
    )
    answer_format = task["answer_format"]
    assert answer_format["kind"] == "two_numbers_one_line"
    assert answer_format["number_count"] == 2
    assert answer_format["line_count"] == 1
    assert answer_format["separator"] == "single_space"
    assert answer_format["source_url"].startswith("https://doc.fipi.ru/")



def test_structure_quality_gate_requires_official_informatics_2027_task_27_format():
    import json

    payload = json.loads(
        (ROOT / "data/bank/exam_structure_2027.json").read_text(encoding="utf-8")
    )
    errors, warnings, _ = quality.validate_structure(payload)
    assert errors == []
    assert warnings == []

    task = next(
        item for item in payload["subjects"]["informatics"]["exam_numbers"]
        if item["exam_number"] == 27
    )
    del task["answer_format"]
    errors, _, _ = quality.validate_structure(payload)
    assert any("informatics #27: missing or invalid" in error for error in errors)



def test_classification_quality_gate_accepts_official_literature_task_form():
    structure = valid_structure()
    structure["subjects"]["literature"]["exam_numbers"][0]["title"] = "Официальное название задания 11"
    entry = {
        "exam_number": 1,
        "topic": "Официальное название задания 11",
        "source_url": "https://doc.fipi.ru/ege/demoversii-specifikacii-kodifikatory/2027/li_11_2027.zip",
        "classification_method": "official_literature_specification_task_form",
        "validation_status": "auto_accepted_by_rule",
        "answer_key_verified": False,
        "task_semantic_validation": "not_performed",
    }
    errors, counts = quality.validate_classifications(
        {"subjects": {"literature": {"Q-LIT": entry}}},
        structure,
    )
    assert errors == []
    assert counts["accepted_by_rule"] == 1



def test_classification_quality_gate_accepts_official_basic_math_task_form():
    structure = valid_structure()
    structure["subjects"]["math-basic"]["exam_numbers"][0]["title"] = "Официальное название позиции"
    entry = {
        "exam_number": 1,
        "topic": "Официальное название позиции",
        "source_url": "https://doc.fipi.ru/ege/demoversii-specifikacii-kodifikatory/2027/ma_11_2027.zip",
        "classification_method": "official_math_basic_specification_task_form",
        "validation_status": "auto_accepted_by_rule",
        "answer_key_verified": False,
        "task_semantic_validation": "not_performed",
    }
    errors, counts = quality.validate_classifications(
        {"subjects": {"math-basic": {"Q-MATH": entry}}},
        structure,
    )
    assert errors == []
    assert counts["accepted_by_rule"] == 1



def test_classification_quality_gate_accepts_every_trusted_auto_method():
    structure = valid_structure()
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
    entries = {}
    for index, method in enumerate(methods):
        entries[f"Q{index}"] = {
            "exam_number": 1,
            "topic": "1.1 Тема",
            "source_url": "https://fipi.ru/ege/demoversii-specifikacii-kodifikatory",
            "classification_method": method,
            "validation_status": "auto_accepted_by_rule",
            "answer_key_verified": False,
            "task_semantic_validation": "not_performed",
        }
    entries["UNTRUSTED"] = {
        **entries["Q0"],
        "classification_method": "unreviewed_text_similarity",
    }
    errors, counts = quality.validate_classifications(
        {"subjects": {"russian": entries}},
        structure,
    )
    assert counts["accepted_by_rule"] == len(methods)
    assert sum("missing or invalid provenance" in error for error in errors) == 1
