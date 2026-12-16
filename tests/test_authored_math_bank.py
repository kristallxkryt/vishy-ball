import json
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BANK_PATH = ROOT / "data" / "bank" / "ege_2027_math_probability_seed.json"
STRUCTURE_PATH = ROOT / "data" / "bank" / "exam_structure_2027.json"


def load_bank():
    return json.loads(BANK_PATH.read_text(encoding="utf-8"))


def test_authored_math_batch_has_one_hundred_unique_tasks_per_position():
    bank = load_bank()
    expected = {
        ("math-basic", 1): 100,
        ("math-basic", 5): 100,
        ("math-profile", 1): 100,
        ("math-profile", 4): 100,
    }
    for key, count in expected.items():
        subject, number = key
        tasks = [
            task for task in bank["tasks"]
            if task["subject_code"] == subject and task["exam_number"] == number
        ]
        assert len(tasks) == count
        assert len({task["question"] for task in tasks}) == count
        assert all(task["answer"] == task["checking_config"]["correct_answer"] for task in tasks)
        assert all(task.get("hint") and task.get("explanation") for task in tasks)


def test_authored_math_positions_match_official_structure_and_short_answer_format():
    bank = load_bank()
    structure = json.loads(STRUCTURE_PATH.read_text(encoding="utf-8"))
    for task in bank["tasks"]:
        positions = structure["subjects"][task["subject_code"]]["exam_numbers"]
        official = next(
            item for item in positions
            if item["exam_number"] == task["exam_number"]
        )
        assert official["answer_type"] == "short"
        assert task["task_type"] == "text"


def test_probability_answers_are_exact_finite_decimals():
    bank = load_bank()
    for task in bank["tasks"]:
        if task["exam_number"] not in (4, 5):
            continue
        explanation = task["explanation"]
        import re
        match = re.search(
            r"Благоприятных исходов (\d+), всего исходов (\d+).*?= ([0-9.]+)\.",
            explanation,
        )
        assert match
        favorable, total = int(match.group(1)), int(match.group(2))
        expected = Decimal(favorable) / Decimal(total)
        assert expected == Decimal(task["answer"])
