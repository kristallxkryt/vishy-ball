import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BANK_PATH = ROOT / "data" / "bank" / "ege_2027_russian_seed.json"
STRUCTURE_PATH = ROOT / "data" / "bank" / "exam_structure_2027.json"


def load_bank():
    return json.loads(BANK_PATH.read_text(encoding="utf-8"))


def test_russian_positions_1_to_3_have_one_hundred_unique_tasks():
    bank = load_bank()
    for number in (1, 2, 3):
        tasks = [t for t in bank["tasks"] if t["exam_number"] == number]
        assert len(tasks) == 100
        assert len({t["question"] for t in tasks}) == 100
        assert all(t.get("hint") and t.get("explanation") for t in tasks)
        assert all(t["answer"] for t in tasks)


def test_russian_position_1_requires_a_missing_pronoun():
    tasks = [t for t in load_bank()["tasks"] if t["exam_number"] == 1]
    assert all("___" in t["question"] for t in tasks)
    assert all(t["task_type"] == "text" for t in tasks)
    assert all(t["checking_config"]["correct_answer"] == t["answer"] for t in tasks)


def test_russian_position_2_has_multiple_choice_keys_and_five_definitions():
    tasks = [t for t in load_bank()["tasks"] if t["exam_number"] == 2]
    for task in tasks:
        assert task["task_type"] == "multiple_choice"
        assert len(task["options"]) == 5
        assert task["checking_config"]["correct_option_ids"] == ["1", "3", "5"]
        assert task["answer"] == "135"


def test_russian_position_3_uses_the_five_functional_styles():
    tasks = [t for t in load_bank()["tasks"] if t["exam_number"] == 3]
    for task in tasks:
        assert task["task_type"] == "single_choice"
        assert len(task["options"]) == 5
        assert task["checking_config"]["correct_option_id"] == task["answer"]
        assert task["options"][int(task["answer"])-1]["label"] in {
            "научный", "официально-деловой", "публицистический", "художественный", "разговорный"
        }


def test_russian_positions_match_official_structure():
    bank = load_bank()
    structure = json.loads(STRUCTURE_PATH.read_text(encoding="utf-8"))
    official = {x["exam_number"]: x["answer_type"] for x in structure["subjects"]["russian"]["exam_numbers"]}
    for task in bank["tasks"]:
        if task["exam_number"] in (1, 2, 3):
            assert official[task["exam_number"]] == "short"
