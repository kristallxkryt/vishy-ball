import json
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BANK_PATHS = [
    ROOT / "data" / "bank" / "ege_2027_math_probability_seed.json",
    ROOT / "data" / "bank" / "ege_2027_math_profile_seed.json",
]
STRUCTURE_PATH = ROOT / "data" / "bank" / "exam_structure_2027.json"


def load_bank():
    tasks = []
    for path in BANK_PATHS:
        tasks.extend(json.loads(path.read_text(encoding="utf-8"))["tasks"])
    return {"tasks": tasks}


def test_authored_math_batch_has_one_hundred_unique_tasks_per_position():
    bank = load_bank()
    expected = {
        ("math-basic", 1): 100,
        ("math-basic", 2): 100,
        ("math-basic", 4): 100,
        ("math-basic", 5): 100,
        ("math-basic", 17): 100,
        ("math-profile", 1): 100,
        ("math-profile", 2): 100,
        ("math-profile", 3): 100,
        ("math-profile", 4): 100,
        ("math-profile", 5): 100,
        ("math-profile", 5): 100,
        ("math-profile", 6): 100,
        ("math-profile", 7): 100,
        ("math-profile", 8): 100,
        ("math-profile", 9): 100,
        ("math-profile", 10): 100,
        ("math-profile", 11): 100,
        ("math-profile", 12): 100,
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
        if (task["subject_code"], task["exam_number"]) not in {
            ("math-basic", 5), ("math-profile", 4)
        }:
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



def test_basic_math_scale_and_fuel_word_problems_have_correct_answers():
    import re
    bank = load_bank()
    for task in bank["tasks"]:
        if task["subject_code"] != "math-basic" or task["exam_number"] != 2:
            continue
        scale = re.search(
            r"расстояние между пунктами равно (\d+) см\. Масштаб карты 1:(\d+)",
            task["question"],
        )
        if scale:
            expected = Decimal(scale.group(1)) * Decimal(scale.group(2)) / Decimal(100000)
            assert Decimal(task["answer"]) == expected
        fuel = re.search(
            r"Расход топлива автомобиля составляет (\d+) литров на 100 км\. Сколько литров потребуется на поездку длиной (\d+) км",
            task["question"],
        )
        if fuel:
            expected = Decimal(fuel.group(1)) * Decimal(fuel.group(2)) / Decimal(100)
            assert Decimal(task["answer"]) == expected


def test_profile_vector_volume_and_derivative_answers():
    import re
    bank = load_bank()
    for task in bank["tasks"]:
        subject, number = task["subject_code"], task["exam_number"]
        if subject != "math-profile":
            continue
        if number == 2:
            m = re.search(r"a=\((\d+); (\d+)\) и b=\((\d+); (\d+)\)", task["question"])
            assert m
            assert int(task["answer"]) == int(m.group(1))*int(m.group(3)) + int(m.group(2))*int(m.group(4))
        elif number == 3:
            m = re.search(r"измерения (\d+) см, (\d+) см и (\d+) см", task["question"])
            assert m
            assert int(task["answer"]) == int(m.group(1))*int(m.group(2))*int(m.group(3))
        elif number == 8:
            m = re.search(r"f\(x\)=(\d+)x² \+ (\d+)x \+ (\d+)\. Найдите значение производной f′\((\d+)\)", task["question"])
            assert m
            expected = 2*int(m.group(1))*int(m.group(4)) + int(m.group(2))
            assert int(task["answer"]) == expected
