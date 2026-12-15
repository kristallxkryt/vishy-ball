import unittest

from fastapi import HTTPException

from variants_routes import validate_single_exam_task_type


class TeacherVariantTypeTests(unittest.TestCase):
    def test_accepts_tasks_from_one_exam_number_and_answer_type(self):
        validate_single_exam_task_type([
            {"exam_number": 5, "task_type": "text"},
            {"exam_number": 5, "task_type": "text"},
        ])

    def test_rejects_mixed_exam_numbers(self):
        with self.assertRaises(HTTPException) as raised:
            validate_single_exam_task_type([
                {"exam_number": 5, "task_type": "text"},
                {"exam_number": 6, "task_type": "text"},
            ])
        self.assertEqual(raised.exception.status_code, 400)

    def test_rejects_mixed_answer_types(self):
        with self.assertRaises(HTTPException) as raised:
            validate_single_exam_task_type([
                {"exam_number": 5, "task_type": "text"},
                {"exam_number": 5, "task_type": "matching"},
            ])
        self.assertEqual(raised.exception.status_code, 400)

    def test_rejects_unclassified_exam_number(self):
        with self.assertRaises(HTTPException) as raised:
            validate_single_exam_task_type([
                {"exam_number": None, "task_type": "text"},
            ])
        self.assertEqual(raised.exception.status_code, 400)


if __name__ == "__main__":
    unittest.main()
