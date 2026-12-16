import json
import sqlite3

import checking_routes


def test_manual_mock_exam_review_updates_attempt_totals(tmp_path, monkeypatch):
    db = tmp_path / "mock-review.db"
    with sqlite3.connect(db) as conn:
        conn.executescript("""
            CREATE TABLE task_attempts (
                id INTEGER PRIMARY KEY,
                user_id INTEGER NOT NULL,
                task_id INTEGER NOT NULL,
                submitted_answer TEXT NOT NULL,
                is_correct INTEGER,
                attempt_number INTEGER NOT NULL,
                created_at TEXT NOT NULL,
                status TEXT NOT NULL,
                score REAL,
                max_score REAL,
                review_comment TEXT,
                reviewed_at TEXT,
                reviewed_by TEXT,
                assignment_attempt_id INTEGER,
                mock_exam_attempt_id INTEGER
            );
            CREATE TABLE tasks (
                id INTEGER PRIMARY KEY,
                subject_code TEXT NOT NULL,
                topic TEXT NOT NULL,
                checking_config_json TEXT NOT NULL
            );
            CREATE TABLE mock_exam_attempts (
                id INTEGER PRIMARY KEY,
                score REAL,
                max_score REAL,
                pending_review_count INTEGER NOT NULL
            );
            CREATE TABLE mock_exam_attempt_tasks (
                attempt_id INTEGER NOT NULL,
                task_id INTEGER NOT NULL,
                result_json TEXT
            );
            INSERT INTO task_attempts VALUES (
                101, 7, 501, '"essay"', NULL, 1, '2026-12-16T10:00:00+00:00',
                'pending_review', NULL, 2, NULL, NULL, NULL, NULL, 55
            );
            INSERT INTO task_attempts VALUES (
                102, 7, 502, '"42"', 1, 1, '2026-12-16T10:00:00+00:00',
                'checked', 1, 1, NULL, NULL, NULL, NULL, 55
            );
            INSERT INTO tasks VALUES (
                501, 'math-profile', 'Параметры',
                '{"grading":{"mode":"manual","max_score":2}}'
            );
            INSERT INTO mock_exam_attempts VALUES (55, 1, 3, 1);
            INSERT INTO mock_exam_attempt_tasks VALUES (
                55, 501, '{"status":"pending_review","score":null,"max_score":2}'
            );
        """)

    monkeypatch.setattr(checking_routes, "update_progress", lambda *args, **kwargs: None)

    with sqlite3.connect(db) as conn:
        conn.row_factory = sqlite3.Row
        result = checking_routes.grade_attempt(
            conn,
            101,
            checking_routes.ReviewRequest(score=2, comment="Проверено"),
            "admin",
        )

        assert result["status"] == "reviewed"
        attempt = conn.execute(
            "SELECT score, max_score, pending_review_count FROM mock_exam_attempts WHERE id = 55"
        ).fetchone()
        assert tuple(attempt) == (3.0, 3.0, 0)

        task_result = json.loads(conn.execute(
            "SELECT result_json FROM mock_exam_attempt_tasks WHERE attempt_id = 55 AND task_id = 501"
        ).fetchone()["result_json"])
        assert task_result["status"] == "reviewed"
        assert task_result["score"] == 2.0
