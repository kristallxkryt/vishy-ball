from __future__ import annotations

import io
import zipfile

from scripts.download_fipi_specs_2027 import _safe_pdf_name, extract_pdfs


def test_safe_pdf_name_rejects_path_traversal_and_non_pdf():
    assert _safe_pdf_name("../outside.pdf") is None
    assert _safe_pdf_name("folder\\\\..\\\\outside.pdf") is None
    assert _safe_pdf_name("/absolute/file.pdf") is None
    assert _safe_pdf_name("notes.txt") is None
    assert _safe_pdf_name("docs/specification.pdf") == "specification.pdf"


def test_extract_pdfs_extracts_only_valid_bounded_pdf_files(tmp_path):
    archive_path = tmp_path / "specs.zip"
    pdf_payload = b"%PDF-1.7\\nminimal test pdf"
    with zipfile.ZipFile(archive_path, "w") as archive:
        archive.writestr("docs/specification.pdf", pdf_payload)
        archive.writestr("../escape.pdf", pdf_payload)
        archive.writestr("not-a-pdf.pdf", b"not a pdf")
        archive.writestr("readme.txt", b"ignore")
        archive.writestr("empty.pdf", b"")

    output = tmp_path / "extracted"
    files = extract_pdfs(archive_path, output)

    assert len(files) == 1
    assert files[0]["archive_member"] == "docs/specification.pdf"
    assert (output / "specification.pdf").read_bytes() == pdf_payload
    assert not (tmp_path / "escape.pdf").exists()


def test_extract_pdfs_does_not_overwrite_duplicate_basenames(tmp_path):
    archive_path = tmp_path / "duplicates.zip"
    first = b"%PDF-1.4\\nfirst"
    second = b"%PDF-1.4\\nsecond"
    with zipfile.ZipFile(archive_path, "w") as archive:
        archive.writestr("a/spec.pdf", first)
        archive.writestr("b/spec.pdf", second)

    output = tmp_path / "out"
    files = extract_pdfs(archive_path, output)

    assert len(files) == 2
    assert len({item["file"] for item in files}) == 2
    assert sorted(path.read_bytes() for path in output.glob("*.pdf")) == sorted([first, second])



def test_spec_pdf_text_extraction_keeps_page_numbers(monkeypatch, tmp_path):
    import pypdf
    from scripts.extract_fipi_spec_text import extract_pdf

    class FakePage:
        def __init__(self, value):
            self.value = value

        def extract_text(self, extraction_mode=None):
            return self.value

    class FakeReader:
        def __init__(self, path):
            self.pages = [FakePage("Задание 1\\nФормат ответа"), FakePage(""), FakePage("Задание 2")]

    monkeypatch.setattr(pypdf, "PdfReader", FakeReader)
    result = extract_pdf(tmp_path / "spec.pdf")

    assert result["pages_total"] == 3
    assert result["pages_with_text"] == 2
    assert result["pages"][0]["page"] == 1
    assert result["pages"][1]["page"] == 3

def test_download_archive_rejects_non_fipi_hosts_before_network_access(tmp_path):
    import pytest

    class NeverCalledClient:
        def stream(self, *args, **kwargs):
            raise AssertionError("Network client must not be called for an untrusted host")

    with pytest.raises(ValueError, match="Недопустимый источник"):
        download_archive(NeverCalledClient(), "https://example.com/archive.zip", tmp_path / "archive.zip")


def test_download_archive_rejects_redirects_outside_fipi(tmp_path):
    import pytest

    class FakeResponse:
        url = "https://evil.example/archive.zip"

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def raise_for_status(self):
            return None

        def iter_bytes(self):
            yield b"PK\\x03\\x04payload"

    class FakeClient:
        def stream(self, *args, **kwargs):
            return FakeResponse()

    with pytest.raises(ValueError, match="Недопустимый адрес перенаправления"):
        download_archive(FakeClient(), "https://doc.fipi.ru/archive.zip", tmp_path / "archive.zip")
    assert not (tmp_path / "archive.zip").exists()


def test_download_archive_saves_zip_and_records_sha256(tmp_path):
    import hashlib

    payload = b"PK\\x03\\x04test archive payload"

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
    assert result["archive"] == "specs.zip"
