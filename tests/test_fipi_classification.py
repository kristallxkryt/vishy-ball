import json
import tempfile
import unittest
from pathlib import Path

from scripts.import_fipi_bank import (
    _auto_classify_official_page_positions,
    _auto_classify_unique_kes_positions,
    _load_classifications,
)


class UniqueKesClassificationTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.structure_path = Path(self.temp_dir.name) / "structure.json"
        payload = {
            "subjects": {
                "demo": {
                    "exam_numbers": [
                        {
                            "exam_number": 1,
                            "title": "Позиция 1",
                            "topics": [
                                "3.5 Основы",
                                "1.1 Общий код",
                                "1.1.2 Частный код",
                                "4.8 Первая тема",
                                "4.8 Вторая тема",
                            ],
                        },
                        {
                            "exam_number": 2,
                            "title": "Позиция 2",
                            "topics": ["2.4 Другая тема"],
                        },
                        {
                            "exam_number": 3,
                            "title": "Позиция 3",
                            "topics": ["1.1 Общая тема"],
                        },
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


    def test_russian_specification_kes_code_maps_to_its_official_position(self):
        result = _auto_classify_unique_kes_positions(
            [{"qid": "q1", "kes": ["3.8.6 Знаки препинания"]}],
            "russian",
        )
        self.assertEqual(result["q1"]["exam_number"], 18)
        self.assertIn("вводными", result["q1"]["topic"].lower())

    def test_unique_two_level_code_is_accepted(self):
        result = self.classify(["3.5"])
        self.assertEqual(result["q1"]["exam_number"], 1)
        self.assertEqual(result["q1"]["topic"], "Позиция 1")
        self.assertEqual(
            result["q1"]["classification_method"],
            "unique_official_kes_code_position",
        )

    def test_unique_three_level_code_is_accepted(self):
        result = self.classify(["1.1.2"])
        self.assertEqual(result["q1"]["exam_number"], 1)
        self.assertEqual(result["q1"]["topic"], "Позиция 1")

    def test_code_repeated_in_topics_of_same_position_is_accepted(self):
        result = self.classify(["4.8"])
        self.assertEqual(result["q1"]["exam_number"], 1)
        self.assertEqual(result["q1"]["topic"], "Позиция 1")

    def test_code_used_in_multiple_positions_is_rejected(self):
        self.assertEqual(self.classify(["1.1"]), {})

    def test_unknown_code_is_rejected(self):
        self.assertEqual(self.classify(["9.9.9"]), {})

    def test_conflicting_codes_are_rejected(self):
        self.assertEqual(self.classify(["1.1.2", "2.4"]), {})

    def test_missing_kes_is_rejected(self):
        self.assertEqual(self.classify([]), {})


    def test_position_title_is_accepted_by_classification_loader(self):
        classification_path = Path(self.temp_dir.name) / "classifications.json"
        classification_path.write_text(
            json.dumps(
                {
                    "subjects": {
                        "demo": {
                            "q1": {
                                "exam_number": 1,
                                "topic": "Позиция 1",
                                "source_url": "https://fipi.ru/ege/demoversii-specifikacii-kodifikatory",
                                "classification_method": "unique_official_kes_code_position",
                                "validation_status": "auto_accepted_by_rule",
                            }
                        }
                    }
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        result = _load_classifications(
            classification_path, "demo", self.structure_path
        )
        self.assertEqual(result["q1"]["topic"], "Позиция 1")

    def test_explicit_official_position_uses_position_title(self):
        result = _auto_classify_official_page_positions(
            [
                {
                    "qid": "q1",
                    "exam_number": 2,
                    "exam_number_source": "fipi_info_table:номер задания",
                }
            ],
            "demo",
            self.structure_path,
        )
        self.assertEqual(result["q1"]["exam_number"], 2)
        self.assertEqual(result["q1"]["topic"], "Позиция 2")


if __name__ == "__main__":
    unittest.main()
