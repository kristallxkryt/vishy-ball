"""Extract searchable text from downloaded official FIPI specification PDFs.

All outputs stay in the selected local output folder; this script does not read
or modify the project database and does not export the open task bank.
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

from pypdf import PdfReader


def extract_pdf(pdf_path: Path) -> dict:
    reader = PdfReader(str(pdf_path))
    pages = []
    for page_number, page in enumerate(reader.pages, start=1):
        text = page.extract_text(extraction_mode="layout") or ""
        if not text.strip():
            # Some official PDFs contain rotated text blocks that layout mode skips.
            text = page.extract_text() or ""
        text = re.sub(r"[ \t]+", " ", text)
        text = re.sub(r"\n{3,}", "\n\n", text).strip()
        if text:
            pages.append({"page": page_number, "text": text})
    return {
        "file": pdf_path.name,
        "pages_total": len(reader.pages),
        "pages_with_text": len(pages),
        "pages": pages,
    }



def build_text_report(input_dir: Path, manifest: dict) -> dict:
    results = []
    for subject, archive in manifest.get("archives", {}).items():
        if archive.get("status") != "ok":
            continue
        for item in archive.get("pdfs", []):
            pdf_path = input_dir / subject / item["file"]
            if not pdf_path.is_file():
                results.append({"subject": subject, "file": item["file"], "status": "missing"})
                continue
            try:
                extracted = extract_pdf(pdf_path)
                extracted["subject"] = subject
                extracted["archive_url"] = archive.get("url")
                extracted["archive_sha256"] = archive.get("sha256")
                extracted["archive_member"] = item.get("archive_member")
                extracted["pdf_sha256"] = item.get("sha256")
                extracted["status"] = "ok" if extracted["pages_with_text"] else "scanned_or_empty"
                results.append(extracted)
            except Exception as exc:
                results.append({"subject": subject, "file": item["file"], "status": "error", "error": str(exc)})
    return {
        "schema_version": 1,
        "exam_year": manifest.get("exam_year"),
        "source": "official FIPI specification archives",
        "contains_open_bank_tasks": False,
        "documents": results,
    }



def main() -> int:
    parser = argparse.ArgumentParser(description="Извлечь текст из PDF-спецификаций ФИПИ.")
    parser.add_argument(
        "--input",
        type=Path,
        default=Path(__import__("tempfile").gettempdir()) / "vishy-ball-fipi-2027",
    )
    args = parser.parse_args()
    manifest_path = args.input / "manifest.json"
    if not manifest_path.exists():
        parser.error(f"Не найден манифест: {manifest_path}. Сначала запустите загрузчик.")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    report = build_text_report(args.input, manifest)
    output_path = args.input / "specification_text_report.json"
    output_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Обработано PDF: {len(report['documents'])}")
    print(f"Страниц с текстом: {sum(item.get('pages_with_text', 0) for item in report['documents'])}")
    print(f"Отчёт: {output_path}")
    failed = any(item.get("status") in {"error", "missing"} for item in report['documents'])
    return 1 if not report['documents'] or failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
