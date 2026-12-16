import ipaddress
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BANK_PATHS = [
    ROOT / "data" / "bank" / "ege_2027_informatics_seed.json",
    ROOT / "data" / "bank" / "ege_2027_informatics_positions_01_09_seed.json",
    ROOT / "data" / "bank" / "ege_2027_informatics_positions_11_27_seed.json",
]
STRUCTURE_PATH = ROOT / "data" / "bank" / "exam_structure_2027.json"


def load_bank():
    tasks = []
    for path in BANK_PATHS:
        tasks.extend(json.loads(path.read_text(encoding="utf-8"))["tasks"])
    return {"tasks": tasks}


def test_informatics_batch_has_one_hundred_unique_tasks_per_position():
    bank = load_bank()
    for number in range(1, 28):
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
            m = re.search(r"Длина, км \| (\d+) \| (\d+) \| (\d+) \|", task["question"])
            assert m
            assert sum(map(int, m.groups())) == int(task["answer"])
        elif number == 4:
            bits = re.search(r"Декодируйте сообщение ([01]+)", task["question"]).group(1)
            code = {"0": "A", "10": "B", "110": "C", "111": "D"}
            decoded = ""
            while bits:
                token = next(prefix for prefix in ("0", "10", "110", "111") if bits.startswith(prefix))
                decoded += code[token]
                bits = bits[len(token):]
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
            m = re.search(r"размер ([0-9]+)×([0-9]+) пикселей\. Для кодирования цвета каждого пикселя используется (\d+) бит", task["question"])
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



def test_informatics_positions_11_to_27_calculations():
    for task in load_bank()["tasks"]:
        number = task["exam_number"]
        question = task["question"]
        answer = task["answer"]
        if number == 11:
            m = re.search(r"содержит (\d+) символов\. Каждый символ кодируется (\d+) битами", question)
            assert m
            n, bits = map(int, m.groups())
            assert n*bits//8 == int(answer)
        elif number == 12:
            m = re.search(r"начинает с числа (\d+)\. Команда «прибавь (\d+)» выполняется (\d+) раз", question)
            assert m
            start, step, count = map(int, m.groups())
            assert start+step*count == int(answer)
        elif number == 13:
            m = re.search(r"от 1 до (\d+)\. Если i делится на (\d+)", question)
            assert m
            n, divisor = map(int, m.groups())
            k = n//divisor
            assert divisor*k*(k+1)//2 == int(answer)
        elif number == 16:
            m = re.search(r"F\(0\)=(\d+) и F\(n\)=F\(n−1\)\+(\d+).*?F\((\d+)\)", question)
            assert m
            initial, step, n = map(int, m.groups())
            assert initial+n*step == int(answer)
        elif number == 17:
            m = re.search(r"aᵢ=(\d+)i\+(\d+) при i от 1 до (\d+)\. Программа подсчитывает количество членов последовательности, которые делятся на (\d+)", question)
            assert m
            p, q, n, divisor = map(int, m.groups())
            expected = sum(1 for i in range(1, n+1) if (p*i+q)%divisor == 0)
            assert expected == int(answer)
        elif number == 18:
            m = re.search(r"записаны числа ([0-9, ]+)\. В ячейке", question)
            assert m
            values = [int(x.strip()) for x in m.group(1).split(",")]
            assert sum(values)/len(values) == float(answer)
        elif number == 19:
            n = int(re.search(r"лежит (\d+) фишек", question).group(1))
            assert answer == ("Первый" if n%3 else "Второй")
        elif number == 20:
            m = re.search(r"куче (\d+) камней.*?не меньше (\d+)", question)
            assert m
            start, target = map(int, m.groups())
            assert answer == ("Первый" if (target-start)%3 else "Второй")
        elif number == 21:
            labels = re.search(r"Исходы восьми конечных позиций слева направо: (.+?)\. Слово", question).group(1).split(", ")
            bits = [1 if label == "выигрыш" else 0 for label in labels]
            first_level = [max(bits[i], bits[i+1]) for i in range(0, 8, 2)]
            opponent_level = [min(first_level[i], first_level[i+1]) for i in (0, 2)]
            assert max(opponent_level) == int(answer)
        elif number == 22:
            m = re.search(r"состоит из (\d+) независимых операций\. Каждый из (\d+) одинаковых процессоров выполняет (\d+) операций", question)
            assert m
            jobs, processors, per_second = map(int, m.groups())
            assert int(answer) == (jobs+processors*per_second-1)//(processors*per_second)
        elif number == 23:
            m = re.search(r"существует (\d+) различных маршрутов, из B в C — (\d+), из C в D — (\d+)", question)
            assert m
            assert int(answer) == int(m.group(1))*int(m.group(2))*int(m.group(3))
        elif number == 24:
            text = re.search(r"Дана строка ([A-Z]+)\. Программа", question).group(1)
            assert text.count("A") == int(answer)
        elif number == 25:
            n = int(re.search(r"число (\d+) и вычисляет сумму", question).group(1))
            assert sum(map(int, str(n))) == int(answer)
        elif number == 26:
            values = [int(x.strip()) for x in re.search(r"массив целых чисел: ([0-9, ]+)", question).group(1).split(",")]
            assert sorted(values)[len(values)//2] == int(answer)
        elif number == 27:
            values = [int(x.strip()) for x in re.search(r"значения ([0-9, ]+)\. Найдите", question).group(1).split(",")]
            assert sum(values)/len(values) == float(answer)
