"""Download official FIPI EGE-2027 specification archives without importing tasks.

The archives are saved outside the repository by default. Only PDF files are
extracted; no question bank content or SQLite database is modified.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import time
import zipfile
from pathlib import Path, PurePosixPath
from urllib.parse import urlparse

import httpx
import truststore

truststore.inject_into_ssl()

ROOT = Path(__file__).resolve().parents[1]
ARCHIVES = {
    "mathematics": "https://doc.fipi.ru/ege/demoversii-specifikacii-kodifikatory/2027/ma_11_2027.zip",
    "literature": "https://doc.fipi.ru/ege/demoversii-specifikacii-kodifikatory/2027/li_11_2027.zip",
}
MAX_ARCHIVE_BYTES = 30 * 1024 * 1024
MAX_PDF_BYTES = 20 * 1024 * 1024


def _safe_pdf_name(name: str) -> str | None:
    path = PurePosixPath(name.replace("\\\\", "/"))
    if path.is_absolute() or ".." in path.parts:
        return None
    if path.suffix.casefold() != ".pdf":
        return None
    cleaned = re.sub(r"[^A-Za-zА-Яа-яЁё0-9._ -]+", "_", path.name).strip(" .")
    return cleaned or None


def download_archive(client: httpx.Client, url: str, destination: Path) -> dict:
    parsed = urlparse(url)
    if parsed.scheme != "https" or parsed.hostname != "doc.fipi.ru":
        raise ValueError(f"Недопустимый источник архива: {url}")
    response = client.get(url)
    response.raise_for_status()
    data = response.content
    if not data or len(data) > MAX_ARCHIVE_BYTES:
        raise ValueError(f"Размер архива вне допустимого диапазона: {len(data)} байт")
    if not data.startswith(b"PK\\x03\\x04"):
        raise ValueError("Источник не вернул ZIP-архив ФИПИ.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(data)
    return {"url": url, "archive": destination.name, "bytes": len(data),
            "sha256": hashlib.sha256(data).hexdigest()}


def extract_pdfs(archive_path: Path, output_dir: Path) -> list[dict]:
    extracted: list[dict] = []
    output_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive_path) as archive:
        for member in archive.infolist():
            safe_name = _safe_pdf_name(member.filename)
            if not safe_name or member.is_dir():
                continue
            if member.file_size <= 0 or member.file_size > MAX_PDF_BYTES:
                continue
            target = output_dir / safe_name
            # Avoid overwriting a different PDF with the same basename.
            if target.exists():
                stem, suffix = target.stem, target.suffix
                target = output_dir / f"{stem}_{hashlib.sha256(member.filename.encode()).hexdigest()[:8]}{suffix}"
            payload = archive.read(member)
            if not payload.startswith(b"%PDF-"):
                continue
            target.write_bytes(payload)
            extracted.append({
                "archive_member": member.filename,
                "file": target.name,
                "bytes": len(payload),
                "sha256": hashlib.sha256(payload).hexdigest(),
            })
    return extracted


def main() -> int:
    parser = argparse.ArgumentParser(description="Скачать спецификации ФИПИ ЕГЭ-2027.")
    parser.add_argument("--output", type=Path,
                        default=Path(__import__("tempfile").gettempdir()) / "vishy-ball-fipi-2027")
    parser.add_argument("--subjects", choices=("all", "mathematics", "literature"), default="all")
    args = parser.parse_args()
    selected = ARCHIVES if args.subjects == "all" else {args.subjects: ARCHIVES[args.subjects]}
    manifest = {"exam_year": 2027, "source": "FIPI official archives",
                "output_directory": str(args.output.resolve()), "archives": {}}
    with httpx.Client(timeout=45.0, follow_redirects=True,
                      headers={"User-Agent": "VishyBall-EGE-Preparation/1.0"}) as client:
        for name, url in selected.items():
            archive_path = args.output / "archives" / f"{name}_2027.zip"
            try:
                info = download_archive(client, url, archive_path)
                pdfs = extract_pdfs(archive_path, args.output / name)
                info["pdfs"] = pdfs
                info["status"] = "ok" if pdfs else "no_pdf_extracted"
            except (httpx.HTTPError, OSError, ValueError, zipfile.BadZipFile) as exc:
                info = {"url": url, "status": "error", "error": str(exc)}
            manifest["archives"][name] = info
            print(f"{name}: {info['status']} ({len(info.get('pdfs', []))} PDF)")
            time.sleep(1.0)
    args.output.mkdir(parents=True, exist_ok=True)
    manifest_path = args.output / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Манифест: {manifest_path}")
    return 0 if all(item.get("status") == "ok" for item in manifest["archives"].values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
