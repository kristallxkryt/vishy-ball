"""Audit the local official EGE structure before importing task-bank data."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PATH = ROOT / "data" / "bank" / "exam_structure_2027.json"
EXPECTED_SUBJECTS = {
    "russian", "math-basic", "math-profile", "informatics", "physics",
    "chemistry", "biology", "history", "social-studies", "literature",
    "geography", "english", "german", "french", "spanish", "chinese",
}
KES_PATTERN = re.compile(r"(?<!\d)(\d{1,2}(?:\.\d{1,2}){1,2})(?!\d)")


def audit_structure(payload: dict) -> tuple[list[str], list[dict]]:
    errors: list[str] = []
    reports: list[dict] = []
    subjects = payload.get("subjects")
    if not isinstance(subjects, dict):
        return ["В структуре отсутствует объект subjects."], reports

    missing = sorted(EXPECTED_SUBJECTS - set(subjects))
    extra = sorted(set(subjects) - EXPECTED_SUBJECTS)
    if missing:
        errors.append("Отсутствуют предметы: " + ", ".join(missing))
    if extra:
        errors.append("Неизвестные коды предметов: " + ", ".join(extra))

    for code in sorted(EXPECTED_SUBJECTS & set(subjects)):
        subject = subjects[code]
        if not isinstance(subject, dict):
            errors.append(f"{code}: описание предмета должно быть объектом.")
            continue
        source_url = (
            subject.get("source_url")
            or subject.get("source")
            or subject.get("source_index_url")
            or payload.get("source_index")
            or payload.get("source")
        )
        parsed_source = urlparse(str(source_url or ""))
        if (
            parsed_source.scheme != "https"
            or parsed_source.hostname not in {"fipi.ru", "www.fipi.ru", "doc.fipi.ru"}
        ):
            errors.append(f"{code}: отсутствует подтверждённая ссылка на официальный источник ФИПИ.")
        if code != "russian" and parsed_source.path.endswith("/ru_11_2027.zip"):
            errors.append(f"{code}: ссылка ведёт на архив русского языка, а не на документы предмета.")

        groups = subject.get("exam_numbers")
        if not isinstance(groups, list) or not groups:
            errors.append(f"{code}: отсутствует непустой exam_numbers.")
            continue

        seen_numbers: set[int] = set()
        code_targets: dict[str, set[int]] = {}
        valid_groups = 0
        topic_count = 0
        for index, group in enumerate(groups):
            if not isinstance(group, dict):
                errors.append(f"{code}: элемент exam_numbers[{index}] не является объектом.")
                continue
            number = group.get("exam_number")
            if not isinstance(number, int) or isinstance(number, bool) or not 1 <= number <= 99:
                errors.append(f"{code}: некорректный exam_number в позиции {index}.")
                continue
            if number in seen_numbers:
                errors.append(f"{code}: повторяется номер задания ЕГЭ {number}.")
            seen_numbers.add(number)
            title = group.get("title")
            if not isinstance(title, str) or not title.strip():
                errors.append(f"{code}, задание {number}: отсутствует название позиции.")
            topics = group.get("topics")
            if not isinstance(topics, list) or not topics:
                errors.append(f"{code}, задание {number}: отсутствуют темы.")
                continue
            valid_groups += 1
            for topic in topics:
                if not isinstance(topic, str) or not topic.strip():
                    errors.append(f"{code}, задание {number}: пустая или некорректная тема.")
                    continue
                topic_count += 1
                for kes_code in set(KES_PATTERN.findall(topic)):
                    code_targets.setdefault(kes_code, set()).add(number)
            explicit_codes = group.get("kes_codes", [])
            if explicit_codes is not None and not isinstance(explicit_codes, list):
                errors.append(f"{code}, задание {number}: kes_codes должен быть списком.")
            elif isinstance(explicit_codes, list):
                for value in explicit_codes:
                    codes = KES_PATTERN.findall(str(value))
                    if not codes:
                        errors.append(f"{code}, задание {number}: некорректный код КЭС {value!r}.")
                    for kes_code in codes:
                        code_targets.setdefault(kes_code, set()).add(number)

        if seen_numbers:
            expected_numbers = set(range(1, max(seen_numbers) + 1))
            missing_numbers = sorted(expected_numbers - seen_numbers)
            if missing_numbers:
                errors.append(
                    f"{code}: пропущены номера заданий {', '.join(map(str, missing_numbers))}."
                )

        unique_codes = sum(1 for targets in code_targets.values() if len(targets) == 1)
        ambiguous_codes = sum(1 for targets in code_targets.values() if len(targets) > 1)
        reports.append({
            "subject": code,
            "exam_numbers": valid_groups,
            "topics": topic_count,
            "kes_codes": len(code_targets),
            "unique_kes_codes": unique_codes,
            "ambiguous_kes_codes": ambiguous_codes,
        })

    return errors, reports


def main() -> int:
    parser = argparse.ArgumentParser(description="Проверка структуры ЕГЭ по 16 предметам.")
    parser.add_argument("--structure", default=str(DEFAULT_PATH), help="Путь к exam_structure_2027.json.")
    args = parser.parse_args()
    path = Path(args.structure)
    if not path.exists():
        print(f"Файл структуры не найден: {path}", file=sys.stderr)
        return 2
    payload = json.loads(path.read_text(encoding="utf-8"))
    errors, reports = audit_structure(payload)

    print("АУДИТ СТРУКТУРЫ ЕГЭ")
    print(f"Предметов проверено: {len(reports)}/{len(EXPECTED_SUBJECTS)}")
    print("Предмет | Номеров | Тем | КЭС-кодов | Однозначных | Неоднозначных")
    for row in reports:
        print(
            f"{row['subject']} | {row['exam_numbers']} | {row['topics']} | "
            f"{row['kes_codes']} | {row['unique_kes_codes']} | "
            f"{row['ambiguous_kes_codes']}"
        )
    if errors:
        print(f"\nОшибок структуры: {len(errors)}")
        for error in errors:
            print(f"- {error}")
        return 1
    print("\nКритических ошибок структуры не обнаружено.")
    print("Нулевое количество КЭС-кодов — диагностическое ограничение источника, не ошибка.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
