import json
import tempfile
import unittest
from pathlib import Path

from scripts.import_fipi_bank import _write_review_queue


class ReviewQueueTests(unittest.TestCase):
    def test_only_unclassified_tasks_are_marked_for_review(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            tasks = [
                {"qid": "q1", "guid": "g1", "question": "Вопрос 1", "kes": ["1.1"]},
                {"qid": "q2", "guid": "g2", "question": "Вопрос 2", "kes": ["2.2"]},
            ]
            classifications = {
                "q1": {
                    "exam_number": 1,
                    "topic": "Тема 1",
                    "source_url": "https://fipi.ru/example",
                    "classification_method": "unique_official_kes_code_position",
                    "validation_status": "auto_accepted_by_rule",
                }
            }
            path = _write_review_queue(
                Path(temp_dir), "demo", tasks, classifications=classifications
            )
            payload = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(payload["unresolved_count"], 1)
            self.assertEqual(payload["items"][0]["classification_status"], "classified")
            self.assertEqual(payload["items"][1]["classification_status"], "requires_review")
            self.assertEqual(payload["subjects"]["demo"]["q1"]["exam_number"], 1)
            self.assertIsNone(payload["subjects"]["demo"]["q2"]["exam_number"])


if __name__ == "__main__":
    unittest.main()
