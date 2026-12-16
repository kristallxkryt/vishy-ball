from pathlib import Path
import json
import os
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from main import app
import checking_routes
from auth_routes import create_session, get_connection, hash_password
from checking_routes import evaluate_answer
from tasks_routes import task_to_public
from scripts.seed_exam_bank import seed_exam_bank
import mock_exams_routes


DB_PATH = PROJECT_ROOT / "users.db"


def register_and_login(client: TestClient, role: str):
    suffix = uuid4().hex[:10]
    payload = {
        "username": f"{role}_{suffix}",
        "email": f"{role}_{suffix}@example.com",
        "password": "StrongPass123",
        "role": role if role in {"student", "teacher"} else "student",
    }

    registered = client.post("/api/auth/register", json=payload)
    assert registered.status_code == 201, registered.text

    if role == "teacher":
        with get_connection() as connection:
            connection.execute(
                "UPDATE auth_users SET role = 'teacher' WHERE id = ?",
                (registered.json()["user"]["id"],),
            )

    logged_in = client.post(
        "/api/auth/login",
        json={
            "login": payload["username"],
            "password": payload["password"],
        },
    )
    assert logged_in.status_code == 200, logged_in.text

    return {
        "id": registered.json()["user"]["id"],
        "username": payload["username"],
        "headers": {
            "Authorization": f"Bearer {logged_in.json()['access_token']}"
        },
    }


def test_teacher_class_assignment_lifecycle():
    with TestClient(app) as client:
        teacher = register_and_login(client, "teacher")
        student = register_and_login(client, "student")
        unstarted_student = register_and_login(client, "student")
        outsider = register_and_login(client, "student")
        other_teacher = register_and_login(client, "teacher")

        # Публичная регистрация не должна позволять назначить admin.
        forbidden_admin = client.post(
            "/api/auth/register",
            json={
                "username": f"admin_{uuid4().hex[:10]}",
                "email": f"admin_{uuid4().hex[:10]}@example.com",
                "password": "StrongPass123",
                "role": "admin",
            },
        )
        assert forbidden_admin.status_code == 422

        created_class = client.post(
            "/api/classes",
            headers=teacher["headers"],
            json={
                "name": "Тестовый класс",
                "subject_code": "russian",
                "description": "Интеграционный тест",
            },
        )
        assert created_class.status_code == 201, created_class.text
        class_id = created_class.json()["class"]["id"]

        # Учитель не может управлять чужим классом.
        foreign_class = client.get(
            f"/api/classes/{class_id}",
            headers=other_teacher["headers"],
        )
        assert foreign_class.status_code == 403

        first_invite = client.post(
            f"/api/classes/{class_id}/invite",
            headers=teacher["headers"],
        )
        assert first_invite.status_code == 201, first_invite.text
        first_token = first_invite.json()["invite_url"].rsplit("/", 1)[-1]

        # Новое приглашение отзывает предыдущее.
        second_invite = client.post(
            f"/api/classes/{class_id}/invite",
            headers=teacher["headers"],
        )
        assert second_invite.status_code == 201, second_invite.text
        assert second_invite.json()["valid_days"] == 7
        second_token = second_invite.json()["invite_url"].rsplit("/", 1)[-1]

        with sqlite3.connect(DB_PATH) as connection:
            stored_token_hash = connection.execute(
                """
                SELECT token_hash
                FROM class_invites
                WHERE class_id = ?
                  AND revoked_at IS NULL
                """,
                (class_id,),
            ).fetchone()[0]
        assert stored_token_hash != second_token
        assert len(stored_token_hash) == 64

        expired_link = client.post(
            "/api/classes/join",
            headers=outsider["headers"],
            json={"token": first_token},
        )
        assert expired_link.status_code == 404

        joined = client.post(
            "/api/classes/join",
            headers=student["headers"],
            json={"token": second_token},
        )
        assert joined.status_code == 200, joined.text

        left_class = client.delete(
            f"/api/classes/{class_id}/leave",
            headers=student["headers"],
        )
        assert left_class.status_code == 200, left_class.text

        rejoined = client.post(
            "/api/classes/join",
            headers=student["headers"],
            json={"token": second_token},
        )
        assert rejoined.status_code == 200, rejoined.text

        duplicate_join = client.post(
            "/api/classes/join",
            headers=student["headers"],
            json={"token": second_token},
        )
        assert duplicate_join.status_code == 409

        unstarted_join = client.post(
            "/api/classes/join",
            headers=unstarted_student["headers"],
            json={"token": second_token},
        )
        assert unstarted_join.status_code == 200, unstarted_join.text

        # Создаём одно реальное задание для варианта.
        with sqlite3.connect(DB_PATH) as connection:
            cursor = connection.execute(
                """
                INSERT INTO tasks (
                    subject_code,
                    topic,
                    question,
                    answer,
                    task_type,
                    checking_config_json,
                    exam_number
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    "russian",
                    "Интеграционная тема",
                    "Выбери правильный ответ: 2 + 2",
                    "4",
                    "text",
                    '{"grading":{"mode":"exact","max_score":1}}',
                    1,
                ),
            )
            task_id = cursor.lastrowid
            manual_cursor = connection.execute(
                """
                INSERT INTO tasks (
                    subject_code,
                    topic,
                    question,
                    answer,
                    task_type,
                    checking_config_json,
                    exam_number
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    "russian",
                    "Ручная проверка",
                    "Напиши развёрнутый ответ",
                    "",
                    "text",
                    '{"grading":{"mode":"manual","max_score":2}}',
                    1,
                ),
            )
            manual_task_id = manual_cursor.lastrowid
            partial_cursor = connection.execute(
                """
                INSERT INTO tasks (
                    subject_code,
                    topic,
                    question,
                    answer,
                    task_type,
                    checking_config_json,
                    exam_number
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    "russian",
                    "Частичные баллы",
                    "Выбери элементы",
                    "",
                    "text",
                    '{"grading":{"mode":"rules","max_score":2,"rules":[{"condition":{"type":"contains_all","value":["a"]},"score":1},{"condition":{"type":"contains_all","value":["a","b"]},"score":2}]}}',
                    1,
                ),
            )
            partial_task_id = partial_cursor.lastrowid

        created_variant = client.post(
            "/api/variants",
            headers=teacher["headers"],
            json={
                "class_id": class_id,
                "name": "Проверочный вариант",
                "task_ids": [task_id, partial_task_id, manual_task_id],
            },
        )
        assert created_variant.status_code == 201, created_variant.text
        variant_id = created_variant.json()["variant"]["id"]

        # Ученик не имеет доступа к учительскому каталогу вариантов.
        student_variants = client.get(
            "/api/variants",
            headers=student["headers"],
        )
        assert student_variants.status_code == 403

        assignment = client.post(
            "/api/assignments",
            headers=teacher["headers"],
            json={"variant_id": variant_id},
        )
        assert assignment.status_code == 201, assignment.text
        assignment_id = assignment.json()["assignment"]["id"]

        # Посторонний ученик не может открыть назначение.
        outsider_access = client.get(
            f"/api/assignments/{assignment_id}",
            headers=outsider["headers"],
        )
        assert outsider_access.status_code == 403

        started = client.post(
            f"/api/assignments/{assignment_id}/start",
            headers=student["headers"],
        )
        assert started.status_code == 200, started.text
        attempt_id = started.json()["attempt"]["id"]

        # Закрываем работу после старта: начатую попытку всё ещё можно продолжить.
        closed = client.post(
            f"/api/assignments/{assignment_id}/close",
            headers=teacher["headers"],
        )
        assert closed.status_code == 200, closed.text

        # Ученик без начатой попытки больше не может открыть работу.
        unopened_details = client.get(
            f"/api/assignments/{assignment_id}",
            headers=unstarted_student["headers"],
        )
        assert unopened_details.status_code == 409

        unopened_start = client.post(
            f"/api/assignments/{assignment_id}/start",
            headers=unstarted_student["headers"],
        )
        assert unopened_start.status_code == 409

        visible_assignments = client.get(
            "/api/assignments",
            headers=student["headers"],
        )
        assert visible_assignments.status_code == 200
        assert any(
            item["id"] == assignment_id
            for item in visible_assignments.json()["assignments"]
        )

        saved = client.put(
            f"/api/assignments/{assignment_id}/answers/{task_id}",
            headers=student["headers"],
            json={"answer": "4"},
        )
        assert saved.status_code == 200, saved.text

        partial_saved = client.put(
            f"/api/assignments/{assignment_id}/answers/{partial_task_id}",
            headers=student["headers"],
            json={"answer": ["a"]},
        )
        assert partial_saved.status_code == 200, partial_saved.text

        manual_saved = client.put(
            f"/api/assignments/{assignment_id}/answers/{manual_task_id}",
            headers=student["headers"],
            json={"answer": "Развёрнутый ответ для преподавателя."},
        )
        assert manual_saved.status_code == 200, manual_saved.text

        submitted = client.post(
            f"/api/assignments/{assignment_id}/submit",
            headers=student["headers"],
        )
        assert submitted.status_code == 200, submitted.text
        assert submitted.json()["status"] == "submitted"
        assert submitted.json()["grading"]["score"] == 2.0
        assert submitted.json()["grading"]["max_score"] == 5.0
        assert submitted.json()["grading"]["checked_count"] == 2
        assert submitted.json()["grading"]["pending_review_count"] == 1

        assigned_pending = client.get(
            "/api/checking/reviews/pending",
            headers=teacher["headers"],
        )
        assert assigned_pending.status_code == 200
        assigned_review = next(
            item for item in assigned_pending.json()["reviews"]
            if item["user_id"] == student["id"]
            and item["assignment_attempt_id"] == attempt_id
        )

        graded = client.post(
            f"/api/checking/reviews/{assigned_review['attempt_id']}/grade",
            headers=teacher["headers"],
            json={"score": 2, "comment": "Проверено по критериям."},
        )
        assert graded.status_code == 200, graded.text
        assert graded.json()["status"] == "reviewed"
        assert graded.json()["score"] == 2.0

        student_result = client.get(
            f"/api/assignments/{assignment_id}/my-result",
            headers=student["headers"],
        )
        assert student_result.status_code == 200, student_result.text
        assert student_result.json()["status"] == "reviewed"
        assert student_result.json()["pending_review_count"] == 0
        assert len(student_result.json()["tasks"]) == 3


        repeated_submit = client.post(
            f"/api/assignments/{assignment_id}/submit",
            headers=student["headers"],
        )
        assert repeated_submit.status_code == 409

        repeated_start = client.post(
            f"/api/assignments/{assignment_id}/start",
            headers=student["headers"],
        )
        assert repeated_start.status_code == 409

        teacher_results = client.get(
            f"/api/assignments/{assignment_id}/results",
            headers=teacher["headers"],
        )
        assert teacher_results.status_code == 200, teacher_results.text

        foreign_teacher_results = client.get(
            f"/api/assignments/{assignment_id}/results",
            headers=other_teacher["headers"],
        )
        assert foreign_teacher_results.status_code == 403

        result_students = teacher_results.json()["students"]
        result_student = next(
            item for item in result_students
            if item["student_id"] == student["id"]
        )
        assert result_student["attempt"]["id"] == attempt_id
        assert result_student["attempt"]["status"] == "reviewed"
        assert result_student["attempt"]["score"] == 4.0
        assert result_student["attempt"]["max_score"] == 5.0
        assert result_student["attempt"]["pending_review_count"] == 0

        with sqlite3.connect(DB_PATH) as connection:
            assigned_attempt_rows = connection.execute(
                """
                SELECT COUNT(*)
                FROM task_attempts
                WHERE assignment_attempt_id = ?
                """,
                (attempt_id,),
            ).fetchone()[0]
            progress_total = connection.execute(
                """
                SELECT COALESCE(SUM(total_answered), 0)
                FROM user_progress
                WHERE user_id = ?
                """,
                (student["id"],),
            ).fetchone()[0]

        assert assigned_attempt_rows == 3
        assert progress_total == 3

        # Самостоятельный развёрнутый ответ ожидает проверки,
        # но учитель не должен видеть его в своей очереди.
        independent = client.post(
            "/api/checking/answer",
            headers=student["headers"],
            json={
                "task_id": manual_task_id,
                "answer": "Это мой самостоятельный развёрнутый ответ.",
            },
        )
        assert independent.status_code == 200, independent.text
        assert independent.json()["status"] == "pending_review"

        with sqlite3.connect(DB_PATH) as connection:
            progress_totals = connection.execute(
                """
                SELECT
                    COALESCE(SUM(total_answered), 0),
                    COALESCE(SUM(total_score), 0),
                    COALESCE(SUM(max_score), 0)
                FROM user_progress
                WHERE user_id = ?
                """,
                (student["id"],),
            ).fetchone()

        # Ожидающая ручной проверки самостоятельная работа
        # пока не должна менять личную статистику.
        assert progress_totals == (3, 4.0, 5.0)

        private_review = client.get(
            f"/api/checking/reviews/{independent.json()['attempt_id']}",
            headers=teacher["headers"],
        )
        assert private_review.status_code == 403

        pending_reviews = client.get(
            "/api/checking/reviews/pending",
            headers=teacher["headers"],
        )
        assert pending_reviews.status_code == 200
        assert all(
            item["user_id"] != student["id"]
            for item in pending_reviews.json()["reviews"]
        )

        # Проверяем административную аналитику и разграничение доступа.
        admin_salt = os.urandom(16)
        with get_connection() as connection:
            admin_cursor = connection.execute(
                """
                INSERT INTO auth_users (
                    username,
                    email,
                    password_hash,
                    salt,
                    created_at,
                    role,
                    is_active
                )
                VALUES (?, ?, ?, ?, ?, 'admin', 1)
                """,
                (
                    f"admin_{uuid4().hex[:10]}",
                    f"admin_{uuid4().hex[:10]}@example.com",
                    hash_password("AdminStrongPass123", admin_salt),
                    admin_salt.hex(),
                    datetime.now(timezone.utc).isoformat(),
                ),
            )
            admin_id = admin_cursor.lastrowid

        admin_token = create_session(admin_id)
        admin_headers = {"Authorization": f"Bearer {admin_token}"}

        overview = client.get(
            "/api/admin/analytics/overview",
            headers=admin_headers,
        )
        assert overview.status_code == 200, overview.text
        assert overview.json()["users"]["teachers"] >= 2
        assert overview.json()["users"]["students"] >= 3
        assert overview.json()["users"]["admins"] == 1
        assert overview.json()["reviews"]["pending"] == 1

        # Проверяем рейтинг учеников и аналитику проблемных тем.
        student_analytics = client.get(
            "/api/admin/analytics/students",
            headers=admin_headers,
        )
        assert student_analytics.status_code == 200, student_analytics.text
        ranked_student = next(
            item for item in student_analytics.json()["students"]
            if item["user_id"] == student["id"]
        )
        assert ranked_student["total_attempts"] == 3
        assert ranked_student["total_score"] == 4.0
        assert ranked_student["max_score"] == 5.0
        assert ranked_student["pending_reviews"] == 1

        problem_topics = client.get(
            "/api/admin/analytics/problem-topics",
            headers=admin_headers,
        )
        assert problem_topics.status_code == 200, problem_topics.text
        assert any(
            item["topic"] == "Частичные баллы"
            and item["wrong_attempts"] == 1
            for item in problem_topics.json()["topics"]
        )

        forbidden_teacher_analytics = client.get(
            "/api/admin/analytics/overview",
            headers=teacher["headers"],
        )
        assert forbidden_teacher_analytics.status_code == 403

        admin_user_list = client.get(
            "/api/users",
            headers=admin_headers,
        )
        assert admin_user_list.status_code == 200

        forbidden_teacher_user_list = client.get(
            "/api/users",
            headers=teacher["headers"],
        )
        assert forbidden_teacher_user_list.status_code == 403

        removed_member = client.delete(
            f"/api/classes/{class_id}/members/{student['id']}",
            headers=teacher["headers"],
        )
        assert removed_member.status_code == 200, removed_member.text

        former_student_access = client.get(
            f"/api/assignments/{assignment_id}",
            headers=student["headers"],
        )
        assert former_student_access.status_code == 403

        historical_results = client.get(
            f"/api/assignments/{assignment_id}/results",
            headers=teacher["headers"],
        )
        assert historical_results.status_code == 200
        assert any(
            item["student_id"] == student["id"]
            for item in historical_results.json()["students"]
        )

        # Финальная проверка целостности SQLite после полного сценария.
        with get_connection() as connection:
            foreign_key_errors = connection.execute(
                "PRAGMA foreign_key_check"
            ).fetchall()
            tables = {
                row["name"]
                for row in connection.execute(
                    """
                    SELECT name
                    FROM sqlite_master
                    WHERE type = 'table'
                    """
                ).fetchall()
            }

        assert foreign_key_errors == []
        assert {
            "auth_users",
            "auth_sessions",
            "subjects",
            "tasks",
            "user_progress",
            "classes",
            "class_members",
            "class_invites",
            "variants",
            "variant_tasks",
            "class_assignments",
            "assignment_attempts",
            "assignment_answers",
            "task_attempts",
            "mock_exam_attempts",
            "mock_exam_attempt_tasks",
        }.issubset(tables)



def test_expired_session_is_rejected_and_removed():
    with TestClient(app) as client:
        student = register_and_login(client, "student")

        token = student["headers"]["Authorization"].split(" ", 1)[1]
        import hashlib

        token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
        expired_at = (
            datetime.now(timezone.utc) - timedelta(days=1)
        ).isoformat()

        with get_connection() as connection:
            connection.execute(
                """
                UPDATE auth_sessions
                SET expires_at = ?
                WHERE token_hash = ?
                """,
                (expired_at, token_hash),
            )

        rejected = client.get(
            "/api/auth/me",
            headers=student["headers"],
        )
        assert rejected.status_code == 401

        with get_connection() as connection:
            remaining = connection.execute(
                "SELECT 1 FROM auth_sessions WHERE token_hash = ?",
                (token_hash,),
            ).fetchone()

        assert remaining is None



@pytest.mark.parametrize(
    ("task_type", "config", "submitted", "expected_score", "max_score"),
    [
        (
            "text",
            {
                "grading": {"mode": "exact", "max_score": 2},
                "correct_answer": "Правильный ответ",
            },
            "  ПРАВИЛЬНЫЙ   ОТВЕТ ",
            2.0,
            2.0,
        ),
        (
            "single_choice",
            {
                "grading": {"mode": "exact", "max_score": 1},
                "correct_option_id": "option-b",
            },
            "option-b",
            1.0,
            1.0,
        ),
        (
            "multiple_choice",
            {
                "grading": {"mode": "exact", "max_score": 1},
                "correct_option_ids": ["option-a", "option-c"],
            },
            ["option-c", "option-a"],
            1.0,
            1.0,
        ),
        (
            "matching",
            {
                "grading": {"mode": "exact", "max_score": 2},
                "correct_pairs": {"left-1": "right-2", "left-2": "right-1"},
            },
            {"left-2": "right-1", "left-1": "right-2"},
            2.0,
            2.0,
        ),
        (
            "ordering",
            {
                "grading": {"mode": "exact", "max_score": 3},
                "correct_order": ["first", "second", "third"],
            },
            ["first", "second", "third"],
            3.0,
            3.0,
        ),
    ],
)
def test_exact_grading_for_supported_task_types(
    task_type,
    config,
    submitted,
    expected_score,
    max_score,
):
    task = {
        "task_type": task_type,
        "checking_config_json": json.dumps(config),
        "answer": "",
    }

    result = evaluate_answer(task, submitted)

    assert result == {
        "status": "checked",
        "is_correct": 1,
        "score": expected_score,
        "max_score": max_score,
    }


def test_multiple_choice_rejects_duplicate_option_ids():
    task = {
        "task_type": "multiple_choice",
        "checking_config_json": json.dumps({
            "grading": {"mode": "exact", "max_score": 1},
            "correct_option_ids": ["option-a", "option-b"],
        }),
        "answer": "",
    }

    with pytest.raises(HTTPException) as error:
        evaluate_answer(task, ["option-a", "option-a"])

    assert error.value.status_code == 422



def test_password_change_does_not_require_email():
    with TestClient(app) as client:
        account = register_and_login(client, "student")
        changed = client.post(
            "/api/auth/password-change",
            headers=account["headers"],
            json={
                "current_password": "StrongPass123",
                "new_password": "NewStrongPass456",
            },
        )
        assert changed.status_code == 200, changed.text

        old_session = client.get("/api/auth/me", headers=account["headers"])
        assert old_session.status_code == 401

        old_login = client.post(
            "/api/auth/login",
            json={"login": account["username"], "password": "StrongPass123"},
        )
        assert old_login.status_code == 401

        new_login = client.post(
            "/api/auth/login",
            json={"login": account["username"], "password": "NewStrongPass456"},
        )
        assert new_login.status_code == 200, new_login.text



def test_registration_does_not_require_email():
    with TestClient(app) as client:
        username = f"student_{uuid4().hex[:10]}"
        registered = client.post(
            "/api/auth/register",
            json={
                "username": username,
                "password": "StrongPass123",
                "role": "student",
            },
        )
        assert registered.status_code == 201, registered.text
        assert registered.json()["user"]["email"] is None

        logged_in = client.post(
            "/api/auth/login",
            json={"login": username, "password": "StrongPass123"},
        )
        assert logged_in.status_code == 200, logged_in.text



def test_authored_russian_bank_seed_is_repeatable_and_answers_are_private(tmp_path):
    database = tmp_path / "exam-bank-test.db"

    assert seed_exam_bank(database) == 6
    assert seed_exam_bank(database) == 6

    connection = sqlite3.connect(database)
    connection.row_factory = sqlite3.Row
    try:
        rows = connection.execute(
            """
            SELECT * FROM tasks
            WHERE subject_code = 'russian'
            ORDER BY exam_number, variant_label
            """
        ).fetchall()
        assert len(rows) == 6
        assert {row["exam_number"] for row in rows} == {1, 2, 3}

        for row in rows:
            public_task = task_to_public(row)
            assert "answer" not in public_task
            assert "checking_config" not in public_task

            config = json.loads(row["checking_config_json"])
            if row["task_type"] == "text":
                submitted = config.get("correct_answer", row["answer"])
            elif row["task_type"] == "single_choice":
                submitted = config["correct_option_id"]
            elif row["task_type"] == "multiple_choice":
                submitted = config["correct_option_ids"]
            else:
                raise AssertionError(f"Unexpected task type: {row['task_type']}")

            result = evaluate_answer(row, submitted)
            assert result["status"] == "checked"
            assert result["is_correct"] == 1
            assert result["score"] == result["max_score"] == 1.0
    finally:
        connection.close()


def test_mock_exam_presets_bank_mix_and_persisted_results(tmp_path, monkeypatch):
    structure = tmp_path / "exam_structure.json"
    structure.write_text(json.dumps({
        "subjects": {"russian": {"exam_numbers": [
            {"exam_number": 98, "answer_type": "short"},
            {"exam_number": 99, "answer_type": "short"},
        ]}}
    }), encoding="utf-8")
    monkeypatch.setattr(mock_exams_routes, "EXAM_STRUCTURE_PATH", structure)
    with TestClient(app) as client:
        student = register_and_login(client, "student")
        suffix = uuid4().hex[:8]
        topic = f"Пробник {suffix}"

        with get_connection() as connection:
            for number, label, answer in [
                (98, "Пробник А", "A"),
                (99, "Пробник А", "B"),
                (98, "Пробник Б", "C"),
                (99, "Пробник Б", "D"),
            ]:
                connection.execute(
                    """
                    INSERT INTO tasks (
                        subject_code, topic, question, answer, explanation, task_type,
                        checking_config_json, exam_number, variant_label, is_active
                    )
                    VALUES ('russian', ?, ?, ?, ?, 'text', '{}', ?, ?, 1)
                    """,
                    (topic, f"Условие {number} {label}", answer, f"Разбор {number} {label}", number, label),
                )

        catalog = client.get(
            "/api/mock-exams/russian",
            headers=student["headers"],
        )
        assert catalog.status_code == 200, catalog.text
        catalog_data = catalog.json()
        assert {item["variant_label"] for item in catalog_data["presets"]} >= {
            "Пробник А",
            "Пробник Б",
        }
        assert catalog_data["bank_is_complete"] is True
        assert all(item["is_complete"] for item in catalog_data["presets"])

        created = client.post(
            "/api/mock-exams/russian/generate",
            headers=student["headers"],
            json={"mode": "preset", "variant_label": "Пробник А"},
        )
        assert created.status_code == 201, created.text
        attempt = created.json()["attempt"]
        assert all("reference_answer" not in task for task in attempt["tasks"])
        assert [task["exam_number"] for task in attempt["tasks"]] == [98, 99]
        assert {task["variant_label"] for task in attempt["tasks"]} == {"Пробник А"}

        for task, answer in zip(attempt["tasks"], ["A", "B"]):
            saved = client.put(
                f"/api/mock-exams/attempts/{attempt['id']}/answers/{task['id']}",
                headers=student["headers"],
                json={"answer": answer},
            )
            assert saved.status_code == 200, saved.text

        submitted = client.post(
            f"/api/mock-exams/attempts/{attempt['id']}/submit",
            headers=student["headers"],
        )
        assert submitted.status_code == 200, submitted.text
        result = submitted.json()["attempt"]
        assert result["status"] == "submitted"
        assert result["answered_count"] == 2
        assert result["score"] == result["max_score"] == 2.0
        assert [task["reference_answer"] for task in result["tasks"]] == ["A", "B"]
        assert [task["explanation"] for task in result["tasks"]] == ["Разбор 98 Пробник А", "Разбор 99 Пробник А"]

        duplicate_submit = client.post(
            f"/api/mock-exams/attempts/{attempt['id']}/submit",
            headers=student["headers"],
        )
        assert duplicate_submit.status_code == 409

        history = client.get(
            "/api/mock-exams/russian",
            headers=student["headers"],
        )
        assert any(
            item["id"] == attempt["id"] and item["status"] == "submitted"
            for item in history.json()["history"]
        )

        locked_mix = client.post(
            "/api/mock-exams/russian/generate",
            headers=student["headers"],
            json={"mode": "bank_mix"},
        )
        assert locked_mix.status_code == 409, locked_mix.text
        assert locked_mix.json()["detail"]["remaining_presets"] == ["Пробник Б"]

        second_preset = client.post(
            "/api/mock-exams/russian/generate",
            headers=student["headers"],
            json={"mode": "preset", "variant_label": "Пробник Б"},
        )
        assert second_preset.status_code == 201, second_preset.text
        second_attempt = second_preset.json()["attempt"]
        for task, answer in zip(second_attempt["tasks"], ["C", "D"]):
            saved = client.put(
                f"/api/mock-exams/attempts/{second_attempt['id']}/answers/{task['id']}",
                headers=student["headers"],
                json={"answer": answer},
            )
            assert saved.status_code == 200, saved.text
        second_submit = client.post(
            f"/api/mock-exams/attempts/{second_attempt['id']}/submit",
            headers=student["headers"],
        )
        assert second_submit.status_code == 200, second_submit.text

        mixed = client.post(
            "/api/mock-exams/russian/generate",
            headers=student["headers"],
            json={"mode": "bank_mix"},
        )
        assert mixed.status_code == 201, mixed.text
        mixed_tasks = mixed.json()["attempt"]["tasks"]
        assert 98 in {task["exam_number"] for task in mixed_tasks}
        assert 99 in {task["exam_number"] for task in mixed_tasks}
        assert len({task["exam_number"] for task in mixed_tasks}) == len(mixed_tasks)
        assert mixed.json()["attempt"]["mode"] == "bank_mix"



def test_email_change_requires_password_and_rejects_duplicate():
    with TestClient(app) as client:
        user = register_and_login(client, "student")
        other = register_and_login(client, "student")
        new_email = f"updated_{uuid4().hex[:10]}@example.com"

        wrong_password = client.post(
            "/api/auth/email-change",
            headers=user["headers"],
            json={"email": new_email, "current_password": "WrongPass123"},
        )
        assert wrong_password.status_code == 400

        changed = client.post(
            "/api/auth/email-change",
            headers=user["headers"],
            json={"email": new_email, "current_password": "StrongPass123"},
        )
        assert changed.status_code == 200, changed.text
        assert changed.json()["email"] == new_email

        profile = client.get("/api/auth/me", headers=user["headers"])
        assert profile.status_code == 200
        assert profile.json()["email"] == new_email

        duplicate = client.post(
            "/api/auth/email-change",
            headers=other["headers"],
            json={"email": new_email, "current_password": "StrongPass123"},
        )
        assert duplicate.status_code == 409



def test_admin_can_reactivate_inactive_bank_task():
    with TestClient(app) as client:
        account = register_and_login(client, "student")
        with get_connection() as connection:
            connection.execute(
                "UPDATE auth_users SET role = 'admin' WHERE id = ?",
                (account["id"],),
            )
            cursor = connection.execute(
                """
                INSERT INTO tasks (
                    subject_code, topic, question, answer, is_active
                )
                VALUES ('russian', 'Тестовая тема', 'Тестовый вопрос', 'ответ', 0)
                """
            )
            task_id = cursor.lastrowid

        restored = client.patch(
            f"/api/admin/tasks/{task_id}",
            headers=account["headers"],
            json={"is_active": True},
        )
        assert restored.status_code == 200, restored.text
        assert restored.json()["task"]["is_active"] is True




def test_public_registration_can_create_teacher_but_not_admin():
    with TestClient(app) as client:
        username = f"self_teacher_{uuid4().hex[:10]}"
        registered = client.post(
            "/api/auth/register",
            json={
                "username": username,
                "email": f"{username}@example.com",
                "password": "StrongPass123",
                "role": "teacher",
            },
        )
        assert registered.status_code == 201, registered.text
        assert registered.json()["user"]["role"] == "teacher"

        admin_username = f"self_admin_{uuid4().hex[:10]}"
        forbidden = client.post(
            "/api/auth/register",
            json={
                "username": admin_username,
                "email": f"{admin_username}@example.com",
                "password": "StrongPass123",
                "role": "admin",
            },
        )
        assert forbidden.status_code == 422, forbidden.text

def test_admin_user_filters_and_role_change_revokes_sessions():
    with TestClient(app) as client:
        admin = register_and_login(client, "student")
        teacher = register_and_login(client, "teacher")
        student = register_and_login(client, "student")

        with get_connection() as connection:
            connection.execute(
                "UPDATE auth_users SET role = 'admin' WHERE id = ?",
                (admin["id"],),
            )

        teachers = client.get(
            f"/api/users?role=teacher&status=active&q={teacher['username']}",
            headers=admin["headers"],
        )
        assert teachers.status_code == 200, teachers.text
        teacher_rows = teachers.json()["users"]
        assert any(item["id"] == teacher["id"] for item in teacher_rows)
        assert all(item["role"] == "teacher" and item["is_active"] for item in teacher_rows)

        blocked = client.patch(
            f"/api/users/{student['id']}/status",
            headers=admin["headers"],
            json={"is_active": False},
        )
        assert blocked.status_code == 200, blocked.text

        blocked_rows = client.get(
            f"/api/users?status=blocked&q={student['username']}",
            headers=admin["headers"],
        )
        assert blocked_rows.status_code == 200, blocked_rows.text
        assert any(
            item["id"] == student["id"] and not item["is_active"]
            for item in blocked_rows.json()["users"]
        )

        changed_role = client.patch(
            f"/api/users/{teacher['id']}/role",
            headers=admin["headers"],
            json={"role": "student"},
        )
        assert changed_role.status_code == 200, changed_role.text
        assert changed_role.json()["revoked_sessions"] >= 1

        old_session = client.get("/api/auth/me", headers=teacher["headers"])
        assert old_session.status_code == 401

def test_practice_hint_then_solution_and_private_topic_statistics():
    with TestClient(app) as client:
        student = register_and_login(client, "student")
        other_student = register_and_login(client, "student")

        with sqlite3.connect(DB_PATH) as connection:
            cursor = connection.execute(
                """
                INSERT INTO tasks (
                    subject_code, topic, question, answer, task_type,
                    hint, explanation, checking_config_json, is_active
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1)
                """,
                (
                    "russian",
                    f"Тема статистики {uuid4().hex[:8]}",
                    "Сколько будет 6 × 7?",
                    "42",
                    "text",
                    "Подсказка: умножь 6 на 7.",
                    "Решение: 6 × 7 = 42.",
                    json.dumps({
                        "grading": {"mode": "exact", "max_score": 1},
                        "correct_answer": "42",
                    }, ensure_ascii=False),
                ),
            )
            task_id = cursor.lastrowid
            topic = connection.execute(
                "SELECT topic FROM tasks WHERE id = ?",
                (task_id,),
            ).fetchone()[0]

        first_wrong = client.post(
            "/api/checking/answer",
            headers=student["headers"],
            json={"task_id": task_id, "answer": "41"},
        )
        assert first_wrong.status_code == 200, first_wrong.text
        assert first_wrong.json()["status"] == "incorrect"
        assert first_wrong.json()["hint"] == "Подсказка: умножь 6 на 7."
        assert "explanation" not in first_wrong.json()

        second_wrong = client.post(
            "/api/checking/answer",
            headers=student["headers"],
            json={"task_id": task_id, "answer": "43"},
        )
        assert second_wrong.status_code == 200, second_wrong.text
        assert second_wrong.json()["status"] == "incorrect"
        assert second_wrong.json()["explanation"] == "Решение: 6 × 7 = 42."
        assert "hint" not in second_wrong.json()

        stats = client.get("/api/profile/stats", headers=student["headers"])
        assert stats.status_code == 200, stats.text
        assert stats.json()["total_answered"] == 2
        assert stats.json()["wrong_answers"] == 2
        assert stats.json()["accuracy_percent"] == 0

        topic_stats = client.get(
            "/api/profile/topic-stats?subject_code=russian",
            headers=student["headers"],
        )
        assert topic_stats.status_code == 200, topic_stats.text
        topic_row = next(item for item in topic_stats.json()["topics"] if item["topic"] == topic)
        assert topic_row["total_answered"] == 2
        assert topic_row["wrong_answers"] == 2

        recommendations = client.get(
            "/api/profile/recommendations?subject_code=russian",
            headers=student["headers"],
        )
        assert recommendations.status_code == 200, recommendations.text
        recommendation = next(
            item for item in recommendations.json()["recommendations"]
            if item["topic"] == topic
        )
        assert recommendation["status"] == "repeat_theory"
        assert recommendation["accuracy_percent"] == 0

        other_stats = client.get(
            "/api/profile/stats",
            headers=other_student["headers"],
        )
        assert other_stats.status_code == 200, other_stats.text
        assert other_stats.json()["total_answered"] == 0
        assert other_stats.json()["subjects"] == []




def test_mock_exam_blocks_incomplete_or_wrong_answer_format_bank(tmp_path, monkeypatch):
    structure = tmp_path / "exam_structure.json"
    structure.write_text(json.dumps({
        "subjects": {"russian": {"exam_numbers": [
            {"exam_number": 77, "answer_type": "matching"},
            {"exam_number": 78, "answer_type": "short"},
        ]}}
    }), encoding="utf-8")
    monkeypatch.setattr(mock_exams_routes, "EXAM_STRUCTURE_PATH", structure)

    with TestClient(app) as client:
        student = register_and_login(client, "student")
        with get_connection() as connection:
            connection.execute(
                """
                INSERT INTO tasks (
                    subject_code, topic, question, answer, task_type,
                    exam_number, variant_label, is_active
                )
                VALUES ('russian', 'Тестовая тема', 'Тестовое условие', 'ответ',
                        'text', 77, 'Неполный вариант', 1)
                """
            )

        catalog = client.get(
            "/api/mock-exams/russian",
            headers=student["headers"],
        )
        assert catalog.status_code == 200, catalog.text
        payload = catalog.json()
        assert payload["bank_is_complete"] is False
        assert payload["missing_numbers"] == [77, 78]
        preset = next(item for item in payload["presets"] if item["variant_label"] == "Неполный вариант")
        assert preset["is_complete"] is False
        assert preset["missing_numbers"] == [77, 78]

        generated = client.post(
            "/api/mock-exams/russian/generate",
            headers=student["headers"],
            json={"mode": "bank_mix"},
        )
        assert generated.status_code == 409, generated.text
        assert generated.json()["detail"]["missing_numbers"] == [77, 78]



def test_first_incorrect_answer_gets_hint_even_after_a_correct_attempt():
    with TestClient(app) as client:
        student = register_and_login(client, "student")
        with sqlite3.connect(DB_PATH) as connection:
            cursor = connection.execute(
                """
                INSERT INTO tasks (
                    subject_code, topic, question, answer, task_type,
                    hint, explanation, checking_config_json, is_active
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1)
                """,
                (
                    "russian", f"Тема первой ошибки {uuid4().hex[:8]}",
                    "Сколько будет 6 × 7?", "42", "text",
                    "Подсказка", "Решение", json.dumps({
                        "grading": {"mode": "exact", "max_score": 1},
                        "correct_answer": "42",
                    }),
                ),
            )
            task_id = cursor.lastrowid

        correct = client.post(
            "/api/checking/answer",
            headers=student["headers"],
            json={"task_id": task_id, "answer": "42"},
        )
        assert correct.status_code == 200
        assert correct.json()["status"] == "correct"

        first_wrong = client.post(
            "/api/checking/answer",
            headers=student["headers"],
            json={"task_id": task_id, "answer": "41"},
        )
        assert first_wrong.status_code == 200
        assert first_wrong.json()["hint"] == "Подсказка"
        assert "explanation" not in first_wrong.json()

        second_wrong = client.post(
            "/api/checking/answer",
            headers=student["headers"],
            json={"task_id": task_id, "answer": "43"},
        )
        assert second_wrong.status_code == 200
        assert second_wrong.json()["explanation"] == "Решение"
        assert "hint" not in second_wrong.json()


def test_pending_fipi_submission_does_not_consume_first_wrong_hint(monkeypatch):
    with TestClient(app) as client:
        student = register_and_login(client, "student")
        with sqlite3.connect(DB_PATH) as connection:
            cursor = connection.execute(
                """
                INSERT INTO tasks (
                    subject_code, topic, question, answer, task_type,
                    hint, explanation, checking_config_json, is_active
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1)
                """,
                (
                    "russian", f"Тема pending {uuid4().hex[:8]}",
                    "Введите ответ", "не используется", "text",
                    "Подсказка после первой ошибки", "Полное решение",
                    json.dumps({
                        "grading": {"mode": "fipi_remote", "max_score": 1},
                        "fipi_guid": "GUID",
                        "fipi_project": "PROJECT",
                    }),
                ),
            )
            task_id = cursor.lastrowid

        monkeypatch.setattr(checking_routes, "check_fipi_remote", lambda *_args: None)
        pending = client.post(
            "/api/checking/answer",
            headers=student["headers"],
            json={"task_id": task_id, "answer": "candidate"},
        )
        assert pending.status_code == 200
        assert pending.json()["status"] == "pending_review"

        monkeypatch.setattr(checking_routes, "check_fipi_remote", lambda *_args: False)
        first_wrong = client.post(
            "/api/checking/answer",
            headers=student["headers"],
            json={"task_id": task_id, "answer": "different-candidate"},
        )
        assert first_wrong.status_code == 200
        assert first_wrong.json()["status"] == "incorrect"
        assert first_wrong.json()["hint"] == "Подсказка после первой ошибки"
        assert "explanation" not in first_wrong.json()
