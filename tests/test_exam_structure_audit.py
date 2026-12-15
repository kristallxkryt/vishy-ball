import unittest

from scripts.audit_exam_structure import audit_structure, EXPECTED_SUBJECTS


class ExamStructureAuditTests(unittest.TestCase):
    def test_reports_missing_subjects(self):
        errors, reports = audit_structure({"subjects": {}})
        self.assertTrue(any("Отсутствуют предметы" in error for error in errors))
        self.assertEqual(reports, [])

    def test_detects_duplicate_exam_numbers(self):
        payload = {
            "subjects": {
                code: {
                    "exam_numbers": [
                        {"exam_number": 1, "topics": ["Тема"]},
                        {"exam_number": 1, "topics": ["Другая тема"]},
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
            "subjects": {
                code: {
                    "exam_numbers": [
                        {"exam_number": 1, "topics": ["1.1.1 Уникальный код", "2.3 Двухуровневый"]},
                        {"exam_number": 2, "topics": ["1.1.1 Повтор кода"]},
                    ]
                }
                for code in EXPECTED_SUBJECTS
            }
        }
        errors, reports = audit_structure(payload)
        self.assertEqual(errors, [])
        self.assertEqual(reports[0]["kes_codes"], 2)
        self.assertEqual(reports[0]["ambiguous_kes_codes"], 1)


if __name__ == "__main__":
    unittest.main()
