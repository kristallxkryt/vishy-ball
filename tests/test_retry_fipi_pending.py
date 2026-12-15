from __future__ import annotations

import importlib.util
import json
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "retry_fipi_pending", ROOT / "scripts/retry_fipi_pending.py"
)
worker = importlib.util.module_from_spec(spec)
assert spec and spec.loader
spec.loader.exec_module(worker)


def make_db(path: Path):
    with sqlite3.connect(path) as conn:
        conn.executescript("""
            CREATE TABLE tasks (
                id INTEGER PRIMARY KEY,
                subject_code TEXT NOT NULL,
                topic TEXT NOT NULL,
                checking_config_json TEXT NOT NULL
            );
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
                assignment_attempt_id INTEGER
            );
            CREATE TABLE user_progress (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                subject_code TEXT NOT NULL,
                topic TEXT NOT NULL,
                total_answered INTEGER NOT NULL DEFAULT 0,
                correct_answers INTEGER NOT NULL DEFAULT 0,
                updated_at TEXT NOT NULL,
                total_score REAL NOT NULL DEFAULT 0,
                max_score REAL NOT NULL DEFAULT 0,
                UNIQUE(user_id, subject_code, topic)
            );
        """)
        conn.execute(
            "INSERT INTO tasks VALUES (?, ?, ?, ?)",
            (1, "russian", "Орфография", json.dumps({
                "grading": {"mode": "fipi_remote", "max_score": 1},
                "fipi_guid": "GUID",
                "fipi_project": "PROJECT",
            })),
        )
        conn.execute(
            """INSERT INTO task_attempts
            (id,user_id,task_id,submitted_answer,is_correct,attempt_number,
             created_at,status,score,max_score,assignment_attempt_id)
            VALUES (1,7,1,'42',NULL,1,'2026-12-12T00:00:00+00:00',
                    'pending_review',NULL,1,NULL)"""
        )


def test_retry_dry_run_never_changes_database(tmp_path):
    db = tmp_path / "retry.db"
    make_db(db)
    before = db.read_bytes()
    seen = []

    def checker(config, answer):
        seen.append((config["fipi_guid"], answer, type(answer)))
        return True

    result = worker.retry_pending(db, checker=checker, delay=1)
    assert seen == [("GUID", "42", str)]
    assert result["correct"] == 1
    assert result["updated"] == 0
    assert result["sqlite_modified"] is False
    assert db.read_bytes() == before
    with sqlite3.connect(db) as conn:
        status = conn.execute("SELECT status FROM task_attempts WHERE id=1").fetchone()[0]
    assert status == "pending_review"


def test_retry_apply_updates_attempt_and_progress_once(tmp_path):
    db = tmp_path / "retry-apply.db"
    make_db(db)
    result = worker.retry_pending(
        db, apply=True, checker=lambda _config, answer: answer == "42", delay=1
    )
    assert result["updated"] == 1
    assert result["sqlite_modified"] is True
    with sqlite3.connect(db) as conn:
        attempt = conn.execute(
            "SELECT status,is_correct,score,max_score,reviewed_by FROM task_attempts WHERE id=1"
        ).fetchone()
        progress = conn.execute(
            "SELECT total_answered,correct_answers,total_score,max_score FROM user_progress"
        ).fetchone()
    assert attempt[0:4] == ("checked", 1, 1.0, 1.0)
    assert attempt[4] == "fipi_remote_retry"
    assert progress == (1, 1, 1.0, 1.0)


def test_retry_keeps_attempt_pending_when_fipi_has_unknown_status(tmp_path):
    db = tmp_path / "retry-unknown.db"
    make_db(db)
    result = worker.retry_pending(
        db, apply=True, checker=lambda _config, _answer: None, delay=1
    )
    assert result["still_pending"] == 1
    assert result["updated"] == 0
    with sqlite3.connect(db) as conn:
        status = conn.execute("SELECT status FROM task_attempts WHERE id=1").fetchone()[0]
    assert status == "pending_review"



def test_retry_finalizes_assigned_attempt_after_last_fipi_pending_item(tmp_path):
    db = tmp_path / "retry-assignment.db"
    make_db(db)
    with sqlite3.connect(db) as conn:
        conn.execute("""
            CREATE TABLE assignment_attempts (
                id INTEGER PRIMARY KEY,
                status TEXT NOT NULL
            )
        """)
        conn.execute("INSERT INTO assignment_attempts VALUES (99, 'submitted')")
        conn.execute(
            "UPDATE task_attempts SET assignment_attempt_id=99 WHERE id=1"
        )
        conn.execute("""
            INSERT INTO task_attempts
            (id,user_id,task_id,submitted_answer,is_correct,attempt_number,
             created_at,status,score,max_score,assignment_attempt_id)
            VALUES (2,7,1,'other',1,2,'2026-12-12T00:00:00+00:00',
                    'checked',1,1,99)
        """)
    result = worker.retry_pending(
        db, apply=True, checker=lambda _config, _answer: True, delay=1
    )
    assert result["updated"] == 1
    with sqlite3.connect(db) as conn:
        status = conn.execute(
            "SELECT status FROM assignment_attempts WHERE id=99"
        ).fetchone()[0]
    assert status == "reviewed"
