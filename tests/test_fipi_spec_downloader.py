from __future__ import annotations

import hashlib
import zipfile

import pytest

from scripts.download_fipi_specs_2027 import (
    ARCHIVES,
    _is_specification_document,
    _safe_pdf_name,
    download_archive,
    extract_pdfs,
)


def test_safe_pdf_name_rejects_traversal_and_non_pdf():
    assert _safe_pdf_name("../outside.pdf") is None
    assert _safe_pdf_name("folder\\\\..\\\\outside.pdf") is None
    assert _safe_pdf_name("/absolute/file.pdf") is None
    assert _safe_pdf_name("notes.txt") is None
    assert _safe_pdf_name("docs/specification.pdf") == "specification.pdf"
    assert _is_specification_document("МА-11 ЕГЭ 2027 СПЕЦ.pdf")
    assert _is_specification_document("ЛИ-11 ЕГЭ 2027 КОДИФ.pdf")
    assert not _is_specification_document("МА-11 ЕГЭ 2027 ДЕМО.pdf")


def test_extract_pdfs_extracts_only_valid_specification_pdfs(tmp_path):
    archive_path = tmp_path / "specs.zip"
    payload = b"%PDF-1.7\\nminimal test pdf"
    with zipfile.ZipFile(archive_path, "w") as archive:
        archive.writestr("docs/specification.pdf", payload)
        archive.writestr("../escape.pdf", payload)
        archive.writestr("not-a-pdf.pdf", b"not a pdf")
        archive.writestr("readme.txt", b"ignore")
        archive.writestr("МА-11 ЕГЭ 2027 ДЕМО.pdf", payload)

    output = tmp_path / "extracted"
    files = extract_pdfs(archive_path, output)

    assert len(files) == 1
    assert files[0]["archive_member"] == "docs/specification.pdf"
    assert (output / "specification.pdf").read_bytes() == payload
    assert not (tmp_path / "escape.pdf").exists()


def test_extract_pdfs_does_not_overwrite_duplicate_basenames(tmp_path):
    archive_path = tmp_path / "duplicates.zip"
    first, second = b"%PDF-1.4\\nfirst", b"%PDF-1.4\\nsecond"
    with zipfile.ZipFile(archive_path, "w") as archive:
        archive.writestr("a/СПЕЦ.pdf", first)
        archive.writestr("b/СПЕЦ.pdf", second)

    output = tmp_path / "out"
    files = extract_pdfs(archive_path, output)

    assert len(files) == 2
    assert len({item["file"] for item in files}) == 2
    assert sorted(item.read_bytes() for item in output.glob("*.pdf")) == sorted([first, second])


def test_download_archive_rejects_non_fipi_hosts_before_network_access(tmp_path):
    class NeverCalledClient:
        def stream(self, *args, **kwargs):
            raise AssertionError("Network client must not be called")

    with pytest.raises(ValueError, match="Недопустимый источник"):
        download_archive(NeverCalledClient(), "https://example.com/archive.zip", tmp_path / "archive.zip")


def test_download_archive_rejects_redirects_outside_fipi(tmp_path):
    class FakeResponse:
        url = "https://evil.example/archive.zip"

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def raise_for_status(self):
            return None

        def iter_bytes(self):
            yield bytes((80, 75, 3, 4)) + b"payload"

    class FakeClient:
        def stream(self, *args, **kwargs):
            return FakeResponse()

    with pytest.raises(ValueError, match="Недопустимый адрес перенаправления"):
        download_archive(FakeClient(), "https://doc.fipi.ru/archive.zip", tmp_path / "archive.zip")
    assert not (tmp_path / "archive.zip").exists()


def test_download_archive_saves_bytes_and_sha256(tmp_path):
    payload = bytes((80, 75, 3, 4)) + b"test archive payload"

    class FakeResponse:
        url = "https://doc.fipi.ru/archive.zip"

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def raise_for_status(self):
            return None

        def iter_bytes(self):
            yield payload[:8]
            yield payload[8:]

    class FakeClient:
        def stream(self, *args, **kwargs):
            return FakeResponse()

    target = tmp_path / "archives" / "specs.zip"
    result = download_archive(FakeClient(), "https://doc.fipi.ru/archive.zip", target)

    assert target.read_bytes() == payload
    assert result["bytes"] == len(payload)
    assert result["sha256"] == hashlib.sha256(payload).hexdigest()


def test_position_analyzer_requires_explicit_exam_position_phrase():
    from scripts.analyze_fipi_spec_positions import find_position_evidence

    result = find_position_evidence("Задание № 16. Пунктуация. Номер задания 17 — обособленные члены.")
    assert [item["exam_number"] for item in result] == [16, 17]
    assert all(item["context"] for item in result)


def test_position_analyzer_does_not_turn_kes_code_into_exam_number():
    from scripts.analyze_fipi_spec_positions import find_position_evidence

    assert find_position_evidence("КЭС 6.2. Вероятность.") == []


def test_downloader_covers_all_fipi_subjects():
    expected = {
        "russian", "math-basic", "math-profile", "physics", "chemistry", "informatics",
        "biology", "history", "geography", "social-studies", "literature", "english",
        "german", "french", "spanish", "chinese",
    }
    assert set(ARCHIVES) == expected
    assert all(url.startswith("https://doc.fipi.ru/") for url in ARCHIVES.values())
