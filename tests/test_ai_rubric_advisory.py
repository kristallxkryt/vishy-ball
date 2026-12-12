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



def test_responses_api_request_uses_structured_json_schema(monkeypatch):
    captured = {}

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "output": [{
                    "type": "message",
                    "content": [{
                        "type": "output_text",
                        "text": json.dumps({
                            "criteria": [
                                {"criterion_id": "K1", "recommended_score": 1, "evidence": "Тезис", "rationale": "Есть тезис."},
                                {"criterion_id": "K2", "recommended_score": 1, "evidence": "", "rationale": "Норма соблюдена."},
                            ],
                            "overall_feedback": "Хорошо.",
                            "concerns": [],
                        }),
                    }],
                }],
            }

    def fake_post(url, **kwargs):
        captured["url"] = url
        captured.update(kwargs)
        return FakeResponse()

    monkeypatch.setattr(advisory.httpx, "post", fake_post)
    raw = advisory.call_model(
        "Задание",
        "Тезис есть.",
        criteria(),
        api_key="test-key",
        model="test-model",
    )
    assert raw["overall_feedback"] == "Хорошо."
    assert captured["url"] == advisory.API_URL
    assert captured["headers"]["Authorization"] == "Bearer test-key"
    assert captured["json"]["text"]["format"]["type"] == "json_schema"
    assert captured["json"]["text"]["format"]["strict"] is True



def test_official_rubric_dependency_forces_following_criteria_to_zero():
    payload = {
        "criteria": [
            {"criterion_id": "K1", "recommended_score": 0, "evidence": "", "rationale": "Позиция не сформулирована."},
            {"criterion_id": "K2", "recommended_score": 3, "evidence": "", "rationale": "Есть два примера."},
        ],
        "overall_feedback": "",
        "concerns": [],
    }
    result = advisory.validate_advisory(
        payload,
        [
            {"id": "K1", "name": "Позиция", "max_score": 1},
            {"id": "K2", "name": "Комментарий", "max_score": 3},
        ],
        "Ответ.",
        dependencies=[{"when": {"criterion_id": "K1", "equals": 0}, "force_zero": ["K2"]}],
    )
    assert [item["recommended_score"] for item in result["criteria"]] == [0, 0]
    assert result["rule_overrides"][0]["rule"] == "criterion_dependency"


def test_official_minimum_word_count_zeroes_all_russian_essay_criteria():
    payload = {
        "criteria": [
            {"criterion_id": "K1", "recommended_score": 1, "evidence": "", "rationale": "Есть позиция."},
            {"criterion_id": "K2", "recommended_score": 3, "evidence": "", "rationale": "Есть комментарий."},
        ],
        "overall_feedback": "",
        "concerns": [],
    }
    result = advisory.validate_advisory(
        payload,
        [
            {"id": "K1", "name": "Позиция", "max_score": 1},
            {"id": "K2", "name": "Комментарий", "max_score": 3},
        ],
        "слово " * 149,
        word_count_min=150,
    )
    assert result["recommended_total"] == 0
    assert result["rule_overrides"][0]["word_count"] == 149



def test_sum_dependency_zeroes_literature_language_criteria():
    rubric = [
        {"id": "K1", "name": "Тема", "max_score": 3},
        {"id": "K2", "name": "Текст", "max_score": 3},
        {"id": "K3", "name": "Факты", "max_score": 2},
        {"id": "K4", "name": "Термины", "max_score": 3},
        {"id": "K5", "name": "Композиция", "max_score": 3},
        {"id": "K6", "name": "Речь", "max_score": 3},
        {"id": "K7", "name": "Орфография", "max_score": 1},
        {"id": "K8", "name": "Пунктуация", "max_score": 1},
        {"id": "K9", "name": "Грамматика", "max_score": 1},
    ]
    score_map = {"K1": 1, "K2": 1, "K3": 0, "K4": 0, "K5": 2, "K6": 1, "K7": 1, "K8": 1, "K9": 1}
    payload = {
        "criteria": [
            {"criterion_id": item["id"], "recommended_score": score_map[item["id"]], "evidence": "", "rationale": "Проверка."}
            for item in rubric
        ],
        "overall_feedback": "",
        "concerns": [],
    }
    result = advisory.validate_advisory(
        payload,
        rubric,
        "Длинный ответ.",
        dependencies=[{
            "when": {"sum_criteria": ["K1","K2","K3","K4","K5","K6"], "lte": 6},
            "force_zero": ["K7","K8","K9"],
        }],
    )
    assert [item["recommended_score"] for item in result["criteria"][-3:]] == [0,0,0]
    assert result["rule_overrides"][0]["source"] == "sum"


def test_literature_word_count_minimum_is_enforced_at_199_words():
    payload = {
        "criteria": [
            {"criterion_id": "K1", "recommended_score": 3, "evidence": "", "rationale": "Есть три утверждения."},
        ],
        "overall_feedback": "",
        "concerns": [],
    }
    result = advisory.validate_advisory(
        payload,
        [{"id": "K1", "name": "Тема", "max_score": 3}],
        "слово " * 199,
        word_count_min=200,
    )
    assert result["recommended_total"] == 0
    assert result["rule_overrides"][0]["minimum"] == 200
