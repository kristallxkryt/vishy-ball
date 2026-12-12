from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "calibrate_ai_rubric", ROOT / "scripts/calibrate_ai_rubric.py"
)
calibration = importlib.util.module_from_spec(spec)
assert spec and spec.loader
spec.loader.exec_module(calibration)


def test_calibration_reports_error_metrics_without_approving_auto_grading():
    payload = {
        "split": "validation",
        "records": [
            {"criteria": [
                {"criterion_id": "K1", "human_score": 2, "ai_score": 2, "max_score": 3},
                {"criterion_id": "K2", "human_score": 1, "ai_score": 0, "max_score": 1},
            ]},
            {"criteria": [
                {"criterion_id": "K1", "human_score": 1, "ai_score": 2, "max_score": 3},
            ]},
        ],
    }
    result = calibration.calibrate(payload, min_samples=2)
    assert result["criteria"]["K1"]["samples"] == 2
    assert result["criteria"]["K1"]["mae"] == 0.5
    assert result["criteria"]["K1"]["sufficient_sample_size"] is True
    assert result["auto_grade_allowed"] is False
    assert result["human_confirmation_required"] is True


def test_calibration_requires_separate_validation_split():
    try:
        calibration.calibrate({"split": "training", "records": []})
    except ValueError as exc:
        assert "split='validation'" in str(exc)
    else:
        raise AssertionError("Training data must not be used as validation")
