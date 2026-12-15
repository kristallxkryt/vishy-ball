"""Create an evidence-only position index from extracted FIPI specification PDFs.

This tool does not classify open-bank qids. It records explicit mentions of
numbered exam tasks with their document/page context for later safe matching.
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from collections import defaultdict

POSITION_PATTERNS = (
    re.compile(r"\b(?:задани(?:е|я|ю|ем|и)\s*(?:№\s*)|номер\s+задани[яе]\s*(?:№\s*)?)(\d{1,2})\b", re.IGNORECASE),
    re.compile(r"\bпозици[яиюи]\s+(?:в\s+КИМ\s*)?(\d{1,2})\b", re.IGNORECASE),
)


def find_position_evidence(text: str) -> list[dict]:
    found = []
    for pattern in POSITION_PATTERNS:
        for match in pattern.finditer(text):
            number = int(match.group(1))
            if not 1 <= number <= 60:
                continue
            start = max(0, match.start() - 180)
            end = min(len(text), match.end() + 260)
            found.append({
                "exam_number": number,
                "matched_phrase": match.group(0),
                "context": text[start:end].strip(),
                "offset": match.start(),
            })
    unique = {}
    for item in found:
        key = (item["exam_number"], item["offset"])
        unique[key] = item
    return sorted(unique.values(), key=lambda item: item["offset"])


def build_report(text_report: dict, structure: dict) -> dict:
    documents = []
    for document in text_report.get("documents", []):
        subject = document.get("subject", "")
        pages = []
        by_number = defaultdict(list)
        for page in document.get("pages", []):
            evidence = find_position_evidence(page.get("text", ""))
            for item in evidence:
                by_number[item["exam_number"]].append({
                    "page": page.get("page"),
                    "matched_phrase": item["matched_phrase"],
                    "context": item["context"],
                })
        catalog = structure.get("subjects", {}).get(subject, {}).get("exam_numbers", [])
        allowed = {
            int(group["exam_number"]): group
            for group in catalog
            if isinstance(group, dict) and str(group.get("exam_number", "")).isdigit()
        }
        for number, matches in sorted(by_number.items()):
            group = allowed.get(number)
            pages.append({
                "exam_number": number,
                "official_catalog_match": bool(group),
                "official_title": group.get("title") if group else None,
                "evidence_count": len(matches),
                "evidence": matches,
                "status": "evidence_found_needs_qid_match" if group else "number_not_in_catalog",
            })
        documents.append({
            "subject": subject,
            "file": document.get("file"),
            "pages_total": document.get("pages_total"),
            "pages_with_text": document.get("pages_with_text"),
            "positions": pages,
            "positions_found": len(pages),
        })
    return {
        "schema_version": 1,
        "exam_year": text_report.get("exam_year"),
        "purpose": "evidence_only_no_open_bank_qid_classification",
        "automatic_qid_mapping": False,
        "documents": documents,
        "warning": "Position mentions are evidence only. They are not sufficient to assign a task-bank qid without a verified link.",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Собрать доказательства номеров заданий из спецификаций ФИПИ.")
    parser.add_argument("--input", type=Path, default=Path(__import__("tempfile").gettempdir()) / "vishy-ball-fipi-2027")
    parser.add_argument("--structure", type=Path, default=Path(__file__).resolve().parents[1] / "data/bank/exam_structure_2027.json")
    args = parser.parse_args()
    text_path = args.input / "specification_text_report.json"
    if not text_path.is_file():
        parser.error(f"Не найден файл {text_path}; сначала выполните extract_fipi_spec_text.py")
    report = build_report(
        json.loads(text_path.read_text(encoding="utf-8")),
        json.loads(args.structure.read_text(encoding="utf-8")),
    )
    output_path = args.input / "position_evidence_report.json"
    output_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Документов: {len(report['documents'])}")
    print(f"Упоминаний позиций: {sum(item['positions_found'] for item in report['documents'])}")
    print(f"Отчёт: {output_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
