import json
import re
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BANK_PATH = ROOT / "data" / "bank" / "ege_2027_math_profile_extended_seed.json"
STRUCTURE_PATH = ROOT / "data" / "bank" / "exam_structure_2027.json"


def load_bank():
    return json.loads(BANK_PATH.read_text(encoding="utf-8"))


def test_each_extended_profile_position_has_one_hundred_unique_manual_tasks():
    bank = load_bank()
    for number in range(13, 20):
        tasks = [
            t for t in bank["tasks"]
            if t["subject_code"] == "math-profile" and t["exam_number"] == number
        ]
        assert len(tasks) == 100
        assert len({t["question"] for t in tasks}) == 100
        for task in tasks:
            assert task["task_type"] == "long_text"
            assert task["checking_config"]["grading"]["mode"] == "manual"
            assert task["checking_config"]["grading"]["max_score"] == 2
            assert task["checking_config"]["grading"]["criteria"]


def test_extended_profile_positions_match_official_answer_types():
    bank = load_bank()
    structure = json.loads(STRUCTURE_PATH.read_text(encoding="utf-8"))
    official = {
        x["exam_number"]: x["answer_type"]
        for x in structure["subjects"]["math-profile"]["exam_numbers"]
    }
    assert all(official[t["exam_number"]] == "extended" for t in bank["tasks"])


def test_profile_stereometry_and_heron_answers_are_correct():
    for task in load_bank()["tasks"]:
        if task["exam_number"] == 14:
            m = re.search(r"измерения (\d+) см, (\d+) см и (\d+) см", task["question"])
            assert m
            a, b, c = map(int, m.groups())
            assert int(task["answer"].split()[0]) ** 2 == a*a+b*b+c*c
        elif task["exam_number"] == 17:
            m = re.search(r"равны (\d+) см, (\d+) см и (\d+) см", task["question"])
            assert m
            a, b, c = map(int, m.groups())
            p = (a+b+c)//2
            expected = int((p*(p-a)*(p-b)*(p-c))**0.5)
            assert int(task["answer"].split()[0]) == expected


def test_profile_parameter_and_finance_solutions_are_consistent():
    for task in load_bank()["tasks"]:
        if task["exam_number"] == 18:
            m = re.search(r"− (\d+) = 0", task["question"])
            assert m
            constant = int(m.group(1))
            threshold = int(constant ** 0.5)
            assert threshold * threshold == constant
            assert task["answer"] == f"a > {threshold}"
        elif task["exam_number"] == 16:
            m = re.search(r"положил в банк (\d+) рублей\. Банк начисляет (\d+)%", task["question"])
            assert m
            principal, rate = map(int, m.groups())
            expected = Decimal(principal) * (Decimal(1) + Decimal(rate)/100) ** 2
            amount = Decimal(task["answer"].split()[0])
            assert amount == expected.quantize(Decimal("0.01"))
