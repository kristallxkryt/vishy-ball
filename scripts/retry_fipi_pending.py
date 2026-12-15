"""Retry unresolved FIPI short-answer checks safely.

Default mode is dry-run: it contacts the official FIPI checker but changes no
database rows. Pass --apply to resolve only attempts that are still pending.
No answer keys are retrieved or guessed.
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fipi_remote import check_fipi_remote

DB_PATH = ROOT / "users.db"


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def get_pending(db_path: Path, limit: int) -> list[dict]:
    if not db_path.exists():
        raise FileNotFoundError(f"Database not found: {db_path}")
    read_uri = db_path.resolve().as_uri() + "?mode=ro"
    with sqlite3.connect(read_uri, uri=True) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            """
            SELECT
                a.id AS attempt_id,
                a.user_id,
                a.task_id,
                a.submitted_answer,
                a.max_score,
                a.assignment_attempt_id,
                t.subject_code,
                t.topic,
                t.checking_config_json
            FROM task_attempts a
            JOIN tasks t ON t.id = a.task_id
            WHERE a.status = 'pending_review'
            ORDER BY a.created_at, a.id
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
    result = []
    for row in rows:
        try:
            config = json.loads(row["checking_config_json"] or "{}")
        except json.JSONDecodeError:
            continue
        if not isinstance(config, dict):
            continue
        grading = config.get("grading", {})
        if isinstance(grading, dict) and grading.get("mode") == "fipi_remote":
            result.append({**dict(row), "config": config})
    return result


def apply_resolution(db_path: Path, attempt: dict, correct: bool) -> bool:
    score = float(attempt["max_score"] or 1)
    max_score = float(attempt["max_score"] or 1)
    if max_score <= 0:
        return False
    now = now_iso()
    with sqlite3.connect(db_path, timeout=15) as conn:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA busy_timeout = 10000")
        conn.execute("BEGIN IMMEDIATE")
        current = conn.execute(
            """
            SELECT status, user_id, task_id, assignment_attempt_id
            FROM task_attempts
            WHERE id = ?
            """,
            (attempt["attempt_id"],),
        ).fetchone()
        if current is None or current["status"] != "pending_review":
            conn.rollback()
            return False
        task = conn.execute(
            "SELECT subject_code, topic FROM tasks WHERE id = ?",
            (current["task_id"],),
        ).fetchone()
        if task is None:
            conn.rollback()
            return False
        score = max_score if correct else 0.0
        cursor = conn.execute(
            """
            UPDATE task_attempts
            SET status = 'checked',
                is_correct = ?,
                score = ?,
                max_score = ?,
                review_comment = ?,
                reviewed_at = ?,
                reviewed_by = 'fipi_remote_retry'
            WHERE id = ? AND status = 'pending_review'
            """,
            (
                int(correct),
                score,
                max_score,
                "Результат получен от официального сервиса ФИПИ при повторной проверке.",
                now,
                attempt["attempt_id"],
            ),
        )
        if cursor.rowcount != 1:
            conn.rollback()
            return False
        fully_correct = int(correct)
        conn.execute("""
            INSERT INTO user_progress (
                user_id, subject_code, topic, total_answered,
                correct_answers, updated_at, total_score, max_score
            )
            VALUES (?, ?, ?, 1, ?, ?, ?, ?)
            ON CONFLICT(user_id, subject_code, topic)
            DO UPDATE SET
                total_answered = total_answered + 1,
                correct_answers = correct_answers + excluded.correct_answers,
                total_score = total_score + excluded.total_score,
                max_score = max_score + excluded.max_score,
                updated_at = excluded.updated_at
        """, (
            current["user_id"],
            task["subject_code"],
            task["topic"] or "Без темы",
            fully_correct,
            now,
            score,
            max_score,
        ))
        if current["assignment_attempt_id"] is not None:
            pending = conn.execute(
                "SELECT COUNT(*) FROM task_attempts WHERE assignment_attempt_id = ? AND status = 'pending_review'",
                (current["assignment_attempt_id"],),
            ).fetchone()[0]
            completed = conn.execute(
                "SELECT COUNT(*) FROM task_attempts WHERE assignment_attempt_id = ? AND status IN ('checked', 'reviewed')",
                (current["assignment_attempt_id"],),
            ).fetchone()[0]
            if pending == 0 and completed > 0:
                conn.execute(
                    "UPDATE assignment_attempts SET status = 'reviewed' WHERE id = ? AND status = 'submitted'",
                    (current["assignment_attempt_id"],),
                )
        conn.commit()
        return True


def retry_pending(
    db_path: Path,
    *,
    apply: bool = False,
    limit: int = 25,
    delay: float = 1.0,
    checker: Callable = check_fipi_remote,
) -> dict:
    if limit < 1 or limit > 500:
        raise ValueError("limit must be between 1 and 500")
    if delay < 1:
        raise ValueError("delay must be at least one second")
    pending = get_pending(db_path, limit)
    result = {
        "mode": "apply" if apply else "dry_run",
        "scanned": len(pending),
        "correct": 0,
        "incorrect": 0,
        "still_pending": 0,
        "updated": 0,
        "sqlite_modified": False,
        "attempts": [],
    }
    for index, attempt in enumerate(pending):
        # FIPI remote mode is text-only; preserve numeric-looking answers as strings.
        submitted = str(attempt["submitted_answer"])
        status = checker(attempt["config"], submitted)
        if status is None:
            result["still_pending"] += 1
            outcome = "still_pending"
        else:
            outcome = "correct" if status else "incorrect"
            result[outcome] += 1
            if apply and apply_resolution(db_path, attempt, status):
                result["updated"] += 1
                result["sqlite_modified"] = True
        result["attempts"].append({
            "attempt_id": attempt["attempt_id"],
            "outcome": outcome,
            "updated": bool(apply and status is not None),
        })
        if index + 1 < len(pending):
            time.sleep(delay)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description="Retry pending official FIPI checks.")
    parser.add_argument("--db", type=Path, default=DB_PATH)
    parser.add_argument("--limit", type=int, default=25)
    parser.add_argument("--delay", type=float, default=1.0)
    parser.add_argument("--apply", action="store_true", help="Persist official FIPI results; default is dry-run.")
    args = parser.parse_args()
    report = retry_pending(args.db, apply=args.apply, limit=args.limit, delay=args.delay)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
