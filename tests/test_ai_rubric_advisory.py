from __future__ import annotations

import importlib.util
import json
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "ai_rubric_advisory", ROOT / "scripts/ai_rubric_advisory.py"
)
advisory = importlib.util.module_from_spec(spec)
assert spec and spec.loader
spec.loader.exec_module(advisory)


def criteria():
    return [
        {
            "id": "K1",
            "name": "Аргументация",
            "description": "Есть тезис и аргументы.",
            "max_score": 2,
        },
        {
            "id": "K2",
            "name": "Речевые нормы",
            "description": "Соблюдены речевые нормы.",
            "max_score": 1,
        },
    ]


def test_advisory_validates_criterion_ids_scores_and_exact_evidence():
    result = advisory.validate_advisory(
        {
            "criteria": [
                {"criterion_id": "K1", "recommended_score": 1, "evidence": "Мой тезис", "rationale": "Тезис есть, аргументация неполная."},
                {"criterion_id": "K2", "recommended_score": 1, "evidence": "", "rationale": "Явных речевых ошибок не найдено."},
            ],
            "overall_feedback": "Нужна более точная аргументация.",
            "concerns": [],
        },
        criteria(),
        "Мой тезис состоит в следующем.",
    )
    assert result["status"] == "provisional_ai_advisory"
    assert result["human_confirmation_required"] is True
    assert result["recommended_total"] == 2
    assert result["max_score"] == 3


def test_advisory_rejects_fabricated_evidence():
    payload = {
        "criteria": [
            {"criterion_id": "K1", "recommended_score": 1, "evidence": "этого нет в ответе", "rationale": "Причина."},
            {"criterion_id": "K2", "recommended_score": 1, "evidence": "", "rationale": "Причина."},
        ],
        "overall_feedback": "",
        "concerns": [],
    }
    try:
        advisory.validate_advisory(payload, criteria(), "Только исходный текст.")
    except ValueError as exc:
        assert "exact excerpt" in str(exc)
    else:
        raise AssertionError("Fabricated evidence must be rejected")


def test_advisory_rejects_missing_or_duplicate_criteria():
    payload = {
        "criteria": [
            {"criterion_id": "K1", "recommended_score": 1, "evidence": "", "rationale": "Причина."},
            {"criterion_id": "K1", "recommended_score": 1, "evidence": "", "rationale": "Дубликат."},
        ],
        "overall_feedback": "",
        "concerns": [],
    }
    try:
        advisory.validate_advisory(payload, criteria(), "Ответ.")
    except ValueError as exc:
        assert "Unknown or duplicate" in str(exc)
    else:
        raise AssertionError("Duplicate criterion must be rejected")


def test_dry_run_lists_candidates_without_modifying_database(tmp_path):
    db = tmp_path / "advisory.db"
    with sqlite3.connect(db) as conn:
        conn.executescript("""
            CREATE TABLE tasks (
                id INTEGER PRIMARY KEY,
                question TEXT,
                task_type TEXT,
                checking_config_json TEXT
            );
            CREATE TABLE task_attempts (
                id INTEGER PRIMARY KEY,
                task_id INTEGER,
                submitted_answer TEXT,
                status TEXT,
                created_at TEXT
            );
        """)
        conn.execute(
            "INSERT INTO tasks VALUES (1, ?, 'long_text', ?)",
            ("Напишите ответ.", json.dumps({"grading": {"mode": "manual", "criteria": [
                {"id": "K1", "name": "Тезис", "description": "Есть тезис.", "max_score": 1}
            ]}})),
        )
        conn.execute(
            "INSERT INTO task_attempts VALUES (1, 1, 'Мой ответ.', 'pending_review', '2026-12-12')"
        )
    output = tmp_path / "advisory.json"
    result = advisory.run_advisory(db, output, send_to_api=False)
    assert result["candidate_count"] == 1
    assert result["sqlite_modified"] is False
    saved = json.loads(output.read_text(encoding="utf-8"))
    assert saved["results"][0]["status"] == "not_sent"
    with sqlite3.connect(db) as conn:
        status = conn.execute("SELECT status FROM task_attempts WHERE id=1").fetchone()[0]
    assert status == "pending_review"
