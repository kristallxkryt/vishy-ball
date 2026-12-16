import ipaddress
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BANK_PATHS = [
    ROOT / "data" / "bank" / "ege_2027_informatics_seed.json",
    ROOT / "data" / "bank" / "ege_2027_informatics_positions_01_09_seed.json",
]
STRUCTURE_PATH = ROOT / "data" / "bank" / "exam_structure_2027.json"


def load_bank():
    tasks = []
    for path in BANK_PATHS:
        tasks.extend(json.loads(path.read_text(encoding="utf-8"))["tasks"])
    return {"tasks": tasks}


def test_informatics_batch_has_one_hundred_unique_tasks_per_position():
    bank = load_bank()
    for number in range(1, 15):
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



def test_informatics_encoding_executor_and_information_volume_answers():
    bank = load_bank()
    for task in bank["tasks"]:
        number = task["exam_number"]
        if number == 1:
            values = [int(x) for x in re.findall(r"\|\s*(\d+)\s*\|", task["question"])]
            # The first number in the markdown table is a row label; the next three are edge lengths.
            lengths = values[1:4]
            assert sum(lengths) == int(task["answer"])
        elif number == 4:
            bits = re.search(r"сообщение ([01]+)", task["question"]).group(1)
            code = {"00": "A", "01": "B", "10": "C", "11": "D"}
            decoded = "".join(code[bits[i:i+2]] for i in range(0, len(bits), 2))
            assert decoded == task["answer"]
        elif number == 5:
            m = re.search(r"числом (\d+).*?умножить текущее число на (\d+); прибавить (\d+)", task["question"])
            assert m
            start, multiplier, addend = map(int, m.groups())
            assert start*multiplier+addend == int(task["answer"])
        elif number == 6:
            m = re.search(r"для i от 1 до (\d+).*?прибавляется (\d+)·i", task["question"])
            assert m
            n, k = map(int, m.groups())
            assert k*n*(n+1)//2 == int(task["answer"])
        elif number == 7:
            m = re.search(r"размер ([0-9]+)×([0-9]+) пикселей\\. Для кодирования цвета каждого пикселя используется (\d+) бит", task["question"])
            assert m
            width, height, depth = map(int, m.groups())
            assert width*height*depth//8 == int(task["answer"])
        elif number == 8:
            m = re.search(r"содержит (\d+) различных символов.*?состоит из (\d+) символов", task["question"])
            assert m
            alphabet, length = map(int, m.groups())
            assert alphabet & (alphabet-1) == 0
            assert length*(alphabet.bit_length()-1) == int(task["answer"])
        elif number == 9:
            values = [int(x) for x in re.findall(r"\|\s*\d+\s*\|\s*(\d+)\s*\|", task["question"])]
            assert sum(values) == int(task["answer"])
        elif number == 2:
            assert task["answer"] in {"0", "1"}
