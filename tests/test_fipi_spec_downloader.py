from __future__ import annotations

import zipfile

from scripts.download_fipi_specs_2027 import (
    ARCHIVES,
    _is_specification_document,
    _safe_pdf_name,
    download_archive,
    extract_pdfs,
)rom __future__ import annotations

import zipfile

from scripts.download_fipi_specs_2027 import (\n    ARCHIVES,\n    _is_specification_document,\n    _safe_pdf_name,\n    download_archive,\n    extract_pdfs,\n)


def test_safe_pdf_name_rejects_path_traversal_and_non_pdf():
    assert _safe_pdf_name("../outside.pdf") is None
    assert _safe_pdf_name("folder\\\\..\\\\outside.pdf") is None
    assert _safe_pdf_name("/absolute/file.pdf") is None
    assert _safe_pdf_name("notes.txt") is None
    assert _safe_pdf_name("docs/specification.pdf") == "specification.pdf"
    assert _is_specification_document("МА-11 ЕГЭ 2027 СПЕЦ.pdf")
    assert _is_specification_document("ЛИ-11 ЕГЭ 2027 КОДИФ.pdf")
    assert not _is_specification_document("МА-11 ЕГЭ 2027 ДЕМО.pdf")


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
    import scripts.extract_fipi_spec_text as extractor

    class FakePage:
        def __init__(self, value):
            self.value = value

        def extract_text(self, extraction_mode=None):
            return self.value

    class FakeReader:
        def __init__(self, path):
            self.pages = [FakePage("Задание 1\\nФормат ответа"), FakePage(""), FakePage("Задание 2")]

    monkeypatch.setattr(extractor, "PdfReader", FakeReader)
    result = extractor.extract_pdf(tmp_path / "spec.pdf")

    assert result["pages_total"] == 3
    assert result["pages_with_text"] == 2
    assert result["pages"][0]["page"] == 1
    assert result["pages"][1]["page"] == 3



def test_position_analyzer_requires_explicit_exam_position_phrase():
    from scripts.analyze_fipi_spec_positions import find_position_evidence

    text = "Задание № 16. Пунктуация. Номер задания 17 — обособленные члены."
    result = find_position_evidence(text)

    assert [item["exam_number"] for item in result] == [16, 17]
    assert all(item["context"] for item in result)


def test_position_analyzer_does_not_turn_kes_code_into_exam_number():
    from scripts.analyze_fipi_spec_positions import find_position_evidence

    assert find_position_evidence("КЭС 6.2. Вероятность.") == []


def test_position_analyzer_marks_catalog_match_as_evidence_not_mapping():
    from scripts.analyze_fipi_spec_positions import build_report

    report = build_report(
        {
            "exam_year": 2027,
            "documents": [{
                "subject": "russian",
                "file": "spec.pdf",
                "pages_total": 1,
                "pages": [{"page": 2, "text": "Задание № 16. Пунктуация."}],
            }],
        },
        {"subjects": {"russian": {"exam_numbers": [
            {"exam_number": 16, "title": "Пунктуация"}
        ]}}},
    )

    position = report["documents"][0]["positions"][0]
    assert position["exam_number"] == 16
    assert position["official_catalog_match"] is True
    assert position["status"] == "evidence_found_needs_qid_match"
    assert report["automatic_qid_mapping"] is False



def test_pdf_extraction_falls_back_when_layout_mode_returns_empty(monkeypatch, tmp_path):
    import scripts.extract_fipi_spec_text as extractor

    class FakePage:
        def extract_text(self, extraction_mode=None):
            if extraction_mode == "layout":
                return ""
            return "Позиция задания 12"

    class FakeReader:
        def __init__(self, path):
            self.pages = [FakePage()]

    monkeypatch.setattr(extractor, "PdfReader", FakeReader)
    result = extractor.extract_pdf(tmp_path / "scanned.pdf")

    assert result["pages_with_text"] == 1
    assert "Позиция задания 12" in result["pages"][0]["text"]



def test_math_exam_plan_parser_extracts_official_position_codes_and_scores():
    from scripts.analyze_fipi_spec_positions import parse_math_exam_plan, validate_math_exam_plan

    pages = [{
        "page": 12,
        "text": """1 Умение решать геометрические задачи 9, 10, 11 7 Б 1 5 3
2 Умение решать задачи с параметром 3, 5 2-4 В 4 – 35""",
    }]
    rows = parse_math_exam_plan(pages)

    assert rows == [
        {
            "exam_number": 1,
            "requirement_codes": [9, 10, 11],
            "content_codes": [7],
            "difficulty": "Б",
            "max_score": 1,
            "time_basic_minutes": "5",
            "time_profile_minutes": "3",
            "source_page": 12,
        },
        {
            "exam_number": 2,
            "requirement_codes": [3, 5],
            "content_codes": [2, 3, 4],
            "difficulty": "В",
            "max_score": 4,
            "time_basic_minutes": "–",
            "time_profile_minutes": "35",
            "source_page": 12,
        },
    ]
    validation = validate_math_exam_plan(
        "МА-11 ЕГЭ 2027 СПЕЦ_профильный.pdf",
        rows + [{"exam_number": number} for number in range(3, 20)],
    )
    assert validation["numbers_complete"] is True
    assert validation["direct_qid_mapping"] is False



def test_literature_specification_parser_extracts_all_five_task_groups():
    from scripts.analyze_fipi_spec_positions import (
        parse_literature_task_groups,
        validate_literature_task_groups,
    )

    pages = [
        {"page": 7, "text": "Первый комплекс заданий (1–5). Задания 1–3 требуют краткого ответа."},
        {"page": 9, "text": "Задания 4.1/4.2 и 5 требуют\nразвёрнутого ответа."},
        {"page": 9, "text": "Второй комплекс заданий (6–10). Задания 6–8 требуют краткого ответа."},
        {"page": 9, "text": "Задания 9.1/9.2 и 10 требуют развёрнутого ответа."},
        {"page": 10, "text": "Часть 2 содержит сочинения на выбор (11.1–11.5)."},
    ]
    groups = parse_literature_task_groups(pages)

    assert [group["positions"] for group in groups] == [
        [1, 2, 3], [4, 5], [6, 7, 8], [9, 10], [11]
    ]
    assert validate_literature_task_groups(groups)["numbers_complete"] is True
    assert all(group["direct_qid_mapping"] is False for group in groups)


def test_downloader_covers_all_available_official_subject_archives():
    expected = {
        "russian", "math-basic", "math-profile", "physics", "chemistry", "informatics", "biology",
        "history", "geography", "social-studies", "literature", "english",
        "german", "french", "spanish", "chinese",
    }
    assert set(ARCHIVES) == expected
    assert all(url.startswith("https://doc.fipi.ru/") for url in ARCHIVES.values())



def test_download_archive_rejects_non_fipi_hosts_before_network_access(tmp_path):
    class NeverCalledClient:
        def stream(self, *args, **kwargs):
            raise AssertionError("Network client must not be called for an untrusted host")

    import pytest

    with pytest.raises(ValueError, match="Недопустимый источник"):
        download_archive(
            NeverCalledClient(),
            "https://example.com/archive.zip",
            tmp_path / "archive.zip",
        )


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
            yield b"PK\\x03\\x04payload"

    class FakeClient:
        def stream(self, *args, **kwargs):
            return FakeResponse()

    import pytest

    with pytest.raises(ValueError, match="Недопустимый адрес перенаправления"):
        download_archive(
            FakeClient(),
            "https://doc.fipi.ru/archive.zip",
            tmp_path / "archive.zip",
        )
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
    result = download_archive(
        FakeClient(),
        "https://doc.fipi.ru/archive.zip",
        target,
    )

    assert target.read_bytes() == payload
    assert result["bytes"] == len(payload)
    assert result["sha256"] == hashlib.sha256(payload).hexdigest()
    assert result["archive"] == "specs.zip"

import zipfile

from scripts.download_fipi_specs_2027 import (\n    ARCHIVES,\n    _is_specification_document,\n    _safe_pdf_name,\n    download_archive,\n    extract_pdfs,\n)


def test_safe_pdf_name_rejects_path_traversal_and_non_pdf():
    assert _safe_pdf_name("../outside.pdf") is None
    assert _safe_pdf_name("folder\\\\..\\\\outside.pdf") is None
    assert _safe_pdf_name("/absolute/file.pdf") is None
    assert _safe_pdf_name("notes.txt") is None
    assert _safe_pdf_name("docs/specification.pdf") == "specification.pdf"
    assert _is_specification_document("МА-11 ЕГЭ 2027 СПЕЦ.pdf")
    assert _is_specification_document("ЛИ-11 ЕГЭ 2027 КОДИФ.pdf")
    assert not _is_specification_document("МА-11 ЕГЭ 2027 ДЕМО.pdf")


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
    import scripts.extract_fipi_spec_text as extractor

    class FakePage:
        def __init__(self, value):
            self.value = value

        def extract_text(self, extraction_mode=None):
            return self.value

    class FakeReader:
        def __init__(self, path):
            self.pages = [FakePage("Задание 1\\nФормат ответа"), FakePage(""), FakePage("Задание 2")]

    monkeypatch.setattr(extractor, "PdfReader", FakeReader)
    result = extractor.extract_pdf(tmp_path / "spec.pdf")

    assert result["pages_total"] == 3
    assert result["pages_with_text"] == 2
    assert result["pages"][0]["page"] == 1
    assert result["pages"][1]["page"] == 3



def test_position_analyzer_requires_explicit_exam_position_phrase():
    from scripts.analyze_fipi_spec_positions import find_position_evidence

    text = "Задание № 16. Пунктуация. Номер задания 17 — обособленные члены."
    result = find_position_evidence(text)

    assert [item["exam_number"] for item in result] == [16, 17]
    assert all(item["context"] for item in result)


def test_position_analyzer_does_not_turn_kes_code_into_exam_number():
    from scripts.analyze_fipi_spec_positions import find_position_evidence

    assert find_position_evidence("КЭС 6.2. Вероятность.") == []


def test_position_analyzer_marks_catalog_match_as_evidence_not_mapping():
    from scripts.analyze_fipi_spec_positions import build_report

    report = build_report(
        {
            "exam_year": 2027,
            "documents": [{
                "subject": "russian",
                "file": "spec.pdf",
                "pages_total": 1,
                "pages": [{"page": 2, "text": "Задание № 16. Пунктуация."}],
            }],
        },
        {"subjects": {"russian": {"exam_numbers": [
            {"exam_number": 16, "title": "Пунктуация"}
        ]}}},
    )

    position = report["documents"][0]["positions"][0]
    assert position["exam_number"] == 16
    assert position["official_catalog_match"] is True
    assert position["status"] == "evidence_found_needs_qid_match"
    assert report["automatic_qid_mapping"] is False



def test_pdf_extraction_falls_back_when_layout_mode_returns_empty(monkeypatch, tmp_path):
    import scripts.extract_fipi_spec_text as extractor

    class FakePage:
        def extract_text(self, extraction_mode=None):
            if extraction_mode == "layout":
                return ""
            return "Позиция задания 12"

    class FakeReader:
        def __init__(self, path):
            self.pages = [FakePage()]

    monkeypatch.setattr(extractor, "PdfReader", FakeReader)
    result = extractor.extract_pdf(tmp_path / "scanned.pdf")

    assert result["pages_with_text"] == 1
    assert "Позиция задания 12" in result["pages"][0]["text"]



def test_math_exam_plan_parser_extracts_official_position_codes_and_scores():
    from scripts.analyze_fipi_spec_positions import parse_math_exam_plan, validate_math_exam_plan

    pages = [{
        "page": 12,
        "text": """1 Умение решать геометрические задачи 9, 10, 11 7 Б 1 5 3
2 Умение решать задачи с параметром 3, 5 2-4 В 4 – 35""",
    }]
    rows = parse_math_exam_plan(pages)

    assert rows == [
        {
            "exam_number": 1,
            "requirement_codes": [9, 10, 11],
            "content_codes": [7],
            "difficulty": "Б",
            "max_score": 1,
            "time_basic_minutes": "5",
            "time_profile_minutes": "3",
            "source_page": 12,
        },
        {
            "exam_number": 2,
            "requirement_codes": [3, 5],
            "content_codes": [2, 3, 4],
            "difficulty": "В",
            "max_score": 4,
            "time_basic_minutes": "–",
            "time_profile_minutes": "35",
            "source_page": 12,
        },
    ]
    validation = validate_math_exam_plan(
        "МА-11 ЕГЭ 2027 СПЕЦ_профильный.pdf",
        rows + [{"exam_number": number} for number in range(3, 20)],
    )
    assert validation["numbers_complete"] is True
    assert validation["direct_qid_mapping"] is False



def test_literature_specification_parser_extracts_all_five_task_groups():
    from scripts.analyze_fipi_spec_positions import (
        parse_literature_task_groups,
        validate_literature_task_groups,
    )

    pages = [
        {"page": 7, "text": "Первый комплекс заданий (1–5). Задания 1–3 требуют краткого ответа."},
        {"page": 9, "text": "Задания 4.1/4.2 и 5 требуют\nразвёрнутого ответа."},
        {"page": 9, "text": "Второй комплекс заданий (6–10). Задания 6–8 требуют краткого ответа."},
        {"page": 9, "text": "Задания 9.1/9.2 и 10 требуют развёрнутого ответа."},
        {"page": 10, "text": "Часть 2 содержит сочинения на выбор (11.1–11.5)."},
    ]
    groups = parse_literature_task_groups(pages)

    assert [group["positions"] for group in groups] == [
        [1, 2, 3], [4, 5], [6, 7, 8], [9, 10], [11]
    ]
    assert validate_literature_task_groups(groups)["numbers_complete"] is True
    assert all(group["direct_qid_mapping"] is False for group in groups)


def test_downloader_covers_all_available_official_subject_archives():
    expected = {
        "russian", "math-basic", "math-profile", "physics", "chemistry", "informatics", "biology",
        "history", "geography", "social-studies", "literature", "english",
        "german", "french", "spanish", "chinese",
    }
    assert set(ARCHIVES) == expected
    assert all(url.startswith("https://doc.fipi.ru/") for url in ARCHIVES.values())



def test_download_archive_rejects_non_fipi_hosts_before_network_access(tmp_path):
    class NeverCalledClient:
        def stream(self, *args, **kwargs):
            raise AssertionError("Network client must not be called for an untrusted host")

    import pytest

    with pytest.raises(ValueError, match="Недопустимый источник"):
        download_archive(
            NeverCalledClient(),
            "https://example.com/archive.zip",
            tmp_path / "archive.zip",
        )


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
            yield b"PK\\x03\\x04payload"

    class FakeClient:
        def stream(self, *args, **kwargs):
            return FakeResponse()

    import pytest

    with pytest.raises(ValueError, match="Недопустимый адрес перенаправления"):
        download_archive(
            FakeClient(),
            "https://doc.fipi.ru/archive.zip",
            tmp_path / "archive.zip",
        )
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
    result = download_archive(
        FakeClient(),
        "https://doc.fipi.ru/archive.zip",
        target,
    )

    assert target.read_bytes() == payload
    assert result["bytes"] == len(payload)
    assert result["sha256"] == hashlib.sha256(payload).hexdigest()
    assert result["archive"] == "specs.zip"
