"""
mock_exams_routes.py

Самостоятельные пробные варианты из банка заданий.
Попытки и ответы хранятся отдельно от обычной практики и работ класса.
"""

import json
import random
import sqlite3
from pathlib import Path
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from auth_routes import get_current_user
from checking_routes import (
    evaluate_answer,
    get_next_attempt_number,
    update_progress,
    get_connection,
)

router = APIRouter(prefix="/api/mock-exams", tags=["Пробные экзамены"])
EXAM_STRUCTURE_PATH = Path(__file__).resolve().parent / "data" / "bank" / "exam_structure_2027.json"


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def init_mock_exam_tables():
    with get_connection() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS mock_exam_attempts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                subject_code TEXT NOT NULL,
                mode TEXT NOT NULL,
                variant_label TEXT,
                status TEXT NOT NULL DEFAULT 'in_progress',
                created_at TEXT NOT NULL,
                submitted_at TEXT,
                score REAL,
                max_score REAL,
                pending_review_count INTEGER NOT NULL DEFAULT 0,
                FOREIGN KEY(user_id) REFERENCES auth_users(id) ON DELETE CASCADE,
                CHECK(mode IN ('preset', 'bank_mix')),
                CHECK(status IN ('in_progress', 'submitted'))
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS mock_exam_attempt_tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                attempt_id INTEGER NOT NULL,
                task_id INTEGER NOT NULL,
                exam_number INTEGER NOT NULL,
                position INTEGER NOT NULL,
                answer_json TEXT,
                result_json TEXT,
                FOREIGN KEY(attempt_id) REFERENCES mock_exam_attempts(id) ON DELETE CASCADE,
                FOREIGN KEY(task_id) REFERENCES tasks(id),
                UNIQUE(attempt_id, task_id),
                UNIQUE(attempt_id, position)
            )
        """)
        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_mock_exam_user_history
            ON mock_exam_attempts(user_id, subject_code, created_at DESC)
        """)
        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_mock_exam_tasks_attempt
            ON mock_exam_attempt_tasks(attempt_id, position)
        """)


class GenerateMockExam(BaseModel):
    mode: str = Field(pattern="^(preset|bank_mix)$")
    variant_label: str | None = Field(default=None, min_length=1, max_length=150)


class SaveMockAnswer(BaseModel):
    answer: Any


def require_student(user):
    if user["role"] != "student":
        raise HTTPException(status_code=403, detail="Пробные экзамены доступны ученикам.")


def public_task(row):
    def parse(raw, fallback):
        try:
            return json.loads(raw) if raw is not None else fallback
        except (ValueError, TypeError):
            return fallback
    return {
        "id": row["id"],
        "subject_code": row["subject_code"],
        "topic": row["topic"],
        "question": row["question"],
        "difficulty": row["difficulty"],
        "task_type": row["task_type"],
        "exam_number": row["exam_number"],
        "variant_label": row["variant_label"],
        "options": parse(row["options_json"], []),
        "media": parse(row["media_json"], []),
    }


def get_attempt_or_404(conn, attempt_id, user_id):
    row = conn.execute("""
        SELECT * FROM mock_exam_attempts
        WHERE id = ? AND user_id = ?
    """, (attempt_id, user_id)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Пробный вариант не найден.")
    return row


def serialize_attempt(conn, attempt):
    rows = conn.execute("""
        SELECT mt.task_id, mt.exam_number, mt.position, mt.answer_json,
               mt.result_json, t.id AS id, t.subject_code, t.topic, t.question,
               t.difficulty, t.task_type, t.options_json, t.media_json,
               t.variant_label, t.answer AS reference_answer_raw,
               t.explanation, t.checking_config_json
        FROM mock_exam_attempt_tasks mt
        JOIN tasks t ON t.id = mt.task_id
        WHERE mt.attempt_id = ?
        ORDER BY mt.position
    """, (attempt["id"],)).fetchall()
    tasks = []
    answered = 0
    for row in rows:
        answer = None
        result = None
        try:
            answer = json.loads(row["answer_json"]) if row["answer_json"] is not None else None
        except (ValueError, TypeError):
            answer = row["answer_json"]
        try:
            result = json.loads(row["result_json"]) if row["result_json"] else None
        except (ValueError, TypeError):
            result = None
        if row["answer_json"] is not None:
            answered += 1
        task_payload = {
            **public_task(row),
            "position": row["position"],
            "answer": answer,
            "result": result,
        }
        # Reveal reference answers only after the student submits the whole exam.
        # This keeps the bank's answer key private while an attempt is in progress.
        if attempt["status"] == "submitted":
            task_payload["explanation"] = row["explanation"]
            if result and result.get("status") != "pending_review":
                try:
                    config = json.loads(row["checking_config_json"] or "{}")
                except (ValueError, TypeError):
                    config = {}
                reference_answer = None
                task_type = row["task_type"] or "text"
                if task_type in ("text", "long_text"):
                    reference_answer = config.get(
                        "correct_answer",
                        row["reference_answer_raw"],
                    )
                elif task_type == "single_choice":
                    reference_answer = config.get("correct_option_id")
                elif task_type == "multiple_choice":
                    reference_answer = config.get("correct_option_ids")
                elif task_type == "matching":
                    reference_answer = config.get("correct_pairs")
                elif task_type == "ordering":
                    reference_answer = config.get("correct_order")
                if reference_answer is not None:
                    task_payload["reference_answer"] = reference_answer
        tasks.append(task_payload)
    return {
        "id": attempt["id"],
        "subject_code": attempt["subject_code"],
        "mode": attempt["mode"],
        "variant_label": attempt["variant_label"],
        "status": attempt["status"],
        "created_at": attempt["created_at"],
        "submitted_at": attempt["submitted_at"],
        "score": attempt["score"],
        "max_score": attempt["max_score"],
        "pending_review_count": attempt["pending_review_count"],
        "tasks_count": len(tasks),
        "answered_count": answered,
        "tasks": tasks,
    }


def get_official_exam_positions(subject_code: str) -> list[dict]:
    """Load reviewed official EGE positions in their exam order."""
    try:
        catalog = json.loads(EXAM_STRUCTURE_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    subject = catalog.get("subjects", {}).get(subject_code, {})
    result = []
    for item in subject.get("exam_numbers", []):
        try:
            number = int(item["exam_number"])
        except (KeyError, TypeError, ValueError):
            continue
        result.append({
            "exam_number": number,
            "answer_type": str(item.get("answer_type", "short")),
            "title": str(item.get("title") or f"Задание №{number}"),
        })
    return sorted(result, key=lambda item: item["exam_number"])


def task_matches_exam_position(task, expected_answer_type: str) -> bool:
    """Match the bank's task format to the official answer format."""
    task_type = task["task_type"] or "text"
    allowed_types = {
        "short": {"text", "multiple_choice", "ordering"},
        "extended": {"long_text"},
        "matching": {"matching"},
        "single_choice": {"single_choice"},
    }
    expected = allowed_types.get(expected_answer_type)
    return expected is not None and task_type in expected

# This release intentionally exposes one complete preset per supported subject.
FEATURED_PRESET_LABEL = "Авторский вариант 001"


def canonical_variant_label(subject_code: str, label: str) -> str:
    """Unify the split short/extended labels used by profile mathematics."""
    prefix = "Авторский развёрнутый вариант "
    if subject_code == "math-profile" and label.startswith(prefix):
        return "Авторский вариант " + label[len(prefix):]
    return label


def variant_label_aliases(subject_code: str, label: str) -> list[str]:
    """Return all stored labels that form one logical preset."""
    canonical = canonical_variant_label(subject_code, label)
    aliases = [canonical]
    standard_prefix = "Авторский вариант "
    if subject_code == "math-profile" and canonical.startswith(standard_prefix):
        suffix = canonical[len(standard_prefix):]
        aliases.append("Авторский развёрнутый вариант " + suffix)
    return aliases


def featured_variant_labels(subject_code: str, stored_labels) -> list[str]:
    """Return the single preset selected for this release, without deleting bank data."""
    canonical = {
        canonical_variant_label(subject_code, str(label))
        for label in stored_labels
        if label
    }
    return [FEATURED_PRESET_LABEL] if FEATURED_PRESET_LABEL in canonical else []


def fetch_variant_tasks(conn, subject_code: str, label: str):
    aliases = variant_label_aliases(subject_code, label)
    placeholders = ",".join("?" for _ in aliases)
    return conn.execute(
        "SELECT id, exam_number, task_type FROM tasks "
        "WHERE subject_code = ? AND is_active = 1 AND exam_number IS NOT NULL "
        f"AND variant_label IN ({placeholders}) ORDER BY exam_number, id",
        (subject_code, *aliases),
    ).fetchall()


@router.get("/{subject_code}")
def get_mock_exam_catalog(subject_code: str, current_user=Depends(get_current_user)):
    require_student(current_user)
    code = subject_code.strip().lower()
    with get_connection() as conn:
        subject = conn.execute(
            "SELECT name FROM subjects WHERE subject_code = ? AND is_active = 1",
            (code,)
        ).fetchone()
        if subject is None:
            raise HTTPException(status_code=404, detail="Предмет не найден.")
        stored_labels = conn.execute("""
            SELECT DISTINCT variant_label
            FROM tasks
            WHERE subject_code = ? AND is_active = 1
              AND exam_number IS NOT NULL AND variant_label IS NOT NULL
              AND TRIM(variant_label) != ''
            ORDER BY variant_label
        """, (code,)).fetchall()
        labels = featured_variant_labels(
            code, [row["variant_label"] for row in stored_labels]
        )
        numbers = conn.execute("""
            SELECT exam_number, COUNT(*) AS tasks_count
            FROM tasks
            WHERE subject_code = ? AND is_active = 1 AND exam_number IS NOT NULL
            GROUP BY exam_number ORDER BY exam_number
        """, (code,)).fetchall()
        history = conn.execute("""
            SELECT id, mode, variant_label, status, created_at, submitted_at,
                   score, max_score, pending_review_count
            FROM mock_exam_attempts
            WHERE user_id = ? AND subject_code = ?
            ORDER BY id DESC
        """, (current_user["id"], code)).fetchall()
        preset_numbers = {}
        for label in labels:
            aliases = variant_label_aliases(code, label)
            placeholders = ",".join("?" for _ in aliases)
            rows = conn.execute(
                "SELECT exam_number, task_type, COUNT(*) AS tasks_count FROM tasks "
                "WHERE subject_code = ? AND is_active = 1 AND exam_number IS NOT NULL "
                f"AND variant_label IN ({placeholders}) GROUP BY exam_number, task_type ORDER BY exam_number",
                (code, *aliases),
            ).fetchall()
            preset_numbers[label] = [dict(row) for row in rows]
        bank_type_rows = conn.execute("""
            SELECT exam_number, task_type, COUNT(*) AS tasks_count
            FROM tasks
            WHERE subject_code = ? AND is_active = 1 AND exam_number IS NOT NULL
            GROUP BY exam_number, task_type
        """, (code,)).fetchall()

    official = get_official_exam_positions(code)
    official_numbers = [item["exam_number"] for item in official]
    required_numbers = official_numbers or [int(row["exam_number"]) for row in numbers]
    expected_types = {item["exam_number"]: item["answer_type"] for item in official}
    valid_bank_numbers = {
        int(row["exam_number"])
        for row in bank_type_rows
        if int(row["exam_number"]) in expected_types
        and task_matches_exam_position(row, expected_types[int(row["exam_number"])])
    }
    available_map = {int(row["exam_number"]): int(row["tasks_count"]) for row in numbers}
    missing_numbers = [number for number in required_numbers if number not in valid_bank_numbers]

    presets = []
    for label, rows in preset_numbers.items():
        grouped = {
            int(row["exam_number"]): int(row["tasks_count"])
            for row in rows
            if int(row["exam_number"]) in expected_types
            and task_matches_exam_position(row, expected_types[int(row["exam_number"])])
        }
        missing = [number for number in required_numbers if number not in grouped]
        presets.append({
            "variant_label": label,
            "numbers_count": len(grouped),
            "tasks_count": sum(grouped.values()),
            "missing_numbers": missing,
            "is_complete": bool(official_numbers) and not missing,
        })

    return {
        "subject_code": code,
        "subject_name": subject["name"],
        "official_numbers": required_numbers,
        "available_numbers": [
            {"exam_number": row["exam_number"], "tasks_count": row["tasks_count"]}
            for row in numbers
        ],
        "missing_numbers": missing_numbers,
        "bank_is_complete": bool(official_numbers) and not missing_numbers,
        "presets": presets,
        "history": [dict(row) for row in history],
        "notice": (
            "Полный вариант доступен только при наличии всех официальных номеров ЕГЭ "
            "и подходящих форматов ответа. Неполные наборы не выдаются за полноценный экзамен."
            if official else
            "Для предмета пока нет подтверждённой структуры ЕГЭ-2027. Полный экзамен не создаётся."
        ),
    }


@router.post("/{subject_code}/generate", status_code=201)
def generate_mock_exam(
    subject_code: str,
    data: GenerateMockExam,
    current_user=Depends(get_current_user),
):
    require_student(current_user)
    code = subject_code.strip().lower()
    if data.mode == "preset" and not data.variant_label:
        raise HTTPException(status_code=422, detail="Для готового варианта укажи его название.")
    if data.mode == "preset" and canonical_variant_label(code, data.variant_label or "") != FEATURED_PRESET_LABEL:
        raise HTTPException(
            status_code=409,
            detail="В этой версии доступен один готовый вариант: Авторский вариант 001.",
        )

    official = get_official_exam_positions(code)
    if not official:
        raise HTTPException(
            status_code=409,
            detail="Для предмета нет подтверждённой официальной структуры экзамена.",
        )
    required_numbers = [item["exam_number"] for item in official]
    expected_types = {item["exam_number"]: item["answer_type"] for item in official}

    with get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        subject = conn.execute(
            "SELECT subject_code FROM subjects WHERE subject_code = ? AND is_active = 1",
            (code,)
        ).fetchone()
        if subject is None:
            raise HTTPException(status_code=404, detail="Предмет не найден.")

        if data.mode == "preset":
            label = FEATURED_PRESET_LABEL
            rows = fetch_variant_tasks(conn, code, label)
            grouped = {}
            for row in rows:
                number = int(row["exam_number"])
                if number in expected_types and task_matches_exam_position(row, expected_types[number]):
                    grouped.setdefault(number, []).append(row["id"])
            missing = [number for number in required_numbers if number not in grouped]
            if missing:
                raise HTTPException(
                    status_code=409,
                    detail={
                        "message": "Готовый вариант неполный или содержит неверный тип ответа.",
                        "missing_numbers": missing,
                    },
                )
            task_ids = [grouped[number][0] for number in required_numbers]
            mode = "preset"
        else:
            # The shuffled fallback is unlocked only after every complete,
            # prebuilt variant for this subject has been submitted by this user.
            stored_labels = conn.execute("""
                SELECT DISTINCT variant_label
                FROM tasks
                WHERE subject_code = ? AND is_active = 1
                  AND variant_label IS NOT NULL AND TRIM(variant_label) != ''
            """, (code,)).fetchall()
            ready_labels = []
            candidates = featured_variant_labels(
                code, [row["variant_label"] for row in stored_labels]
            )
            for candidate_label in candidates:
                preset_rows = fetch_variant_tasks(conn, code, candidate_label)
                covered = {
                    int(row["exam_number"])
                    for row in preset_rows
                    if int(row["exam_number"]) in expected_types
                    and task_matches_exam_position(row, expected_types[int(row["exam_number"])])
                }
                if all(number in covered for number in required_numbers):
                    ready_labels.append(candidate_label)

            if ready_labels:
                completed = {
                    canonical_variant_label(code, row["variant_label"])
                    for row in conn.execute("""
                        SELECT DISTINCT variant_label
                        FROM mock_exam_attempts
                        WHERE user_id = ? AND subject_code = ?
                          AND mode = 'preset' AND status = 'submitted'
                    """, (current_user["id"], code)).fetchall()
                }
                remaining = [label for label in ready_labels if label not in completed]
                if remaining:
                    raise HTTPException(
                        status_code=409,
                        detail={
                            "message": "Сначала пройди все готовые пробные варианты.",
                            "remaining_presets": remaining,
                        },
                    )

            rows = conn.execute("""
                SELECT id, exam_number, task_type
                FROM tasks
                WHERE subject_code = ? AND is_active = 1
                  AND exam_number IS NOT NULL
                ORDER BY exam_number, id
            """, (code,)).fetchall()
            groups = {}
            for row in rows:
                number = int(row["exam_number"])
                if number in expected_types and task_matches_exam_position(row, expected_types[number]):
                    groups.setdefault(number, []).append(row["id"])
            missing = [number for number in required_numbers if number not in groups]
            if missing:
                raise HTTPException(
                    status_code=409,
                    detail={
                        "message": "Банк пока не содержит задание каждого официального номера и нужного формата ответа.",
                        "missing_numbers": missing,
                    },
                )
            task_ids = [random.choice(groups[number]) for number in required_numbers]
            label = None
            mode = "bank_mix"

        created = now_iso()
        cur = conn.execute("""
            INSERT INTO mock_exam_attempts
                (user_id, subject_code, mode, variant_label, status, created_at)
            VALUES (?, ?, ?, ?, 'in_progress', ?)
        """, (current_user["id"], code, mode, label, created))
        attempt_id = cur.lastrowid
        for position, task_id in enumerate(task_ids, start=1):
            exam_number = conn.execute(
                "SELECT exam_number FROM tasks WHERE id = ?", (task_id,)
            ).fetchone()["exam_number"]
            conn.execute("""
                INSERT INTO mock_exam_attempt_tasks
                    (attempt_id, task_id, exam_number, position)
                VALUES (?, ?, ?, ?)
            """, (attempt_id, task_id, exam_number, position))
        attempt = get_attempt_or_404(conn, attempt_id, current_user["id"])
        payload = serialize_attempt(conn, attempt)
    return {"message": "Пробный вариант создан.", "attempt": payload}


@router.get("/attempts/{attempt_id}")
def get_mock_exam_attempt(attempt_id: int, current_user=Depends(get_current_user)):
    require_student(current_user)
    with get_connection() as conn:
        attempt = get_attempt_or_404(conn, attempt_id, current_user["id"])
        return {"attempt": serialize_attempt(conn, attempt)}


@router.put("/attempts/{attempt_id}/answers/{task_id}")
def save_mock_exam_answer(
    attempt_id: int,
    task_id: int,
    data: SaveMockAnswer,
    current_user=Depends(get_current_user),
):
    require_student(current_user)
    try:
        encoded = json.dumps(data.answer, ensure_ascii=False, separators=(",", ":"))
    except (TypeError, ValueError):
        raise HTTPException(status_code=422, detail="Не удалось сохранить ответ.")
    if len(encoded) > 50000:
        raise HTTPException(status_code=422, detail="Ответ слишком большой.")
    with get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        attempt = get_attempt_or_404(conn, attempt_id, current_user["id"])
        if attempt["status"] != "in_progress":
            raise HTTPException(status_code=409, detail="Пробный вариант уже отправлен.")
        cur = conn.execute("""
            UPDATE mock_exam_attempt_tasks SET answer_json = ?
            WHERE attempt_id = ? AND task_id = ?
        """, (encoded, attempt_id, task_id))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Задание не входит в этот вариант.")
        answered = conn.execute(
            "SELECT COUNT(*) AS n FROM mock_exam_attempt_tasks WHERE attempt_id = ? AND answer_json IS NOT NULL",
            (attempt_id,)
        ).fetchone()["n"]
        total = conn.execute(
            "SELECT COUNT(*) AS n FROM mock_exam_attempt_tasks WHERE attempt_id = ?",
            (attempt_id,)
        ).fetchone()["n"]
    return {"message": "Ответ сохранён.", "answered_count": answered, "tasks_count": total}


@router.post("/attempts/{attempt_id}/submit")
def submit_mock_exam(attempt_id: int, current_user=Depends(get_current_user)):
    require_student(current_user)

    # Read a stable snapshot first. FIPI network requests must never run while
    # a SQLite write transaction is holding the database lock.
    with get_connection() as conn:
        attempt = get_attempt_or_404(conn, attempt_id, current_user["id"])
        if attempt["status"] != "in_progress":
            raise HTTPException(status_code=409, detail="Этот вариант уже отправлен.")
        rows = conn.execute("""
            SELECT mt.task_id, mt.answer_json, t.*
            FROM mock_exam_attempt_tasks mt
            JOIN tasks t ON t.id = mt.task_id
            WHERE mt.attempt_id = ?
            ORDER BY mt.position
        """, (attempt_id,)).fetchall()
        if not rows:
            raise HTTPException(status_code=409, detail="Пробный вариант не содержит заданий.")
        missing = [row["task_id"] for row in rows if row["answer_json"] is None]
        if missing:
            raise HTTPException(
                status_code=409,
                detail={"message": "Ответь на все задания перед завершением.", "missing_count": len(missing)}
            )
        snapshots = [dict(row) for row in rows]

    prepared = []
    for task in snapshots:
        submitted = json.loads(task["answer_json"])
        prepared.append({
            "task_id": task["task_id"],
            "answer_json": task["answer_json"],
            "subject_code": task["subject_code"],
            "topic": task["topic"],
            "answer": task["answer"],
            "hint": task["hint"],
            "explanation": task["explanation"],
            "task_type": task["task_type"],
            "checking_config_json": task["checking_config_json"],
            "result": evaluate_answer(task, submitted),
        })

    # Revalidate and persist in a short atomic write transaction.
    with get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        attempt = get_attempt_or_404(conn, attempt_id, current_user["id"])
        if attempt["status"] != "in_progress":
            raise HTTPException(status_code=409, detail="Этот вариант уже отправлен.")
        rows = conn.execute("""
            SELECT mt.task_id, mt.answer_json, t.*
            FROM mock_exam_attempt_tasks mt
            JOIN tasks t ON t.id = mt.task_id
            WHERE mt.attempt_id = ?
            ORDER BY mt.position
        """, (attempt_id,)).fetchall()
        prepared_by_id = {item["task_id"]: item for item in prepared}
        if not rows or {row["task_id"] for row in rows} != set(prepared_by_id):
            raise HTTPException(status_code=409, detail="Состав варианта изменился во время проверки.")
        total_score = 0.0
        max_score = 0.0
        pending = 0
        now = now_iso()
        for row in rows:
            item = prepared_by_id[row["task_id"]]
            unchanged = (
                item["answer_json"] == row["answer_json"]
                and item["subject_code"] == row["subject_code"]
                and item["topic"] == row["topic"]
                and item["answer"] == row["answer"]
                and item["hint"] == row["hint"]
                and item["explanation"] == row["explanation"]
                and item["task_type"] == row["task_type"]
                and item["checking_config_json"] == row["checking_config_json"]
            )
            if not unchanged:
                raise HTTPException(
                    status_code=409,
                    detail="Ответ или настройки задания изменились во время проверки. Отправьте вариант повторно.",
                )
            result = item["result"]
            if result["score"] is not None:
                total_score += float(result["score"])
            if result["max_score"] is not None:
                max_score += float(result["max_score"])
            if result["status"] == "pending_review":
                pending += 1
            task_attempt_number = get_next_attempt_number(conn, current_user["id"], row["task_id"])
            conn.execute("""
                INSERT INTO task_attempts (
                    user_id, task_id, submitted_answer, is_correct, attempt_number,
                    created_at, status, score, max_score,
                    assignment_attempt_id, mock_exam_attempt_id
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?)
            """, (
                current_user["id"], row["task_id"], row["answer_json"],
                result["is_correct"], task_attempt_number, now,
                result["status"], result["score"], result["max_score"],
                attempt_id
            ))
            if result["status"] == "checked":
                update_progress(conn, current_user["id"], row, result["score"], result["max_score"], now)
            conn.execute("""
                UPDATE mock_exam_attempt_tasks SET result_json = ?
                WHERE attempt_id = ? AND task_id = ?
            """, (json.dumps(result, ensure_ascii=False), attempt_id, row["task_id"]))
        conn.execute("""
            UPDATE mock_exam_attempts
            SET status = 'submitted', submitted_at = ?, score = ?,
                max_score = ?, pending_review_count = ?
            WHERE id = ? AND status = 'in_progress'
        """, (now, round(total_score, 2), round(max_score, 2), pending, attempt_id))
        updated = get_attempt_or_404(conn, attempt_id, current_user["id"])
        payload = serialize_attempt(conn, updated)
    return {"message": "Пробный вариант завершён.", "attempt": payload}


init_mock_exam_tables()
