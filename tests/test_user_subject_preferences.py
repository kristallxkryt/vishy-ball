import sqlite3
from contextlib import contextmanager

import pytest
from fastapi import HTTPException

import profile_routes


def test_user_subject_preferences_are_persisted_and_validated(tmp_path, monkeypatch):
    db = tmp_path / "preferences.db"
    with sqlite3.connect(db) as conn:
        conn.executescript("""
            CREATE TABLE auth_users (id INTEGER PRIMARY KEY);
            CREATE TABLE subjects (
                subject_code TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                is_active INTEGER NOT NULL DEFAULT 1,
                sort_order INTEGER NOT NULL DEFAULT 0
            );
            INSERT INTO auth_users VALUES (5);
            INSERT INTO subjects VALUES ('russian', 'Русский язык', 1, 1);
            INSERT INTO subjects VALUES ('informatics', 'Информатика', 1, 2);
            INSERT INTO subjects VALUES ('physics', 'Физика', 0, 3);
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

    monkeypatch.setattr(profile_routes, "get_connection", connection)
    profile_routes.init_subject_preferences_table()
    user = {"id": 5, "role": "student"}

    initial = profile_routes.get_subject_preferences(user)
    assert initial["has_selection"] is False
    assert initial["selected_subjects"] == []
    assert [item["subject_code"] for item in initial["available_subjects"]] == [
        "russian", "informatics"
    ]

    saved = profile_routes.save_subject_preferences(
        profile_routes.SubjectPreferencesRequest(
            subject_codes=["informatics", "russian", "informatics"]
        ),
        user,
    )
    assert saved["selected_subjects"] == ["informatics", "russian"]

    refreshed = profile_routes.get_subject_preferences(user)
    assert refreshed["has_selection"] is True
    assert refreshed["selected_subjects"] == ["informatics", "russian"]

    with pytest.raises(HTTPException) as error:
        profile_routes.save_subject_preferences(
            profile_routes.SubjectPreferencesRequest(subject_codes=["physics"]),
            user,
        )
    assert error.value.status_code == 422


def test_mock_exam_history_is_private_to_current_user(tmp_path, monkeypatch):
    db = tmp_path / "mock-history.db"
    with sqlite3.connect(db) as conn:
        conn.executescript("""
            CREATE TABLE subjects (
                subject_code TEXT PRIMARY KEY,
                name TEXT NOT NULL
            );
            CREATE TABLE mock_exam_attempts (
                id INTEGER PRIMARY KEY,
                user_id INTEGER NOT NULL,
                subject_code TEXT NOT NULL,
                mode TEXT NOT NULL,
                variant_label TEXT,
                status TEXT NOT NULL,
                created_at TEXT NOT NULL,
                submitted_at TEXT,
                score REAL,
                max_score REAL,
                pending_review_count INTEGER NOT NULL DEFAULT 0
            );
            INSERT INTO subjects VALUES ('russian', 'Русский язык');
            INSERT INTO mock_exam_attempts VALUES
                (1, 5, 'russian', 'preset', 'Авторский вариант 001',
                 'submitted', '2026-12-16T10:00:00+00:00',
                 '2026-12-16T11:00:00+00:00', 24, 30, 2),
                (2, 8, 'russian', 'preset', 'Авторский вариант 001',
                 'submitted', '2026-12-16T10:00:00+00:00',
                 '2026-12-16T11:00:00+00:00', 28, 30, 0);
        """)

    @contextmanager
    def connection():
        conn = sqlite3.connect(db)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    monkeypatch.setattr(profile_routes, "get_connection", connection)
    result = profile_routes.get_mock_exam_history(30, {"id": 5})
    assert len(result["items"]) == 1
    assert result["items"][0]["id"] == 1
    assert result["items"][0]["subject_name"] == "Русский язык"
    assert result["items"][0]["pending_review_count"] == 2
