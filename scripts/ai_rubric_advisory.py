"""Generate provisional rubric-based AI advice for long answers.

This tool never writes to SQLite and never finalizes grades. Human review remains
mandatory. Sending student answers to an external API requires explicit
--send-to-api plus OPENAI_API_KEY and OPENAI_MODEL environment variables.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

DEFAULT_DB = Path(__file__).resolve().parents[1] / "users.db"
API_URL = "https://api.openai.com/v1/responses"


def normalize(value: str) -> str:
    value = unicodedata.normalize("NFKC", value).casefold().replace("ё", "е")
    return re.sub(r"\s+", " ", value).strip()


def criteria_from_config(config: dict) -> list[dict]:
    grading = config.get("grading", {})
    criteria = grading.get("criteria", []) if isinstance(grading, dict) else []
    result = []
    for index, criterion in enumerate(criteria):
        if not isinstance(criterion, dict):
            continue
        criterion_id = str(criterion.get("id") or criterion.get("name") or f"criterion_{index + 1}").strip()
        name = str(criterion.get("name") or criterion_id).strip()
        description = str(criterion.get("description") or criterion.get("rubric") or "").strip()
        max_score = criterion.get("max_score")
        if not isinstance(max_score, (int, float)) or isinstance(max_score, bool) or max_score < 0:
            continue
        if not description:
            continue
        result.append({
            "id": criterion_id,
            "name": name,
            "description": description,
            "max_score": float(max_score),
        })
    return result


def validate_advisory(
    payload: dict, criteria: list[dict], answer: str,
    dependencies: list[dict] | None = None, word_count_min: int | None = None,
) -> dict:
    expected = {item["id"]: item for item in criteria}
    received = payload.get("criteria")
    if not isinstance(received, list):
        raise ValueError("AI response has no criteria array")
    by_id = {}
    for item in received:
        if not isinstance(item, dict):
            raise ValueError("Criterion advisory must be an object")
        criterion_id = str(item.get("criterion_id") or "")
        if criterion_id not in expected or criterion_id in by_id:
            raise ValueError("Unknown or duplicate criterion id")
        score = item.get("recommended_score")
        max_score = expected[criterion_id]["max_score"]
        if not isinstance(score, (int, float)) or isinstance(score, bool) or not 0 <= score <= max_score:
            raise ValueError(f"Invalid recommended score for {criterion_id}")
        evidence = str(item.get("evidence") or "").strip()
        rationale = str(item.get("rationale") or "").strip()
        if evidence and normalize(evidence) not in normalize(answer):
            raise ValueError(f"Evidence is not an exact excerpt from the student's answer: {criterion_id}")
        if not rationale:
            raise ValueError(f"Missing rationale for {criterion_id}")
        by_id[criterion_id] = {
            "criterion_id": criterion_id,
            "criterion_name": expected[criterion_id]["name"],
            "recommended_score": float(score),
            "max_score": max_score,
            "evidence": evidence,
            "rationale": rationale,
        }
    if set(by_id) != set(expected):
        raise ValueError("AI response did not assess every rubric criterion exactly once")
    ordered = [by_id[item["id"]] for item in criteria]
    overrides = []
    if isinstance(word_count_min, int) and word_count_min > 0:
        normalized_answer = re.sub(
            r"\b(?:[А-ЯЁ]\.\s*){1,2}([А-ЯЁ][а-яё-]+)",
            r"\1",
            answer,
        )
        word_count = len(re.findall(r"[A-Za-zА-Яа-яЁё]+(?:[-‑][A-Za-zА-Яа-яЁё]+)*", normalized_answer))
        if word_count < word_count_min:
            for criterion in ordered:
                criterion["recommended_score"] = 0.0
                criterion["rationale"] = (
                    f"Автоматическое правило объёма: {word_count} слов при минимуме "
                    f"{word_count_min}; все критерии обнулены согласно рубрике."
                )
            overrides.append({"rule": "minimum_word_count", "word_count": word_count, "minimum": word_count_min})

    by_id = {item["criterion_id"]: item for item in ordered}
    for dependency in dependencies or []:
        if not isinstance(dependency, dict):
            continue
        condition = dependency.get("when", {})
        if not isinstance(condition, dict):
            continue
        matches = False
        source_id = str(condition.get("criterion_id") or "")
        if source_id and source_id in by_id:
            source_score = by_id[source_id]["recommended_score"]
            if "equals" in condition:
                matches = source_score == condition["equals"]
            elif "lte" in condition:
                matches = source_score <= condition["lte"]
        sum_ids = condition.get("sum_criteria")
        if isinstance(sum_ids, list) and sum_ids and all(str(item) in by_id for item in sum_ids):
            matches = sum(by_id[str(item)]["recommended_score"] for item in sum_ids) <= condition.get("lte", -1)
        if matches:
            for criterion_id in dependency.get("force_zero", []):
                target = by_id.get(str(criterion_id))
                if target:
                    target["recommended_score"] = 0.0
                    target["rationale"] = "Обнулено зависимым критерием по официальному правилу оценивания."
            overrides.append({"rule": "criterion_dependency", "source": source_id or "sum"})

    total = sum(item["recommended_score"] for item in ordered)
    maximum = sum(item["max_score"] for item in ordered)
    return {
        "status": "provisional_ai_advisory",
        "advisory_only": True,
        "human_confirmation_required": True,
        "criteria": ordered,
        "recommended_total": total,
        "max_score": maximum,
        "overall_feedback": str(payload.get("overall_feedback") or "").strip(),
        "concerns": payload.get("concerns") if isinstance(payload.get("concerns"), list) else [],
        "rule_overrides": overrides,
    }


def response_schema() -> dict:
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["criteria", "overall_feedback", "concerns"],
        "properties": {
            "criteria": {
                "type": "array",
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["criterion_id", "recommended_score", "evidence", "rationale"],
                    "properties": {
                        "criterion_id": {"type": "string"},
                        "recommended_score": {"type": "number"},
                        "evidence": {"type": "string"},
                        "rationale": {"type": "string"},
                    },
                },
            },
            "overall_feedback": {"type": "string"},
            "concerns": {"type": "array", "items": {"type": "string"}},
        },
    }


def call_model(
    task_text: str, answer: str, criteria: list[dict], *, api_key: str, model: str,
    rubric_context: str = "", global_rules: list[str] | None = None,
) -> dict:
    instructions = (
        "Ты помощник преподавателя ЕГЭ. Оцени ответ только как предварительную рекомендацию "
        "по переданным критериям. Не добавляй критерии и не меняй их максимальные баллы. "
        "Для каждого критерия укажи score и rationale. Evidence должен быть дословной короткой "
        "цитатой из ответа ученика; если подтверждающей цитаты нет, оставь evidence пустым. "
        "Не додумывай отсутствующие факты. Не выдавай итоговую оценку за подтверждённую."
    )
    user_input = {
        "task": task_text,
        "student_answer": answer,
        "official_rubric": criteria,
        "rubric_context": rubric_context,
        "global_rules": global_rules or [],
    }
    response = httpx.post(
        API_URL,
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        json={
            "model": model,
            "instructions": instructions,
            "input": json.dumps(user_input, ensure_ascii=False),
            "text": {
                "format": {
                    "type": "json_schema",
                    "name": "rubric_advisory",
                    "strict": True,
                    "schema": response_schema(),
                }
            },
        },
        timeout=httpx.Timeout(90.0, connect=10.0),
    )
    response.raise_for_status()
    data = response.json()
    for output in data.get("output", []):
        if output.get("type") != "message":
            continue
        for content in output.get("content", []):
            if content.get("type") == "output_text":
                return json.loads(content.get("text", "{}"))
    raise ValueError("Responses API returned no structured output_text")


def load_candidates(db_path: Path, limit: int) -> list[dict]:
    with sqlite3.connect(db_path) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            """
            SELECT a.id AS attempt_id, a.submitted_answer, t.question,
                   t.task_type, t.checking_config_json
            FROM task_attempts a
            JOIN tasks t ON t.id = a.task_id
            WHERE a.status = 'pending_review'
            ORDER BY a.created_at, a.id
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
    candidates = []
    for row in rows:
        try:
            config = json.loads(row["checking_config_json"] or "{}")
        except json.JSONDecodeError:
            continue
        grading = config.get("grading", {}) if isinstance(config, dict) else {}
        if row["task_type"] != "long_text" and not (
            isinstance(grading, dict) and grading.get("mode") == "manual"
        ):
            continue
        criteria = criteria_from_config(config)
        if criteria:
            candidates.append({
                "attempt_id": row["attempt_id"],
                "task": row["question"],
                "answer": row["submitted_answer"],
                "criteria": criteria,
                "rubric_context": str(config.get("rubric_context") or ""),
                "global_rules": config.get("global_rules") if isinstance(config.get("global_rules"), list) else [],
                "score_dependencies": config.get("score_dependencies") if isinstance(config.get("score_dependencies"), list) else [],
                "word_count_min": config.get("word_count_min"),
            })
    return candidates


def run_advisory(db_path: Path, output_path: Path, *, send_to_api: bool, limit: int = 20) -> dict:
    candidates = load_candidates(db_path, limit)
    report = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "status": "dry_run" if not send_to_api else "completed",
        "advisory_only": True,
        "human_confirmation_required": True,
        "sqlite_modified": False,
        "candidate_count": len(candidates),
        "results": [],
    }
    if not send_to_api:
        report["results"] = [
            {"attempt_id": item["attempt_id"], "status": "not_sent", "criteria_count": len(item["criteria"])}
            for item in candidates
        ]
    else:
        api_key = os.environ.get("OPENAI_API_KEY", "").strip()
        model = os.environ.get("OPENAI_MODEL", "").strip()
        if not api_key or not model:
            raise RuntimeError("Set OPENAI_API_KEY and OPENAI_MODEL before --send-to-api")
        for item in candidates:
            try:
                raw = call_model(
                    item["task"], item["answer"], item["criteria"],
                    api_key=api_key, model=model,
                    rubric_context=item["rubric_context"],
                    global_rules=item["global_rules"],
                )
                advisory = validate_advisory(
                    raw, item["criteria"], item["answer"],
                    dependencies=item["score_dependencies"],
                    word_count_min=item["word_count_min"],
                )
                report["results"].append({"attempt_id": item["attempt_id"], **advisory})
            except Exception as exc:
                report["results"].append({
                    "attempt_id": item["attempt_id"],
                    "status": "advisory_failed",
                    "error": str(exc)[:500],
                    "human_confirmation_required": True,
                })
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate non-final AI rubric advice for pending long answers.")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    parser.add_argument("--output", type=Path, default=Path("data/bank/ai_rubric_advisory.json"))
    parser.add_argument("--limit", type=int, default=20)
    parser.add_argument("--send-to-api", action="store_true", help="Explicitly send selected student answers to OpenAI Responses API.")
    args = parser.parse_args()
    if args.limit < 1 or args.limit > 100:
        parser.error("--limit must be between 1 and 100")
    report = run_advisory(args.db, args.output, send_to_api=args.send_to_api, limit=args.limit)
    print(json.dumps({k: v for k, v in report.items() if k != "results"}, ensure_ascii=False, indent=2))
    print(f"Saved advisory report: {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
