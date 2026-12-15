"""Read-only diagnostic for FIPI classification metadata.

Fetches task metadata for selected subjects and writes no question text, answers,
media, or SQLite data. The report is intended to diagnose why official KIM
positions are not detected from the FIPI bank pages.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path
from tempfile import gettempdir

import httpx

import import_fipi_bank as importer


def _counter(values: list[str]) -> dict[str, int]:
    return dict(sorted(Counter(value for value in values if value).items()))


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Read-only FIPI metadata diagnostic; does not access SQLite."
    )
    parser.add_argument(
        "--subjects",
        default="math-basic,math-profile,literature",
        help="Comma-separated subject codes; defaults to the three unresolved subjects.",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=100,
        help="Maximum number of tasks per subject (1–5000).",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=2.0,
        help="Delay between FIPI pages in seconds (minimum 1).",
    )
    parser.add_argument(
        "--output",
        default=str(Path(gettempdir()) / "fipi-classification-diagnostic.json"),
        help="Local output JSON path. No task statements or answers are included.",
    )
    args = parser.parse_args()

    if not 1 <= args.limit <= 5000:
        parser.error("--limit must be between 1 and 5000.")
    if args.delay < 1:
        parser.error("--delay must be at least 1 second.")

    selected = [value.strip() for value in args.subjects.split(",") if value.strip()]
    unknown = [code for code in selected if code not in importer.SUBJECTS]
    if not selected or unknown:
        parser.error(f"Unknown or empty subject selection: {', '.join(unknown) or 'empty'}")
    if any(code in importer.ORAL_SUBJECTS for code in selected):
        parser.error("This diagnostic is for written-only subjects; oral subjects are excluded.")

    headers = {
        "User-Agent": "VysshiyBall-EGE-Study/1.0 (educational use)",
        "Accept-Language": "ru-RU,ru;q=0.9",
    }
    report: dict = {
        "schema_version": 1,
        "diagnostic": "fipi_classification_metadata_only",
        "database_accessed": False,
        "question_text_included": False,
        "answers_included": False,
        "media_included": False,
        "subjects": {},
    }

    with httpx.Client(
        base_url=importer.BASE_URL,
        headers=headers,
        timeout=60,
        follow_redirects=True,
        verify=True,
    ) as client:
        for code in selected:
            name, project = importer.SUBJECTS[code]
            print(f"{name}: запрашиваю метаданные до {args.limit} заданий…")
            tasks = importer._fetch_subject(client, project, args.limit, args.delay)
            written, _ = importer.split_oral_tasks(tasks, set())

            records = []
            all_kes: list[str] = []
            all_labels: list[str] = []
            detected = 0
            info_present = 0
            for task in written:
                kes = [str(value).strip() for value in task.get("kes", []) if str(value).strip()]
                rows = [
                    {
                        "label": str(row.get("label", "")).strip(),
                        "value": str(row.get("value", "")).strip(),
                    }
                    for row in task.get("fipi_info_rows", [])
                    if isinstance(row, dict)
                    and str(row.get("label", "")).strip()
                ]
                attrs = {
                    key: value
                    for key, value in task.get("fipi_block_attributes", {}).items()
                    if key.lower() in {
                        "data-exam-number",
                        "data-task-number",
                        "data-kim-number",
                        "data-position",
                        "aria-label",
                        "aria-describedby",
                    }
                }
                all_kes.extend(kes)
                all_labels.extend(row["label"] for row in rows)
                detected += int(task.get("exam_number") is not None)
                info_present += int(bool(task.get("fipi_info_present")))
                records.append({
                    "qid": str(task.get("qid", "")),
                    "answer_type": str(task.get("answer_type", "")),
                    "parser_exam_number": task.get("exam_number"),
                    "parser_exam_number_source": task.get("exam_number_source"),
                    "kes": kes,
                    "info_rows": rows,
                    "block_metadata_attributes": attrs,
                })

            report["subjects"][code] = {
                "name": name,
                "tasks_fetched": len(written),
                "tasks_with_info_block": info_present,
                "tasks_with_parser_exam_number": detected,
                "answer_type_counts": _counter(
                    [str(task.get("answer_type", "")).strip() for task in written]
                ),
                "kes_value_counts": _counter(all_kes),
                "info_label_counts": _counter(all_labels),
                "tasks": records,
            }
            print(
                f"  найдено: {len(written)}; info-блок: {info_present}; "
                f"номер распознан: {detected}."
            )

    output = Path(args.output).expanduser().resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"Диагностика сохранена: {output}")
    print("База SQLite не открывалась; тексты заданий, ответы и медиа не сохранялись.")


if __name__ == "__main__":
    main()
