import ipaddress
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BANK_PATH = ROOT / "data" / "bank" / "ege_2027_informatics_seed.json"
STRUCTURE_PATH = ROOT / "data" / "bank" / "exam_structure_2027.json"


def load_bank():
    return json.loads(BANK_PATH.read_text(encoding="utf-8"))


def test_informatics_batch_has_one_hundred_unique_tasks_per_position():
    bank = load_bank()
    for number in (10, 14):
        tasks = [
            task for task in bank["tasks"]
            if task["subject_code"] == "informatics" and task["exam_number"] == number
        ]
        assert len(tasks) == 100
        assert len({task["question"] for task in tasks}) == 100
        assert all(task["answer"] == task["checking_config"]["correct_answer"] for task in tasks)
        assert all(task.get("hint") and task.get("explanation") for task in tasks)


def test_informatics_positions_match_official_structure():
    bank = load_bank()
    structure = json.loads(STRUCTURE_PATH.read_text(encoding="utf-8"))
    positions = structure["subjects"]["informatics"]["exam_numbers"]
    for task in bank["tasks"]:
        official = next(x for x in positions if x["exam_number"] == task["exam_number"])
        assert official["answer_type"] == "short"
        assert task["task_type"] == "text"


def test_subnet_tasks_have_correct_network_addresses():
    for task in load_bank()["tasks"]:
        if task["exam_number"] != 10:
            continue
        match = re.search(
            r"IPv4-адрес ([0-9]+(?:\.[0-9]+){3}) и маска подсети ([0-9]+(?:\.[0-9]+){3})",
            task["question"],
        )
        assert match
        interface = ipaddress.ip_interface(f"{match.group(1)}/{match.group(2)}")
        assert str(interface.network.network_address) == task["answer"]


def test_positional_system_tasks_have_correct_decimal_answers():
    for task in load_bank()["tasks"]:
        if task["exam_number"] != 14:
            continue
        match = re.search(
            r"Число ([0-9A-F]+) записано в системе счисления с основанием (\d+)",
            task["question"],
        )
        assert match
        representation, base = match.group(1), int(match.group(2))
        assert int(representation, base) == int(task["answer"])
