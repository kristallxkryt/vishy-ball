import pytest

from mock_exams_routes import (
    FEATURED_PRESET_LABEL,
    canonical_variant_label,
    featured_variant_labels,
    variant_label_aliases,
)


def test_profile_standard_and_extended_labels_are_one_logical_variant():
    assert canonical_variant_label("math-profile", "Авторский развёрнутый вариант 001") == FEATURED_PRESET_LABEL
    assert variant_label_aliases("math-profile", FEATURED_PRESET_LABEL) == [
        "Авторский вариант 001",
        "Авторский развёрнутый вариант 001",
    ]


def test_only_first_complete_release_preset_is_exposed():
    labels = [
        "Авторский вариант 001",
        "Авторский вариант 002",
        "Авторский вариант 003",
        "Авторский развёрнутый вариант 001",
        "Авторский развёрнутый вариант 002",
    ]
    assert featured_variant_labels("math-profile", labels) == [FEATURED_PRESET_LABEL]
    assert featured_variant_labels("informatics", labels) == [FEATURED_PRESET_LABEL]


def test_non_profile_subject_does_not_merge_extended_label():
    assert canonical_variant_label("informatics", "Авторский развёрнутый вариант 001") == "Авторский развёрнутый вариант 001"
    assert variant_label_aliases("informatics", FEATURED_PRESET_LABEL) == [FEATURED_PRESET_LABEL]


def test_empty_or_missing_first_preset_is_not_advertised():
    assert featured_variant_labels("math-basic", []) == []
    assert featured_variant_labels("math-basic", ["Авторский вариант 002"]) == []


def test_featured_authored_banks_cover_all_official_positions_and_formats():
    import json
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    structure = json.loads((root / "data/bank/exam_structure_2027.json").read_text(encoding="utf-8"))
    files = [
        "ege_2027_math_probability_seed.json",
        "ege_2027_math_profile_seed.json",
        "ege_2027_math_profile_extended_seed.json",
        "ege_2027_informatics_seed.json",
        "ege_2027_informatics_positions_01_09_seed.json",
        "ege_2027_informatics_positions_11_27_seed.json",
    ]
    tasks = []
    for filename in files:
        payload = json.loads((root / "data/bank" / filename).read_text(encoding="utf-8"))
        tasks.extend(payload["tasks"])

    expected_subjects = {"math-basic", "math-profile", "informatics"}
    for subject_code in expected_subjects:
        official = {
            item["exam_number"]: item["answer_type"]
            for item in structure["subjects"][subject_code]["exam_numbers"]
        }
        selected = [
            task for task in tasks
            if task["subject_code"] == subject_code
            and canonical_variant_label(subject_code, task["variant_label"]) == FEATURED_PRESET_LABEL
        ]
        by_number = {}
        for task in selected:
            by_number.setdefault(task["exam_number"], []).append(task)
        assert set(by_number) == set(official), f"Incomplete featured preset: {subject_code}"
        for number, answer_type in official.items():
            expected_task_type = "long_text" if answer_type == "extended" else "text"
            assert all(task["task_type"] == expected_task_type for task in by_number[number]), (
                subject_code, number, answer_type, {task["task_type"] for task in by_number[number]}
            )
        assert all(len(by_number[number]) >= 1 for number in official)