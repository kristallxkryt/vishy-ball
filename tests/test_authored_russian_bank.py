import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BANK_PATHS = [
    ROOT / "data" / "bank" / "ege_2027_russian_seed.json",
    ROOT / "data" / "bank" / "ege_2027_russian_positions_16_seed.json",
    ROOT / "data" / "bank" / "ege_2027_russian_positions_17_seed.json",
]
STRUCTURE_PATH = ROOT / "data" / "bank" / "exam_structure_2027.json"


def load_bank():
    tasks = []
    for path in BANK_PATHS:
        tasks.extend(json.loads(path.read_text(encoding="utf-8"))["tasks"])
    return {"tasks": tasks}


def test_russian_positions_1_to_3_have_one_hundred_unique_tasks():
    bank = load_bank()
    for number in (1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15):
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


def test_russian_position_3_checks_text_characteristics():
    tasks = [t for t in load_bank()["tasks"] if t["exam_number"] == 3]
    for task in tasks:
        assert task["task_type"] == "multiple_choice"
        assert len(task["options"]) == 5
        assert task["checking_config"]["correct_option_ids"] == ["1", "3", "4"]
        assert task["answer"] == "134"
        assert "Прочитайте текст" in task["question"]


def test_russian_positions_match_official_structure():
    bank = load_bank()
    structure = json.loads(STRUCTURE_PATH.read_text(encoding="utf-8"))
    official = {x["exam_number"]: x["answer_type"] for x in structure["subjects"]["russian"]["exam_numbers"]}
    for task in bank["tasks"]:
        if task["exam_number"] in (1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15):
            assert official[task["exam_number"]] == "short"



def test_russian_position_4_uses_multiple_correct_stress_answers():
    tasks = [t for t in load_bank()["tasks"] if t["exam_number"] == 4]
    for task in tasks:
        assert task["task_type"] == "multiple_choice"
        assert len(task["options"]) == 5
        correct = task["checking_config"]["correct_option_ids"]
        assert 2 <= len(correct) <= 4
        assert task["answer"] == "".join(correct)


def test_russian_position_5_contains_one_paronym_error():
    tasks = [t for t in load_bank()["tasks"] if t["exam_number"] == 5]
    for task in tasks:
        assert task["task_type"] == "text"
        sentence_block = task["question"].split("\n\n", 1)[1]
        assert len(re.findall(r"\b[A-ZА-ЯЁ]{5,}\b", sentence_block)) == 1
        assert task["checking_config"]["correct_answer"] == task["answer"]


def test_russian_position_6_has_both_lexical_correction_formats():
    tasks = [t for t in load_bank()["tasks"] if t["exam_number"] == 6]
    assert sum("исключив лишнее слово" in t["question"] for t in tasks) == 50
    assert sum("заменив употреблённое неверно слово" in t["question"] for t in tasks) == 50
    assert all(t["checking_config"]["correct_answer"] == t["answer"] for t in tasks)



def test_russian_position_7_has_one_grammar_form_error_per_task():
    tasks = [t for t in load_bank()["tasks"] if t["exam_number"] == 7]
    for task in tasks:
        assert task["task_type"] == "text"
        assert len(re.findall(r"(?m)^\d\) ", task["question"])) == 5
        assert task["checking_config"]["correct_answer"] == task["answer"]



def test_russian_position_8_maps_five_grammar_errors_to_nine_sentences():
    tasks = [t for t in load_bank()["tasks"] if t["exam_number"] == 8]
    for task in tasks:
        assert task["task_type"] == "text"
        assert len(re.findall(r"(?m)^\d\) ", task["question"])) == 9
        assert len(task["answer"]) == 5
        assert len(set(task["answer"])) == 5
        assert all(char in "123456789" for char in task["answer"])
        assert task["checking_config"]["correct_answer"] == task["answer"]



def test_russian_position_9_selects_rows_with_consistent_root_vowels():
    tasks = [t for t in load_bank()["tasks"] if t["exam_number"] == 9]
    for task in tasks:
        assert task["task_type"] == "multiple_choice"
        assert len(task["options"]) == 5
        correct = task["checking_config"]["correct_option_ids"]
        assert 2 <= len(correct) <= 3
        assert task["answer"] == "".join(correct)
        assert len(re.findall(r"(?m)^\d\) ", task["question"])) == 5



def test_russian_positions_10_and_11_select_rows_with_one_letter():
    for number in (10, 11, 12):
        tasks = [t for t in load_bank()["tasks"] if t["exam_number"] == number]
        for task in tasks:
            assert task["task_type"] == "multiple_choice"
            assert len(task["options"]) == 5
            correct = task["checking_config"]["correct_option_ids"]
            assert 2 <= len(correct) <= 3
            assert task["answer"] == "".join(correct)
            assert len(re.findall(r"(?m)^\d\) ", task["question"])) == 5



def test_russian_position_13_contains_both_not_spelling_variants():
    tasks = [t for t in load_bank()["tasks"] if t["exam_number"] == 13]
    assert sum("РАЗДЕЛЬНО" in t["question"] for t in tasks) == 50
    assert sum("СЛИТНО" in t["question"] for t in tasks) == 50
    for task in tasks:
        assert task["task_type"] == "multiple_choice"
        assert len(task["options"]) == 5
        assert task["answer"] == "".join(task["checking_config"]["correct_option_ids"])



def test_russian_position_14_covers_all_three_spelling_modes():
    tasks = [t for t in load_bank()["tasks"] if t["exam_number"] == 14]
    assert sum("ЧЕРЕЗ ДЕФИС" in t["question"] for t in tasks) == 34
    assert sum("РАЗДЕЛЬНО" in t["question"] for t in tasks) == 33
    assert sum("СЛИТНО" in t["question"] for t in tasks) == 33
    for task in tasks:
        assert task["task_type"] == "multiple_choice"
        assert len(task["options"]) == 5
        assert len(task["checking_config"]["correct_option_ids"]) == 3
        assert task["answer"] == "".join(task["checking_config"]["correct_option_ids"])



def test_russian_position_15_has_both_n_and_nn_variants():
    tasks = [t for t in load_bank()["tasks"] if t["exam_number"] == 15]
    assert sum("пишется НН" in t["question"] for t in tasks) == 50
    assert sum("пишется одна буква Н" in t["question"] for t in tasks) == 50
    for task in tasks:
        assert task["task_type"] == "text"
        assert len(task["answer"]) == 3
        assert all(char in "12345" for char in task["answer"])
        assert task["checking_config"]["correct_answer"] == task["answer"]



def test_russian_position_16_selects_sentences_needing_exactly_one_comma():
    tasks = [t for t in load_bank()["tasks"] if t["exam_number"] == 16]
    assert len(tasks) == 100
    assert len({t["question"] for t in tasks}) == 100
    for task in tasks:
        assert task["task_type"] == "multiple_choice"
        assert len(task["options"]) == 5
        assert 2 <= len(task["checking_config"]["correct_option_ids"]) <= 3
        assert task["answer"] == "".join(task["checking_config"]["correct_option_ids"])



def test_russian_position_17_marks_punctuation_boundaries():
    tasks = [t for t in load_bank()["tasks"] if t["exam_number"] == 17]
    assert len(tasks) == 100
    assert len({t["question"] for t in tasks}) == 100
    for task in tasks:
        assert task["task_type"] == "text"
        assert task["answer"]
        assert all(char in "12345" for char in task["answer"])
        assert task["checking_config"]["correct_answer"] == task["answer"]
