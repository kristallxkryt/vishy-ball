"""Validate the official EGE task structure before importing or seeding a bank."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STRUCTURE_PATH = ROOT / "data" / "bank" / "exam_structure_2027.json"


def validate_structure(payload: dict) -> list[str]:
    errors: list[str] = []
    subjects = payload.get("subjects")
    if not isinstance(subjects, dict) or not subjects:
        return ["В структуре отсутствует непустой объект subjects."]

    for code, subject in subjects.items():
        if not isinstance(subject, dict):
            errors.append(f"{code}: описание предмета должно быть объектом.")
            continue
        written = subject.get("exam_numbers")
        if not isinstance(written, list) or not written:
            errors.append(f"{code}: отсутствует список письменных заданий.")
            continue

        numbers: list[int] = []
        for item in written:
            if not isinstance(item, dict):
                errors.append(f"{code}: запись письменного задания должна быть объектом.")
                continue
            number = item.get("exam_number")
            if not isinstance(number, int) or isinstance(number, bool) or number < 1:
                errors.append(f"{code}: некорректный exam_number: {number!r}.")
                continue
            numbers.append(number)
            if not str(item.get("title", "")).strip():
                errors.append(f"{code} №{number}: отсутствует название.")
            topics = item.get("topics")
            if not isinstance(topics, list) or not topics or not all(
                isinstance(topic, str) and topic.strip() for topic in topics
            ):
                errors.append(f"{code} №{number}: отсутствуют корректные темы.")
            if item.get("answer_type") not in {"short", "extended", "matching", "single_choice", "multiple_choice", "ordering", "short_and_extended"}:
                errors.append(f"{code} №{number}: не задан допустимый answer_type.")

        if len(numbers) != len(set(numbers)):
            errors.append(f"{code}: повторяются номера письменных заданий.")
        if numbers and sorted(numbers) != list(range(1, max(numbers) + 1)):
            errors.append(f"{code}: письменная нумерация должна быть непрерывной с 1.")

        oral = subject.get("oral_exam_numbers", [])
        if not isinstance(oral, list):
            errors.append(f"{code}: oral_exam_numbers должен быть списком.")
            continue
        oral_numbers: list[int] = []
        for item in oral:
            if not isinstance(item, dict):
                errors.append(f"{code}: запись устного задания должна быть объектом.")
                continue
            number = item.get("oral_task_number")
            if not isinstance(number, int) or isinstance(number, bool) or number < 1:
                errors.append(f"{code}: некорректный oral_task_number: {number!r}.")
                continue
            oral_numbers.append(number)
            if item.get("part") != "oral":
                errors.append(f"{code}: устное задание {number} не помечено part=oral.")
            if not str(item.get("title", "")).strip():
                errors.append(f"{code}: устное задание {number} без названия.")
        if len(oral_numbers) != len(set(oral_numbers)):
            errors.append(f"{code}: повторяются номера устной части.")
        if oral_numbers and sorted(oral_numbers) != list(range(1, max(oral_numbers) + 1)):
            errors.append(f"{code}: устная нумерация должна быть непрерывной с 1.")

    return errors


def main() -> int:
    payload = json.loads(STRUCTURE_PATH.read_text(encoding="utf-8"))
    errors = validate_structure(payload)
    if errors:
        print("Ошибки структуры ЕГЭ:")
        for error in errors:
            print(f"- {error}")
        return 1
    print(f"Структура ЕГЭ-{payload.get('exam_year')} проверена: {len(payload['subjects'])} предметов.")
    for code, subject in payload["subjects"].items():
        print(f"- {subject.get('name', code)}: {len(subject['exam_numbers'])} письменных, {len(subject.get('oral_exam_numbers', []))} устных позиций")
    return 0


if __name__ == "__main__":
    sys.exit(main())
