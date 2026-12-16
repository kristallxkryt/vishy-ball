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


def test_literature_groups_can_be_evidenced_across_pages():
    from scripts.analyze_fipi_spec_positions import parse_literature_task_groups

    pages = [
        {"page": 3, "text": "Первый комплекс заданий (1–5). Задания 1–3."},
        {"page": 4, "text": "Задания 4.1/4.2 и 5 требуют развёрнутого ответа."},
        {"page": 7, "text": "Второй комплекс заданий (6–10). Задания 6–8."},
        {"page": 8, "text": "Задания 9.1/9.2 и 10 требуют развёрнутого ответа."},
        {"page": 9, "text": "11.1–11.5 сочинения."},
    ]

    groups = parse_literature_task_groups(pages)
    assert [group["positions"] for group in groups] == [[1, 2, 3], [4, 5], [6, 7, 8], [9, 10], [11]]
    assert groups[0]["source_pages"] == [3]
    assert groups[1]["source_pages"] == [4]


def test_specification_filename_recognizes_english_and_russian():
    from scripts.analyze_fipi_spec_positions import _is_specification_file

    assert _is_specification_file("Спецификация_ЕГЭ_2027.pdf")
    assert _is_specification_file("EGE_2027_specification.pdf")
    assert not _is_specification_file("Демонстрационный вариант.pdf")


def test_math_shared_archive_specs_are_assigned_by_explicit_level_filename():
    from scripts.analyze_fipi_spec_positions import build_report

    base_url = "https://doc.fipi.ru/ege/demoversii-specifikacii-kodifikatory/2027/ma_11_2027.zip"
    docs = []
    for subject in ("math-basic", "math-profile"):
        for filename, digest in (
            ("МА-11 ЕГЭ 2027 СПЕЦ_профильный.pdf", "c"),
            ("МА-11 ЕГЭ 2027 СПЕЦ_базовый.pdf", "b"),
            ("МА-11 ЕГЭ 2027_КОДИФ.pdf", "d"),
        ):
            docs.append({
                "subject": subject,
                "file": filename,
                "status": "ok",
                "pages_total": 1,
                "pages_with_text": 1,
                "archive_url": base_url,
                "archive_sha256": "a" * 64,
                "pdf_sha256": digest * 64,
                "pages": [{"page": 1, "text": ""}],
            })

    report = build_report(
        {"exam_year": 2027, "documents": docs},
        {"subjects": {"math-basic": {}, "math-profile": {}}},
    )

    coverage = report["coverage"]["subjects"]
    assert coverage["math-basic"]["specification_candidates"] == 1
    assert coverage["math-profile"]["specification_candidates"] == 1
    assert coverage["math-basic"]["specifications_with_text"] == 1
    assert coverage["math-profile"]["specifications_with_text"] == 1
    math_specs = {
        (item["subject"], item["file"])
        for item in report["documents"]
        if "СПЕЦ" in item["file"].upper()
    }
    assert math_specs == {
        ("math-basic", "МА-11 ЕГЭ 2027 СПЕЦ_базовый.pdf"),
        ("math-profile", "МА-11 ЕГЭ 2027 СПЕЦ_профильный.pdf"),
    }


def test_math_plan_validation_recognizes_both_levels():
    from scripts.analyze_fipi_spec_positions import validate_math_exam_plan

    assert validate_math_exam_plan("Спецификация базовый уровень.pdf", {})["expected_positions"] == 21
    assert validate_math_exam_plan("EGE_math_basic_specification.pdf", {})["expected_positions"] == 21
    assert validate_math_exam_plan("Спецификация профильный уровень.pdf", {})["expected_positions"] == 19
    assert validate_math_exam_plan("EGE_math_profile_specification.pdf", {})["expected_positions"] == 19


def test_math_spec_parser_preserves_hierarchical_kes_codes():
    from scripts.analyze_fipi_spec_positions import parse_math_exam_plan

    pages = [{
        "page": 12,
        "text": (
            "1 Планиметрия\n"
            "1.1 7.1 Б 1 4 –\n"
            "2 Векторы\n"
            "2.1, 2.2 7.2, 7.3 П 2 15 –\n"
            "3 Стереометрия\n"
            "3.1 7.2–7.4 П 2 15 –"
        ),
    }]
    rows = parse_math_exam_plan(pages)

    assert rows[0]["requirement_codes"] == ["1.1"]
    assert rows[0]["content_codes"] == ["7.1"]
    assert rows[1]["requirement_codes"] == ["2.1", "2.2"]
    assert rows[1]["content_codes"] == ["7.2", "7.3"]
    assert rows[2]["content_codes"] == ["7.2", "7.3", "7.4"]



def test_extract_pdf_report_preserves_archive_and_pdf_provenance(tmp_path, monkeypatch):
    from scripts import extract_fipi_spec_text

    subject_dir = tmp_path / "math-basic"
    subject_dir.mkdir()
    pdf_path = subject_dir / "МА-11_спецификация.pdf"
    pdf_path.write_bytes(b"%PDF-1.7 placeholder")
    monkeypatch.setattr(
        extract_fipi_spec_text,
        "extract_pdf",
        lambda path: {"file": path.name, "pages_total": 1, "pages_with_text": 1, "pages": [{"page": 1, "text": "test"}]},
    )
    manifest = {
        "exam_year": 2027,
        "archives": {
            "math-basic": {
                "status": "ok",
                "url": "https://doc.fipi.ru/ege/demoversii-specifikacii-kodifikatory/2027/ma_11_2027.zip",
                "sha256": "a" * 64,
                "pdfs": [{
                    "file": pdf_path.name,
                    "archive_member": "specification.pdf",
                    "sha256": "b" * 64,
                }],
            }
        },
    }

    report = extract_fipi_spec_text.build_text_report(tmp_path, manifest)
    document = report["documents"][0]
    assert document["archive_url"] == manifest["archives"]["math-basic"]["url"]
    assert document["archive_sha256"] == "a" * 64
    assert document["archive_member"] == "specification.pdf"
    assert document["pdf_sha256"] == "b" * 64


def test_subject_evidence_summary_reports_missing_and_unparsed_subjects():
    from scripts.analyze_fipi_spec_positions import summarize_subject_evidence

    summary = summarize_subject_evidence(
        [{
            "subject": "physics",
            "file": "Спецификация_ЕГЭ_2027.pdf",
            "status": "ok",
            "pages_with_text": 10,
            "archive_url": "https://doc.fipi.ru/physics.zip",
            "archive_sha256": "a" * 64,
            "pdf_sha256": "b" * 64,
        }],
        {"subjects": {"physics": {}, "chemistry": {}, "literature": {}}},
    )

    assert summary["subjects_total"] == 3
    assert summary["subjects_with_documents"] == 1
    assert summary["subjects_missing_documents"] == ["chemistry", "literature"]
    assert summary["subjects"]["physics"]["status"] == "text_extracted_needs_subject_parser"
    assert summary["subjects"]["physics"]["automatic_qid_mapping"] is False
    assert summary["subjects"]["chemistry"]["status"] == "no_documents"


def test_subject_evidence_summary_rejects_multiple_spec_candidates():
    from scripts.analyze_fipi_spec_positions import summarize_subject_evidence

    base = {
        "subject": "math-basic",
        "status": "ok",
        "pages_with_text": 5,
        "archive_url": "https://doc.fipi.ru/math.zip",
        "archive_sha256": "a" * 64,
        "pdf_sha256": "b" * 64,
        "exam_plan_validation": {"numbers_complete": True, "duplicate_numbers": [], "missing_numbers": []},
    }
    summary = summarize_subject_evidence(
        [
            {**base, "file": "Спецификация_1.pdf"},
            {**base, "file": "Спецификация_2.pdf"},
        ],
        {"subjects": {"math-basic": {}}},
    )

    assert summary["subjects"]["math-basic"]["status"] == "multiple_specification_candidates"
    assert summary["subjects"]["math-basic"]["automatic_qid_mapping"] is False


def test_subject_evidence_summary_requires_verified_provenance():
    from scripts.analyze_fipi_spec_positions import summarize_subject_evidence

    summary = summarize_subject_evidence(
        [{
            "subject": "math-basic",
            "file": "Спецификация_базовая.pdf",
            "status": "ok",
            "pages_with_text": 5,
            "archive_url": "https://example.org/fake.zip",
            "archive_sha256": "a" * 64,
            "pdf_sha256": "b" * 64,
            "exam_plan_validation": {"numbers_complete": True, "duplicate_numbers": [], "missing_numbers": []},
        }],
        {"subjects": {"math-basic": {}}},
    )

    assert summary["subjects"]["math-basic"]["status"] == "source_provenance_incomplete"


def test_subject_evidence_summary_reports_exam_number_mention_coverage():
    from scripts.analyze_fipi_spec_positions import summarize_subject_evidence

    summary = summarize_subject_evidence(
        [{
            "subject": "sample",
            "file": "Спецификация.pdf",
            "status": "ok",
            "pages_with_text": 2,
            "positions": [
                {"exam_number": 1},
                {"exam_number": 3},
                {"exam_number": 99},
            ],
        }],
        {"subjects": {"sample": {"exam_numbers": [
            {"exam_number": 1}, {"exam_number": 2}, {"exam_number": 3},
        ]}}},
    )

    subject = summary["subjects"]["sample"]
    assert subject["expected_exam_numbers"] == [1, 2, 3]
    assert subject["exam_numbers_with_explicit_mentions"] == [1, 3, 99]
    assert subject["exam_numbers_without_explicit_mentions"] == [2]
    assert subject["mentions_outside_official_catalog"] == [99]
    assert subject["explicit_mention_coverage"] == 2 / 3
    assert subject["automatic_qid_mapping"] is False


def test_exam_structure_catalog_validation_checks_all_subject_numbering():
    from scripts.analyze_fipi_spec_positions import validate_exam_structure_catalog

    result = validate_exam_structure_catalog({
        "exam_year": 2027,
        "subjects": {
            "good": {"exam_numbers": [{"exam_number": 1}, {"exam_number": 2}]},
            "gap": {"exam_numbers": [{"exam_number": 1}, {"exam_number": 3}]},
            "duplicate": {"exam_numbers": [{"exam_number": 1}, {"exam_number": 1}]},
            "bad_entry": {"exam_numbers": [{"exam_number": 0}, {"title": "No number"}]},
        },
    })

    assert result["subjects_total"] == 4
    assert result["subjects"]["good"]["numbering_contiguous_from_one"] is True
    assert result["subjects"]["gap"]["missing_numbers"] == [2]
    assert result["subjects"]["duplicate"]["duplicate_numbers"] == [1]
    assert result["subjects"]["bad_entry"]["valid_number_entries"] == 1
    assert result["subjects"]["bad_entry"]["out_of_range_numbers"] == [0]
    assert all(not item["semantic_source_verified"] for item in result["subjects"].values())


def test_exam_structure_catalog_validation_never_claims_semantic_verification():
    from scripts.analyze_fipi_spec_positions import validate_exam_structure_catalog

    result = validate_exam_structure_catalog({
        "exam_year": 2027,
        "subjects": {"physics": {"exam_numbers": [{"exam_number": 1, "title": "Kinematics"}]}},
    })

    assert "does not verify titles or topic mappings" in result["warning"]
    assert result["subjects"]["physics"]["semantic_source_verified"] is False


def test_subject_evidence_coverage_ignores_non_specification_documents():
    from scripts.analyze_fipi_spec_positions import summarize_subject_evidence

    summary = summarize_subject_evidence(
        [
            {
                "subject": "sample",
                "file": "Демонстрационный вариант.pdf",
                "positions": [{"exam_number": 1}, {"exam_number": 2}],
            },
            {
                "subject": "sample",
                "file": "Спецификация.pdf",
                "positions": [{"exam_number": 1}, {"exam_number": True}],
            },
        ],
        {"subjects": {"sample": {"exam_numbers": [
            {"exam_number": 1}, {"exam_number": 2},
        ]}}},
    )

    subject = summary["subjects"]["sample"]
    assert subject["exam_numbers_with_explicit_mentions"] == [1]
    assert subject["exam_numbers_without_explicit_mentions"] == [2]
    assert subject["explicit_mention_coverage"] == 0.5


def test_build_report_preserves_extraction_status_for_coverage():
    from scripts.analyze_fipi_spec_positions import build_report

    report = build_report(
        {
            "exam_year": 2027,
            "documents": [{
                "subject": "physics",
                "file": "ФИ-11 ЕГЭ 2027 СПЕЦ.pdf",
                "status": "ok",
                "pages_total": 1,
                "pages_with_text": 1,
                "archive_url": "https://doc.fipi.ru/physics.zip",
                "archive_sha256": "a" * 64,
                "pdf_sha256": "b" * 64,
                "pages": [{"page": 1, "text": "Спецификация КИМ ЕГЭ 2027"}],
            }],
        },
        {"subjects": {"physics": {"exam_numbers": [{"exam_number": 1}]}}},
    )

    document = report["documents"][0]
    assert document["status"] == "ok"
    assert report["coverage"]["subjects"]["physics"]["specifications_with_text"] == 1
    assert report["coverage"]["subjects"]["physics"]["status"] == "text_extracted_needs_subject_parser"



def test_russian_spec_parser_extracts_official_numbered_rows_and_keeps_adjacent_tasks_separate():
    from scripts.analyze_fipi_spec_positions import (
        parse_russian_exam_plan,
        validate_russian_exam_plan,
    )

    pages = [
        {
            "page": 9,
            "text": (
                "Обобщённый план варианта КИМ ЕГЭ 2027 года по РУССКОМУ ЯЗЫКУ\\n"
                "1 Логико-смысловые отношения между предложениями в тексте\\n"
                "1.2 1.3 Б 1\\n"
                "2 Лексикология и фразеология как разделы лингвистики. Лексический анализ слова\\n"
                "3.3.1 3.2, 3.3, 3.6, 3.11 Б 1\\n"
                "16 Знаки препинания в предложениях с однородными членами. Знаки препинания в сложном предложении\\n"
                "3.8.4, 3.8.7 3.10 Б 1\\n"
                "17 Знаки препинания при обособлении\\n"
                "3.8.5 3.10 Б 1"
            ),
        },
        {
            "page": 11,
            "text": (
                "27 Информационно-смысловая переработка прочитанного текста. Создание текста\\n"
                "1.4, 1.5 1.2, 1.6 П 22"
            ),
        },
    ]

    rows = parse_russian_exam_plan(pages)
    by_number = {row["exam_number"]: row for row in rows}

    assert by_number[16]["title"].startswith("Знаки препинания в предложениях")
    assert by_number[17]["title"] == "Знаки препинания при обособлении"
    assert by_number[16]["content_codes"] == ["3.8.4", "3.8.7"]
    assert by_number[17]["content_codes"] == ["3.8.5"]
    assert by_number[27]["answer_type"] == "extended"
    assert by_number[27]["max_score"] == 22
    validation = validate_russian_exam_plan(rows)
    assert validation["numbers_complete"] is False
    assert validation["missing_numbers"] == list(range(3, 16)) + list(range(18, 27))


def test_russian_spec_parser_validates_complete_27_position_plan():
    from scripts.analyze_fipi_spec_positions import (
        parse_russian_exam_plan,
        validate_russian_exam_plan,
    )

    pages = []
    for number in range(1, 28):
        answer = "Проверка официальной позиции"
        kes = "3.8.4"
        requirements = "3.10"
        difficulty = "Б"
        score = 1
        if number == 27:
            answer = "Сочинение на основе прочитанного текста"
            kes = "1.4, 1.5"
            requirements = "1.2, 1.6"
            difficulty = "П"
            score = 22
        pages.append({
            "page": 9 + (number - 1) // 10,
            "text": f"{number} {answer}\\n{kes} {requirements} {difficulty} {score}",
        })

    rows = parse_russian_exam_plan(pages)
    validation = validate_russian_exam_plan(rows)

    assert len(rows) == 27
    assert validation["numbers_complete"] is True
    assert validation["missing_numbers"] == []
    assert validation["duplicate_numbers"] == []


def test_russian_spec_parser_handles_wrapped_titles_and_final_rows_across_pages():
    from scripts.analyze_fipi_spec_positions import parse_russian_exam_plan

    pages = [
        {
            "page": 9,
            "text": (
                "9 Правописание гласных и согласных в корне\n"
                "3.7.2 3.9 Б 1\n"
                "10 Употребление ъ и ь ( в т о м\n"
                "числе разделительных). Правописание приставок.\n"
                "Буквы ы – и после приставок\n"
                "3.7.3, 3.7.4 3.9 Б 1\n"
            ),
        },
        {
            "page": 10,
            "text": (
                "26 Логико-смысловые отноше-\n"
                "ния между предложениями\n"
                "в тексте\n"
                "1.2 1.3 Б 1\n"
                "27 Информационно-смысловая\n"
                "переработка прочитанного\n"
                "текста. Отзыв. Рецензия\n"
                "1.4, 1.5 1.5, 1.7 Б 22\n"
            ),
        },
    ]

    rows = {row["exam_number"]: row for row in parse_russian_exam_plan(pages)}
    assert rows[10]["content_codes"] == ["3.7.3", "3.7.4"]
    assert rows[26]["title"].startswith("Логико-смысловые отношения")
    assert rows[27]["answer_type"] == "extended"
    assert rows[27]["max_score"] == 22



def test_russian_spec_parser_handles_wrapped_metadata_for_tasks_2_7_and_22():
    from scripts.analyze_fipi_spec_positions import parse_russian_exam_plan

    pages = [{
        "page": 18,
        "text": (
            "2 Лексикология и фразеология как разделы лингвистики. Лексический анализ слова\n"
            "3.3.1 3.2, 3.3, 3.6,\n"
            "3.11\n"
            "Б 1\n"
            "7 Основные словообразовательные, морфологические и синтаксические нормы\n"
            "3.5.2–3.5.6,\n"
            "3.4.2,\n"
            "3.6.3–3.6.7\n"
            "3.7 Б 1\n"
            "22 Основные изобразительно-выразительные средства русского языка\n"
            "3.2.2, 3.3.2,\n"
            "3.6.2\n"
            "3.12, 3.13 П 2"
        ),
    }]

    rows = {row["exam_number"]: row for row in parse_russian_exam_plan(pages)}

    assert rows[2]["content_codes"] == ["3.3.1"]
    assert rows[2]["requirement_codes"] == ["3.2", "3.3", "3.6", "3.11"]
    assert rows[7]["content_codes"] == ["3.5.2–3.5.6", "3.4.2", "3.6.3–3.6.7"]
    assert rows[7]["requirement_codes"] == ["3.7"]
    assert rows[22]["content_codes"] == ["3.2.2", "3.3.2", "3.6.2"]
    assert rows[22]["requirement_codes"] == ["3.12", "3.13"]
    assert rows[22]["difficulty"] == "П"
    assert rows[22]["max_score"] == 2



def test_physics_spec_parser_extracts_all_26_positions_and_answer_formats():
    from scripts.analyze_fipi_spec_positions import parse_physics_exam_plan, validate_physics_exam_plan

    pages = []
    for number in range(1, 27):
        requirement = "1, 2" if number in {1, 2, 3, 4, 7, 8, 11, 12, 13, 16} else "3"
        content = "1.1–1.4" if number == 26 else "1.1.5, 1.1.6"
        difficulty = "В" if number in {24, 25, 26} else "П" if number in {5, 9, 14, 21, 22, 23} else "Б"
        score = 4 if number == 26 else 3 if number in {21, 24, 25} else 2 if number in {5, 6, 9, 10, 14, 15, 17, 18, 22, 23} else 1
        pages.append({
            "page": 7 if number <= 10 else 8,
            "text": f"{number} Физическая позиция {number}\n{requirement} {content} {difficulty} {score}",
        })

    rows = parse_physics_exam_plan(pages)
    by_number = {row["exam_number"]: row for row in rows}
    validation = validate_physics_exam_plan(rows)

    assert len(rows) == 26
    assert validation["numbers_complete"] is True
    assert validation["missing_numbers"] == []
    assert validation["duplicate_numbers"] == []
    assert validation["short_answer_positions"] == 20
    assert validation["extended_answer_positions"] == 6
    assert by_number[5]["answer_type"] == "multiple_choice"
    assert by_number[9]["answer_type"] == "multiple_choice"
    assert by_number[16]["exam_number"] != by_number[17]["exam_number"]
    assert by_number[21]["answer_type"] == "extended"
    assert by_number[26]["max_score"] == 4
    assert by_number[26]["content_codes"] == ["1.1", "1.2", "1.3", "1.4"]


def test_physics_spec_parser_handles_wrapped_titles_and_part_boundaries():
    from scripts.analyze_fipi_spec_positions import parse_physics_exam_plan

    pages = [{
        "page": 7,
        "text": (
            "Обобщённый план варианта КИМ ЕГЭ 2027 года по ФИЗИКЕ\n"
            "Часть 1\n"
            "1 Применять при описании физичес-\n"
            "ких процессов и явлений величины и законы\n"
            "1, 2 1.1.5, 1.1.6 Б 1\n"
            "Часть 2\n"
            "21 Решать качественные задачи, ис-\n"
            "пользующие типовые учебные ситуации\n"
            "6 3 П 3\n"
        ),
    }]
    rows = {row["exam_number"]: row for row in parse_physics_exam_plan(pages)}

    assert rows[1]["title"].startswith("Применять при описании физических")
    assert rows[1]["part"] == 1
    assert rows[1]["answer_type"] == "short"
    assert rows[21]["title"].startswith("Решать качественные задачи")
    assert rows[21]["part"] == 2
    assert rows[21]["answer_type"] == "extended"



def test_chemistry_spec_parser_extracts_all_34_positions_and_answer_formats():
    from scripts.analyze_fipi_spec_positions import (
        parse_chemistry_exam_plan,
        validate_chemistry_exam_plan,
    )

    pages = []
    for number in range(1, 35):
        content = "3.10–3.15" if number == 15 else "1.1, 1.2"
        requirements = "8.2, 9" if number in {12, 15, 16} else "4.1"
        difficulty = "В" if number >= 29 else "П" if number in {6, 7, 8, 9, 12, 14, 15, 16, 22, 24} else "Б"
        score = 5 if number == 32 else 4 if number in {31, 34} else 3 if number == 33 else 2 if number in {6, 7, 8, 14, 15, 22, 24, 29, 30} else 1
        pages.append({
            "page": 7 + (number - 1) // 10,
            "text": f"{number} Проверяемый элемент содержания позиции {number}\\n{content} {requirements} {difficulty} {score} 2–3",
        })

    rows = parse_chemistry_exam_plan(pages)
    by_number = {row["exam_number"]: row for row in rows}
    validation = validate_chemistry_exam_plan(rows)

    assert len(rows) == 34
    assert validation["numbers_complete"] is True
    assert validation["missing_numbers"] == []
    assert validation["duplicate_numbers"] == []
    assert validation["short_answer_positions"] == 28
    assert validation["extended_answer_positions"] == 6
    assert by_number[15]["content_codes"] == ["3.10", "3.11", "3.12", "3.13", "3.14", "3.15"]
    assert by_number[15]["requirement_codes"] == ["8.2", "9"]
    assert by_number[28]["answer_type"] == "short"
    assert by_number[29]["answer_type"] == "extended"
    assert by_number[34]["part"] == 2


def test_chemistry_spec_parser_handles_wrapped_metadata_and_page_boundaries():
    from scripts.analyze_fipi_spec_positions import parse_chemistry_exam_plan

    pages = [
        {
            "page": 8,
            "text": (
                "6 Химические свойства важнейших металлов и неметаллов\\n"
                "2.2, 2.3,\\n1.9\\n2.1, 12\\nП 2 5–7\\n"
                "7 Химические свойства важнейших металлов\\n"
                "2.2, 2.3 3.1,\\n3.2, 12 П 2 5–7"
            ),
        },
        {
            "page": 9,
            "text": (
                "33 Расчёты массы вещества или объёма газов\\n"
                "5.1, 5.8 10.5,\\n14 В 3 12–15"
            ),
        },
    ]

    rows = {row["exam_number"]: row for row in parse_chemistry_exam_plan(pages)}

    assert rows[6]["content_codes"] == ["2.2", "2.3", "1.9"]
    assert rows[6]["requirement_codes"] == ["2.1", "12"]
    assert rows[7]["requirement_codes"] == ["3.1", "3.2", "12"]
    assert rows[33]["difficulty"] == "В"
    assert rows[33]["max_score"] == 3
    assert rows[33]["time_minutes"] == "12–15"



def test_informatics_spec_parser_extracts_all_27_positions_and_official_metadata():
    from scripts.analyze_fipi_spec_positions import (
        parse_informatics_exam_plan,
        validate_informatics_exam_plan,
    )

    pages = []
    for number in range(1, 28):
        score = 2 if number in {26, 27} else 1
        difficulty = "В" if number in {21, 24, 25, 26, 27} else "П" if number in {11, 12, 13, 14, 15, 16, 17, 18, 20, 22, 23} else "Б"
        software = "да" if number in {3, 9, 10, 16, 17, 18, 22, 24, 25, 26, 27} else "нет"
        pages.append({
            "page": 7 if number <= 7 else 8,
            "text": (
                f"{number} Проверяемое умение для задания {number}\\n"
                f"2.10 2.1 {difficulty} {software} {score} {3 + number % 5}"
            ),
        })

    rows = parse_informatics_exam_plan(pages)
    by_number = {row["exam_number"]: row for row in rows}
    validation = validate_informatics_exam_plan(rows)

    assert len(rows) == 27
    assert validation["numbers_complete"] is True
    assert validation["missing_numbers"] == []
    assert validation["duplicate_numbers"] == []
    assert validation["difficulty_counts"] == {"Б": 11, "П": 11, "В": 5}
    assert validation["max_score_total"] == 29
    assert by_number[3]["requires_specialized_software"] is True
    assert by_number[2]["requires_specialized_software"] is False
    assert by_number[26]["max_score"] == 2
    assert by_number[27]["max_score"] == 2
    assert validation["direct_qid_mapping"] is False


def test_informatics_parser_does_not_treat_lowercase_wrapped_title_as_new_task():
    from scripts.analyze_fipi_spec_positions import parse_informatics_exam_plan

    pages = [{
        "page": 8,
        "text": (
            "15 Знание основных понятий и законов математической логики\\n"
            "2.10 2.1 П нет 1 4\\n"
            "строк) на языке программирования\\n"
            "4.1 3.2 П да 1 5\\n"
            "17 Умение составлять и анализировать программы\\n"
            "4.3 3.4 П да 1 6"
        ),
    }]

    rows = parse_informatics_exam_plan(pages)
    assert [row["exam_number"] for row in rows] == [15, 17]
    assert rows[0]["requires_specialized_software"] is False
    assert rows[1]["requires_specialized_software"] is True


def test_informatics_spec_parser_handles_wrapped_rows_and_page_boundary():
    from scripts.analyze_fipi_spec_positions import parse_informatics_exam_plan

    pages = [
        {
            "page": 7,
            "text": (
                "7 Умение определять объём памяти для хранения информации\\n"
                "2.6 2.3 Б нет 1 5\\n"
            ),
        },
        {
            "page": 8,
            "text": (
                "8 Знание основных понятий и методов, используемых при измерении\\n"
                "количества информации\\n"
                "2.2 1.3 Б нет 1 4\\n"
                "9 Умение обрабатывать числовую информацию в электронных таблицах\\n"
                "4.2 2.13 Б да 1 6"
            ),
        },
    ]

    rows = {row["exam_number"]: row for row in parse_informatics_exam_plan(pages)}

    assert rows[8]["title"].startswith("Знание основных понятий")
    assert rows[8]["time_minutes"] == 4
    assert rows[9]["requires_specialized_software"] is True
    assert rows[9]["content_codes"] == ["4.2"]



def test_biology_spec_parser_extracts_all_28_positions_and_official_metadata():
    from scripts.analyze_fipi_spec_positions import (
        parse_biology_exam_plan,
        validate_biology_exam_plan,
    )

    pages = []
    for number in range(1, 29):
        difficulty = "В" if number in {23, 24, 25, 26, 27, 28} else "П" if number in {6, 8, 10, 14, 16, 19, 20, 22} else "Б"
        score = 4 if number == 26 else 3 if number in {22, 23, 24, 25, 27, 28} else 2 if number in {2, 6, 7, 8, 10, 11, 12, 14, 15, 16, 17, 18, 19, 20} else 1
        pages.append({
            "page": 9 if number <= 18 else 10,
            "text": f"{number} Проверяемый элемент содержания позиции {number}\\n1.1, 1.2 3 {difficulty} {score}",
        })

    rows = parse_biology_exam_plan(pages)
    by_number = {row["exam_number"]: row for row in rows}
    validation = validate_biology_exam_plan(rows)

    assert len(rows) == 28
    assert validation["numbers_complete"] is True
    assert validation["missing_numbers"] == []
    assert validation["duplicate_numbers"] == []
    assert validation["short_answer_positions"] == 21
    assert validation["extended_answer_positions"] == 7
    assert validation["difficulty_counts"] == {"Б": 14, "П": 8, "В": 6}
    assert by_number[21]["part"] == 1
    assert by_number[22]["part"] == 2
    assert by_number[22]["answer_type"] == "extended"
    assert by_number[28]["answer_type"] == "extended"
    assert validation["direct_qid_mapping"] is False


def test_biology_spec_parser_handles_wrapped_rows_and_page_boundary():
    from scripts.analyze_fipi_spec_positions import parse_biology_exam_plan

    pages = [
        {
            "page": 9,
            "text": (
                "17 Эволюция живой природы. Множественный выбор\\n"
                "6.1–6.5 8 Б 2\\n"
                "18 Экосистемы и присущие им закономерности\\n"
                "7.1–7.6 6 Б 2"
            ),
        },
        {
            "page": 10,
            "text": (
                "19 Эволюция живой природы. Происхождение человека.\\n"
                "Экосистемы и присущие им закономерности.\\n"
                "6.1–6.5, 7.1–7.6 5 П 2\\n"
                "28 Решение задач по генетике на применение знаний\\n"
                "в новой ситуации\\n"
                "3.3 4 В 3"
            ),
        },
    ]

    rows = {row["exam_number"]: row for row in parse_biology_exam_plan(pages)}
    assert rows[17]["content_codes"] == ["6.1", "6.2", "6.3", "6.4", "6.5"]
    assert rows[19]["title"].startswith("Эволюция живой природы")
    assert rows[28]["title"].endswith("в новой ситуации")
    assert rows[28]["part"] == 2
    assert rows[28]["max_score"] == 3
