"""Download official FIPI EGE-2027 specification archives (no task import)."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import tempfile
import time
import zipfile
from pathlib import Path, PurePosixPath
from urllib.parse import urlparse

import httpx
import truststore

truststore.inject_into_ssl()

ARCHIVES = {
    "russian": "https://doc.fipi.ru/ege/demoversii-specifikacii-kodifikatory/2027/ru_11_2027.zip",
    "math-basic": "https://doc.fipi.ru/ege/demoversii-specifikacii-kodifikatory/2027/ma_11_2027.zip",
    "math-profile": "https://doc.fipi.ru/ege/demoversii-specifikacii-kodifikatory/2027/ma_11_2027.zip",
    "physics": "https://doc.fipi.ru/ege/demoversii-specifikacii-kodifikatory/2027/fi_11_2027.zip",
    "chemistry": "https://doc.fipi.ru/ege/demoversii-specifikacii-kodifikatory/2027/hi_11_2027.zip",
    "informatics": "https://doc.fipi.ru/ege/demoversii-specifikacii-kodifikatory/2027/inf_11_2027.zip",
    "biology": "https://doc.fipi.ru/ege/demoversii-specifikacii-kodifikatory/2027/bi_11_2027.zip",
    "history": "https://doc.fipi.ru/ege/demoversii-specifikacii-kodifikatory/2027/is_11_2027.zip",
    "geography": "https://doc.fipi.ru/ege/demoversii-specifikacii-kodifikatory/2027/gg_11_2027.zip",
    "social-studies": "https://doc.fipi.ru/ege/demoversii-specifikacii-kodifikatory/2027/ob_11_2027.zip",
    "literature": "https://doc.fipi.ru/ege/demoversii-specifikacii-kodifikatory/2027/li_11_2027.zip",
    "english": "https://doc.fipi.ru/ege/demoversii-specifikacii-kodifikatory/2027/aya_11_2027.zip",
    "german": "https://doc.fipi.ru/ege/demoversii-specifikacii-kodifikatory/2027/nya_11_2027.zip",
    "french": "https://doc.fipi.ru/ege/demoversii-specifikacii-kodifikatory/2027/fya_11_2027.zip",
    "spanish": "https://doc.fipi.ru/ege/demoversii-specifikacii-kodifikatory/2027/iya_11_2027.zip",
    "chinese": "https://doc.fipi.ru/ege/demoversii-specifikacii-kodifikatory/2027/kya_11_2027.zip",
}
MAX_ARCHIVE_BYTES = 120 * 1024 * 1024
MAX_PDF_BYTES = 20 * 1024 * 1024
MAX_TOTAL_EXTRACTED_BYTES = 100 * 1024 * 1024


def _safe_pdf_name(name: str) -> str | None:
    normalized = name.replace("\\", "/")
    path = PurePosixPath(normalized)
    if path.is_absolute() or ".." in path.parts or path.suffix.casefold() != ".pdf":
        return None
    cleaned = re.sub(r"[^A-Za-zА-Яа-яЁё0-9._ -]+", "_", path.name).strip(" .")
    return cleaned or None


def download_archive(client: httpx.Client, url: str, destination: Path) -> dict:
    parsed = urlparse(url)
    if parsed.scheme != "https" or parsed.hostname != "doc.fipi.ru":
        raise ValueError(f"Недопустимый источник архива: {url}")
    with client.stream("GET", url) as response:
        response.raise_for_status()
        final = urlparse(str(response.url))
        if final.scheme != "https" or final.hostname != "doc.fipi.ru":
            raise ValueError(f"Недопустимый адрес перенаправления: {response.url}")
        chunks = []
        total = 0
        digest = hashlib.sha256()
        for chunk in response.iter_bytes():
            total += len(chunk)
            if total > MAX_ARCHIVE_BYTES:
                raise ValueError(f"Архив превышает допустимый размер {MAX_ARCHIVE_BYTES // (1024 * 1024)} МБ.")
            chunks.append(chunk)
            digest.update(chunk)
    data = b"".join(chunks)
    if not data.startswith(b"PK\x03\x04"):
        raise ValueError("Источник не вернул ZIP-архив ФИПИ.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(data)
    return {"url": url, "archive": destination.name, "bytes": total, "sha256": digest.hexdigest()}


def _is_specification_document(name: str) -> bool:
    basename = PurePosixPath(name.replace("\\", "/")).name.casefold()
    markers = ("спец", "кодиф", "spec", "codif")
    return any(marker in basename for marker in markers)


def extract_pdfs(archive_path: Path, output_dir: Path) -> list[dict]:
    extracted = []
    total_extracted = 0
    output_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive_path) as archive:
        for member in archive.infolist():
            safe_name = _safe_pdf_name(member.filename)
            if (
                not safe_name
                or member.is_dir()
                or not _is_specification_document(member.filename)
                or not 0 < member.file_size <= MAX_PDF_BYTES
            ):
                continue
            payload = archive.read(member)
            if not payload.startswith(b"%PDF-"):
                continue
            if total_extracted + len(payload) > MAX_TOTAL_EXTRACTED_BYTES:
                break
            total_extracted += len(payload)
            target = output_dir / safe_name
            if target.exists() and target.read_bytes() != payload:
                suffix = hashlib.sha256(
                    (member.filename + hashlib.sha256(payload).hexdigest()).encode("utf-8")
                ).hexdigest()[:10]
                target = output_dir / f"{target.stem}_{suffix}{target.suffix}"
            if not target.exists():
                target.write_bytes(payload)
            extracted.append({
                "archive_member": member.filename,
                "file": target.name,
                "bytes": len(payload),
                "sha256": hashlib.sha256(payload).hexdigest(),
            })
    return extracted


def main() -> int:
    parser = argparse.ArgumentParser(description="Скачать официальные спецификации ФИПИ ЕГЭ-2027.")
    parser.add_argument("--output", type=Path, default=Path(tempfile.gettempdir()) / "vishy-ball-fipi-2027")
    parser.add_argument("--subjects", choices=("all", *ARCHIVES.keys()), default="all")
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
                info.update({"pdfs": pdfs, "status": "ok" if pdfs else "no_pdf_extracted"})
            except (httpx.HTTPError, OSError, ValueError, zipfile.BadZipFile) as exc:
                info = {"url": url, "status": "error", "error": str(exc)}
            manifest["archives"][name] = info
            print(f"{name}: {info['status']} ({len(info.get('pdfs', []))} PDF)")
            if info.get("error"):
                print(f"  Download error: {info['error']}")
            time.sleep(1)
    args.output.mkdir(parents=True, exist_ok=True)
    manifest_path = args.output / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Манифест: {manifest_path}")
    return 0 if all(item.get("status") == "ok" for item in manifest["archives"].values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
