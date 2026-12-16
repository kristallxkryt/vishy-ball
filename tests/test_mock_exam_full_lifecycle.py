import json
import sqlite3
from contextlib import contextmanager

import pytest

import checking_routes
import mock_exams_routes


def test_mock_exam_full_review_lifecycle(tmp_path, monkeypatch):
    db = tmp_path / "mock-lifecycle.db"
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
            PRAGMA foreign_keys = ON;
            CREATE TABLE auth_users (
                id INTEGER PRIMARY KEY,
                username TEXT NOT NULL
            );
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
                review_comment TEXT,
                reviewed_at TEXT,
                reviewed_by TEXT,
                assignment_attempt_id INTEGER,
                mock_exam_attempt_id INTEGER
            );
            CREATE TABLE assignment_attempts (
                id INTEGER PRIMARY KEY,
                assignment_id INTEGER,
                student_id INTEGER
            );
            CREATE TABLE class_assignments (
                id INTEGER PRIMARY KEY,
                class_id INTEGER,
                teacher_id INTEGER
            );
            CREATE TABLE classes (
                id INTEGER PRIMARY KEY,
                name TEXT
            );
            INSERT INTO auth_users VALUES (7, 'demo_student');
            INSERT INTO subjects VALUES ('demo', 'Тестовый предмет', 1);
            INSERT INTO tasks VALUES
                (1, 'demo', 'Тема 1', 'Краткий ответ', 'easy', 'text', 1,
                 'Авторский вариант 001', '[]', '[]', '42', '',
                 'Решение краткого задания',
                 '{"grading":{"mode":"exact","max_score":1},"correct_answer":"42"}', 1),
                (2, 'demo', 'Тема 2', 'Развёрнутый ответ', 'medium', 'long_text', 2,
                 'Авторский вариант 001', '[]', '[]', 'Полное решение', '',
                 'Пояснение развёрнутого задания',
                 '{"grading":{"mode":"manual","max_score":2}}', 1);
        """)

    @contextmanager
    def connection():
        conn = sqlite3.connect(db)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    monkeypatch.setattr(mock_exams_routes, "get_connection", connection)
    monkeypatch.setattr(checking_routes, "get_connection", connection)
    monkeypatch.setattr(mock_exams_routes, "get_next_attempt_number", lambda *args: 1)
    monkeypatch.setattr(mock_exams_routes, "update_progress", lambda *args: None)
    monkeypatch.setattr(checking_routes, "update_progress", lambda *args, **kwargs: None)

    def fake_evaluate(task, answer):
        if task["task_type"] == "long_text":
            return {
                "status": "pending_review",
                "is_correct": None,
                "score": None,
                "max_score": 2.0,
            }
        return {
            "status": "checked",
            "is_correct": int(answer == "42"),
            "score": 1.0 if answer == "42" else 0.0,
            "max_score": 1.0,
        }

    monkeypatch.setattr(mock_exams_routes, "evaluate_answer", fake_evaluate)
    mock_exams_routes.init_mock_exam_tables()

    student = {"id": 7, "username": "demo_student", "role": "student"}
    admin = {"id": 1, "username": "admin", "role": "admin"}

    created = mock_exams_routes.generate_mock_exam(
        "demo",
        mock_exams_routes.GenerateMockExam(
            mode="preset",
            variant_label="Авторский вариант 001",
        ),
        student,
    )
    attempt_id = created["attempt"]["id"]
    tasks = created["attempt"]["tasks"]
    assert [task["exam_number"] for task in tasks] == [1, 2]
    assert all("reference_answer" not in task for task in tasks)

    # Answers are saved independently and remain private before submission.
    mock_exams_routes.save_mock_exam_answer(
        attempt_id, 1, mock_exams_routes.SaveMockAnswer(answer="42"), student
    )
    mock_exams_routes.save_mock_exam_answer(
        attempt_id, 2, mock_exams_routes.SaveMockAnswer(answer="Решение"), student
    )
    in_progress = mock_exams_routes.get_mock_exam_attempt(attempt_id, student)["attempt"]
    assert in_progress["status"] == "in_progress"
    assert all("reference_answer" not in task for task in in_progress["tasks"])

    submitted = mock_exams_routes.submit_mock_exam(attempt_id, student)["attempt"]
    assert submitted["status"] == "submitted"
    assert submitted["score"] == 1.0
    assert submitted["max_score"] == 3.0
    assert submitted["pending_review_count"] == 1

    # A submitted attempt is immutable and cannot be read by another student.
    with pytest.raises(Exception) as save_error:
        mock_exams_routes.save_mock_exam_answer(
            attempt_id, 1, mock_exams_routes.SaveMockAnswer(answer="99"), student
        )
    assert getattr(save_error.value, "status_code", None) == 409
    with pytest.raises(Exception) as foreign_error:
        mock_exams_routes.get_mock_exam_attempt(
            attempt_id, {"id": 8, "role": "student"}
        )
    assert getattr(foreign_error.value, "status_code", None) == 404

    pending = checking_routes.get_pending_reviews(
        limit=50, offset=0, current_user=admin
    )
    assert pending["total"] == 1
    review_id = pending["reviews"][0]["attempt_id"]
    review_details = checking_routes.get_review_details(review_id, admin)
    assert review_details["status"] == "pending_review"
    assert review_details["grading"]["max_score"] == 2.0

    reviewed = checking_routes.grade_review(
        review_id,
        checking_routes.ReviewRequest(score=2, comment="Проверено"),
        admin,
    )
    assert reviewed["status"] == "reviewed"
    assert reviewed["score"] == 2.0

    # Manual review is one-shot; a second grading request must not change scores.
    with pytest.raises(Exception) as duplicate_review:
        checking_routes.grade_review(
            review_id,
            checking_routes.ReviewRequest(score=1, comment="Повторная проверка"),
            admin,
        )
    assert getattr(duplicate_review.value, "status_code", None) == 409

    final_attempt = mock_exams_routes.get_mock_exam_attempt(attempt_id, student)["attempt"]
    assert final_attempt["status"] == "submitted"
    assert final_attempt["score"] == 3.0
    assert final_attempt["max_score"] == 3.0
    assert final_attempt["pending_review_count"] == 0

    # The subject catalog exposes this student's exam result in personal history.
    catalog = mock_exams_routes.get_mock_exam_catalog("demo", student)
    assert len(catalog["history"]) == 1
    history_item = catalog["history"][0]
    assert history_item["id"] == attempt_id
    assert history_item["status"] == "submitted"
    assert history_item["score"] == 3.0
    assert history_item["max_score"] == 3.0
    assert history_item["pending_review_count"] == 0

    extended_task = next(task for task in final_attempt["tasks"] if task["exam_number"] == 2)
    assert extended_task["result"]["status"] == "reviewed"
    assert extended_task["result"]["score"] == 2.0
    assert extended_task["reference_answer"] == "Полное решение"
    assert extended_task["explanation"] == "Пояснение развёрнутого задания"

    with connection() as conn:
        linked = conn.execute("""
            SELECT COUNT(*) AS n
            FROM task_attempts
            WHERE mock_exam_attempt_id = ?
        """, (attempt_id,)).fetchone()["n"]
        assert linked == 2
        stored = conn.execute("""
            SELECT score, max_score, pending_review_count
            FROM mock_exam_attempts WHERE id = ?
        """, (attempt_id,)).fetchone()
        assert tuple(stored) == (3.0, 3.0, 0)

    with pytest.raises(Exception) as error:
        mock_exams_routes.submit_mock_exam(attempt_id, student)
    assert getattr(error.value, "status_code", None) == 409
