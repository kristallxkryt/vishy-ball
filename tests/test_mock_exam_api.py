import json
import sqlite3
from contextlib import contextmanager

import mock_exams_routes


def test_mock_exam_generation_submission_persists_task_attempt_links(tmp_path, monkeypatch):
    db = tmp_path / "mock-api.db"
    structure = tmp_path / "structure.json"
    structure.write_text(json.dumps({
        "subjects": {
            "demo": {
                "exam_numbers": [
                    {"exam_number": 1, "answer_type": "short"},
                    {"exam_number": 2, "answer_type": "extended"},
                ]
            }
        }
    }), encoding="utf-8")
    monkeypatch.setattr(mock_exams_routes, "EXAM_STRUCTURE_PATH", structure)

    with sqlite3.connect(db) as conn:
        conn.executescript("""
            CREATE TABLE subjects (
                subject_code TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                is_active INTEGER NOT NULL DEFAULT 1
            );
            CREATE TABLE tasks (
                id INTEGER PRIMARY KEY,
                subject_code TEXT NOT NULL,
                topic TEXT NOT NULL,
                question TEXT NOT NULL,
                difficulty TEXT,
                task_type TEXT NOT NULL,
                exam_number INTEGER NOT NULL,
                variant_label TEXT,
                options_json TEXT,
                media_json TEXT,
                answer TEXT,
                hint TEXT,
                explanation TEXT,
                checking_config_json TEXT,
                is_active INTEGER NOT NULL DEFAULT 1
            );
            CREATE TABLE task_attempts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                task_id INTEGER NOT NULL,
                submitted_answer TEXT NOT NULL,
                is_correct INTEGER,
                attempt_number INTEGER NOT NULL,
                created_at TEXT NOT NULL,
                status TEXT NOT NULL,
                score REAL,
                max_score REAL,
                assignment_attempt_id INTEGER,
                mock_exam_attempt_id INTEGER
            );
            INSERT INTO subjects VALUES ('demo', 'Тестовый предмет', 1);
            INSERT INTO tasks VALUES
                (1, 'demo', 'Тема 1', 'Краткий ответ', 'easy', 'text', 1,
                 'Авторский вариант 001', '[]', '[]', '42', '', 'Решение',
                 '{"grading":{"mode":"exact","max_score":1}}', 1),
                (2, 'demo', 'Тема 2', 'Развёрнутый ответ', 'medium', 'long_text', 2,
                 'Авторский вариант 001', '[]', '[]', 'Решение', '', 'Пояснение',
                 '{"grading":{"mode":"manual","max_score":2}}', 1);
        """)

    @contextmanager
    def connection():
        conn = sqlite3.connect(db)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    monkeypatch.setattr(mock_exams_routes, "get_connection", connection)
    monkeypatch.setattr(mock_exams_routes, "get_next_attempt_number", lambda *args: 1)
    monkeypatch.setattr(mock_exams_routes, "update_progress", lambda *args: None)

    def fake_evaluate(task, answer):
        if task["task_type"] == "long_text":
            return {
                "status": "pending_review", "is_correct": None,
                "score": None, "max_score": 2.0,
            }
        return {
            "status": "checked", "is_correct": 1,
            "score": 1.0, "max_score": 1.0,
        }

    monkeypatch.setattr(mock_exams_routes, "evaluate_answer", fake_evaluate)
    mock_exams_routes.init_mock_exam_tables()

    student = {"id": 7, "role": "student"}
    created = mock_exams_routes.generate_mock_exam(
        "demo",
        mock_exams_routes.GenerateMockExam(
            mode="preset", variant_label="Авторский вариант 001"
        ),
        student,
    )
    attempt = created["attempt"]
    assert [task["exam_number"] for task in attempt["tasks"]] == [1, 2]

    for task in attempt["tasks"]:
        mock_exams_routes.save_mock_exam_answer(
            attempt["id"], task["id"],
            mock_exams_routes.SaveMockAnswer(answer="ответ"),
            student,
        )

    submitted = mock_exams_routes.submit_mock_exam(attempt["id"], student)
    final_attempt = submitted["attempt"]
    assert final_attempt["status"] == "submitted"
    assert final_attempt["pending_review_count"] == 1

    with connection() as conn:
        rows = conn.execute(
            "SELECT task_id, mock_exam_attempt_id, status FROM task_attempts ORDER BY task_id"
        ).fetchall()
        assert [(row["task_id"], row["mock_exam_attempt_id"]) for row in rows] == [
            (1, attempt["id"]), (2, attempt["id"])
        ]
        assert rows[1]["status"] == "pending_review"
