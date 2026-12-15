from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import checking_routes


def make_assignment_db(path):
    with sqlite3.connect(path) as conn:
        conn.executescript("""
            CREATE TABLE assignment_attempts (
                id INTEGER PRIMARY KEY,
                assignment_id INTEGER NOT NULL,
                student_id INTEGER NOT NULL,
                status TEXT NOT NULL
            );
            CREATE TABLE class_assignments (
                id INTEGER PRIMARY KEY,
                variant_id INTEGER NOT NULL,
                class_id INTEGER NOT NULL,
                teacher_id INTEGER NOT NULL,
                status TEXT NOT NULL
            );
            CREATE TABLE variant_tasks (
                variant_id INTEGER NOT NULL,
                task_id INTEGER NOT NULL,
                position INTEGER NOT NULL
            );
            CREATE TABLE tasks (
                id INTEGER PRIMARY KEY,
                subject_code TEXT NOT NULL,
                topic TEXT NOT NULL,
                answer TEXT,
                hint TEXT,
                explanation TEXT,
                task_type TEXT NOT NULL,
                checking_config_json TEXT NOT NULL
            );
            CREATE TABLE assignment_answers (
                task_id INTEGER NOT NULL,
                attempt_id INTEGER NOT NULL,
                answer TEXT NOT NULL
            );
            CREATE TABLE task_attempts (
                id INTEGER PRIMARY KEY,
                assignment_attempt_id INTEGER,
                status TEXT NOT NULL
            );
            CREATE TABLE lock_probe (value INTEGER);
            INSERT INTO assignment_attempts VALUES (10, 20, 7, 'in_progress');
            INSERT INTO class_assignments VALUES (20, 30, 40, 50, 'active');
            INSERT INTO variant_tasks VALUES (30, 1, 1);
            INSERT INTO tasks VALUES (
                1, 'russian', 'Орфография', 'reference', 'hint', 'solution',
                'text', '{"grading":{"mode":"fipi_remote","max_score":1}}'
            );
            INSERT INTO assignment_answers VALUES (1, 10, '"42"');
        """)


def test_assignment_remote_check_is_prepared_without_sqlite_write_lock(tmp_path, monkeypatch):
    db = tmp_path / "assignment.db"
    make_assignment_db(db)
    monkeypatch.setattr(checking_routes, "DB_PATH", db)

    def fake_evaluate(task, submitted):
        # A separate writer must be able to commit while answer evaluation runs.
        with sqlite3.connect(db, timeout=0) as writer:
            writer.execute("INSERT INTO lock_probe VALUES (1)")
        assert task["id"] == 1
        assert submitted == "42"
        return {
            "status": "checked",
            "is_correct": 1,
            "score": 1.0,
            "max_score": 1.0,
        }

    monkeypatch.setattr(checking_routes, "evaluate_answer", fake_evaluate)
    prepared = checking_routes.prepare_assignment_grading(10, 7)

    assert len(prepared) == 1
    assert prepared[0]["task_id"] == 1
    assert prepared[0]["submitted_answer"] == '"42"'
    assert prepared[0]["answer"] == "reference"
    assert prepared[0]["result"]["is_correct"] == 1

    with sqlite3.connect(db) as conn:
        assert conn.execute("SELECT COUNT(*) FROM lock_probe").fetchone()[0] == 1
