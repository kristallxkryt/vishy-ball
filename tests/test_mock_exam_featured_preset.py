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
