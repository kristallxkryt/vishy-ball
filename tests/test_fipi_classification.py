import json
import tempfile
import unittest
from pathlib import Path

from scripts.import_fipi_bank import _auto_classify_unique_kes_positions


class UniqueKesClassificationTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.structure_path = Path(self.temp_dir.name) / "structure.json"
        payload = {
            "subjects": {
                "demo": {
                    "exam_numbers": [
                        {"exam_number": 1, "topics": ["3.5 Основы", "1.1 Общий код", "1.1.2 Частный код"]},
                        {"exam_number": 2, "topics": ["2.4 Другая тема"]},
                        {"exam_number": 3, "topics": ["1.1 Общая тема"]},
                    ]
                }
            }
        }
        self.structure_path.write_text(
            json.dumps(payload, ensure_ascii=False), encoding="utf-8"
        )

    def tearDown(self):
        self.temp_dir.cleanup()

    def classify(self, kes):
        return _auto_classify_unique_kes_positions(
            [{"qid": "q1", "kes": kes}], "demo", self.structure_path
        )

    def test_unique_two_level_code_is_accepted(self):
        result = self.classify(["3.5"])
        self.assertEqual(result["q1"]["exam_number"], 1)
        self.assertEqual(
            result["q1"]["classification_method"],
            "unique_official_kes_code_position",
        )

    def test_unique_three_level_code_is_accepted(self):
        result = self.classify(["1.1.2"])
        self.assertEqual(result["q1"]["exam_number"], 1)

    def test_code_used_in_multiple_positions_is_rejected(self):
        self.assertEqual(self.classify(["1.1"]), {})

    def test_unknown_code_is_rejected(self):
        self.assertEqual(self.classify(["9.9.9"]), {})

    def test_conflicting_codes_are_rejected(self):
        self.assertEqual(self.classify(["1.1.2", "2.4"]), {})

    def test_missing_kes_is_rejected(self):
        self.assertEqual(self.classify([]), {})


if __name__ == "__main__":
    unittest.main()
