import unittest

from scripts.audit_exam_structure import audit_structure, EXPECTED_SUBJECTS


OFFICIAL_SOURCE = "https://fipi.ru/ege/demoversii-specifikacii-kodifikatory"


class ExamStructureAuditTests(unittest.TestCase):

    def test_committed_2027_structure_passes_full_audit(self):
        structure_path = (
            __import__("pathlib").Path(__file__).resolve().parents[1]
            / "data" / "bank" / "exam_structure_2027.json"
        )
        payload = __import__("json").loads(
            structure_path.read_text(encoding="utf-8")
        )
        errors, reports = audit_structure(payload)
        self.assertEqual(errors, [])
        self.assertEqual(len(reports), 16)
        self.assertEqual(sum(row["exam_numbers"] for row in reports), 450)


    def test_required_2027_number_ranges_for_math_russian_and_informatics(self):
        structure_path = (
            __import__("pathlib").Path(__file__).resolve().parents[1]
            / "data" / "bank" / "exam_structure_2027.json"
        )
        payload = __import__("json").loads(
            structure_path.read_text(encoding="utf-8")
        )
        expected = {
            "math-basic": list(range(1, 22)),
            "math-profile": list(range(1, 20)),
            "russian": list(range(1, 28)),
            "informatics": list(range(1, 28)),
        }
        for subject, numbers in expected.items():
            actual = sorted(
                group["exam_number"]
                for group in payload["subjects"][subject]["exam_numbers"]
            )
            self.assertEqual(
                actual,
                numbers,
                f"Неполный или некорректный диапазон номеров ЕГЭ: {subject}",
            )

    def test_reports_missing_subjects(self):
        errors, reports = audit_structure({"subjects": {}})
        self.assertTrue(any("Отсутствуют предметы" in error for error in errors))
        self.assertEqual(reports, [])

    def test_detects_duplicate_exam_numbers(self):
        payload = {
            "source_index": OFFICIAL_SOURCE,
            "subjects": {
                code: {
                    "exam_numbers": [
                        {"exam_number": 1, "title": "Позиция 1", "topics": ["Тема"]},
                        {"exam_number": 1, "title": "Позиция 1 повтор", "topics": ["Другая тема"]},
                    ]
                }
                for code in EXPECTED_SUBJECTS
            }
        }
        errors, reports = audit_structure(payload)
        self.assertTrue(any("повторяется номер задания ЕГЭ 1" in error for error in errors))
        self.assertEqual(len(reports), len(EXPECTED_SUBJECTS))

    def test_counts_unique_and_ambiguous_kes_codes(self):
        payload = {
            "source_index": OFFICIAL_SOURCE,
            "subjects": {
                code: {
                    "exam_numbers": [
                        {"exam_number": 1, "title": "Позиция 1", "topics": ["1.1.1 Уникальный код", "2.3 Двухуровневый"]},
                        {"exam_number": 2, "title": "Позиция 2", "topics": ["1.1.1 Повтор кода"]},
                    ]
                }
                for code in EXPECTED_SUBJECTS
            }
        }
        errors, reports = audit_structure(payload)
        self.assertEqual(errors, [])
        self.assertEqual(reports[0]["kes_codes"], 2)
        self.assertEqual(reports[0]["ambiguous_kes_codes"], 1)

    def test_detects_gaps_in_exam_numbering(self):
        payload = {
            "source_index": OFFICIAL_SOURCE,
            "subjects": {
                code: {
                    "exam_numbers": [
                        {"exam_number": 1, "title": "Позиция 1", "topics": ["Тема"]},
                        {"exam_number": 3, "title": "Позиция 3", "topics": ["Тема"]},
                    ]
                }
                for code in EXPECTED_SUBJECTS
            }
        }
        errors, _ = audit_structure(payload)
        self.assertTrue(any("пропущены номера заданий 2" in error for error in errors))


    def test_rejects_russian_archive_as_another_subject_source(self):
        payload = {
            "subjects": {
                code: {
                    "source": (
                        "https://doc.fipi.ru/ege/demoversii-specifikacii-kodifikatory/2027/ru_11_2027.zip"
                        if code == "physics" else OFFICIAL_SOURCE
                    ),
                    "exam_numbers": [
                        {"exam_number": 1, "title": "Позиция 1", "topics": ["Тема"]},
                    ],
                }
                for code in EXPECTED_SUBJECTS
            }
        }
        errors, _ = audit_structure(payload)
        self.assertTrue(any("ссылка ведёт на архив русского языка" in error for error in errors))


    def test_rejects_non_fipi_source(self):
        payload = {
            "source_index": "https://example.com/specification.pdf",
            "subjects": {
                code: {
                    "exam_numbers": [
                        {"exam_number": 1, "title": "Позиция 1", "topics": ["Тема"]},
                    ]
                }
                for code in EXPECTED_SUBJECTS
            }
        }
        errors, _ = audit_structure(payload)
        self.assertTrue(any("официальный источник ФИПИ" in error for error in errors))


if __name__ == "__main__":
    unittest.main()
