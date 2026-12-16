"""Conservative, deterministic auto-classification for FIPI review queues.

Accepts unique official KES-to-position matches and narrowly defined task forms
from official 2027 specifications. Ambiguous cases remain exceptions. This
script never generates answer keys or writes to SQLite.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
OFFICIAL_INDEX = "https://fipi.ru/ege/demoversii-specifikacii-kodifikatory"
TRUSTED_HOSTS = {"fipi.ru", "www.fipi.ru", "ege.fipi.ru", "doc.fipi.ru"}
ORAL_SUBJECTS = {"english", "german", "french", "spanish", "chinese"}


def normalize(value: str) -> str:
    value = unicodedata.normalize("NFKC", str(value)).casefold().replace("ё", "е")
    return re.sub(r"[^a-zа-я0-9]+", " ", value).strip()


def load_json(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"{path}: expected a JSON object")
    return data


def official_topics(structure: dict, subject: str) -> dict[int, list[str]]:
    subject_data = structure.get("subjects", {}).get(subject, {})
    result: dict[int, list[str]] = {}
    for group in subject_data.get("exam_numbers", []):
        number = group.get("exam_number")
        if not isinstance(number, int) or isinstance(number, bool):
            continue
        topics = [str(x).strip() for x in group.get("topics", []) if str(x).strip()]
        explicit_codes = group.get("kes_codes", [])
        if isinstance(explicit_codes, list):
            topics.extend(str(code).strip() for code in explicit_codes if str(code).strip())
        if topics:
            result[number] = topics
    return result

def official_titles(structure: dict, subject: str) -> dict[int, str]:
    subject_data = structure.get("subjects", {}).get(subject, {})
    return {
        group["exam_number"]: str(group.get("title") or "").strip()
        for group in subject_data.get("exam_numbers", [])
        if isinstance(group, dict)
        and isinstance(group.get("exam_number"), int)
        and not isinstance(group.get("exam_number"), bool)
        and str(group.get("title") or "").strip()
    }


def extract_kes_codes(values: list[str]) -> list[str]:
    codes: list[str] = []
    for value in values:
        for code in re.findall(r"(?<!\d)(\d+(?:\.\d+){1,3})(?![\d.])", str(value)):
            if code not in codes:
                codes.append(code)
    return codes


LITERATURE_SPECIFICATION_URL = "https://doc.fipi.ru/ege/demoversii-specifikacii-kodifikatory/2027/li_11_2027.zip"


def classify_literature_specification_form(
    item: dict,
    allowed: dict[int, list[str]],
    titles: dict[int, str] | None = None,
) -> dict | None:
    """Classify only literature task forms explicitly separated in the official specification."""
    answer_type = normalize(item.get("answer_type") or "")
    question = normalize(item.get("question") or "")
    kes_text = normalize(" ".join(str(value) for value in (item.get("kes") or [])))
    evidence_text = f"{kes_text} {question}".strip()

    if "развернутый альтернативный" in answer_type:
        number = 11
        evidence = "FIPI marks the item as an alternative extended response; the official specification assigns the alternative essay to task 11.1-11.5."
    else:
        if "развернутый ответ" not in answer_type:
            return None
        prose_markers = (
            "прозаическ", "эпос", "драм", "роман",
            "рассказ", "повест", "пьес",
        )
        poetry_markers = (
            "стихотворн", "лирик", "поэз",
            "стихотвор",
        )
        prose = any(marker in evidence_text for marker in prose_markers)
        poetry = any(marker in evidence_text for marker in poetry_markers)
        if prose == poetry:
            return None
        is_comparison = bool(re.search(r"сопостав|сравнит", question))
        is_text_supported_analysis = "с опорой на текст произведения" in question
        if not is_comparison and not is_text_supported_analysis:
            return None
        if poetry:
            number = 10 if is_comparison else 9
            evidence = (
                "The official literature specification assigns extended comparison of poems to task 10."
                if is_comparison
                else "The official literature specification assigns text-supported extended analysis of lyric works to task 9."
            )
        else:
            number = 5 if is_comparison else 4
            evidence = (
                "The official literature specification assigns extended comparison of prose/drama works to task 5."
                if is_comparison
                else "The official literature specification assigns text-supported extended analysis of prose/drama works to task 4."
            )

    if number not in allowed:
        return None
    title = (titles or {}).get(number, "")
    if not title:
        return None
    return {
        "exam_number": number,
        "topic": title,
        "source_url": LITERATURE_SPECIFICATION_URL,
        "classification_method": "official_literature_specification_task_form",
        "classification_evidence": evidence,
        "requires_human_review": False,
        "validation_status": "auto_accepted_by_rule",
        "answer_key_verified": False,
        "task_semantic_validation": "not_performed",
    }


MATH_SPECIFICATION_URL = "https://doc.fipi.ru/ege/demoversii-specifikacii-kodifikatory/2027/ma_11_2027.zip"


def classify_math_basic_task_form(
    item: dict,
    allowed: dict[int, list[str]],
    titles: dict[int, str] | None = None,
) -> dict | None:
    """Accept only unambiguous basic-math task forms named in the official specification."""
    answer_type = normalize(item.get("answer_type") or "")
    question = normalize(item.get("question") or "")
    if "краткий ответ" not in answer_type:
        return None

    number = None
    evidence = ""
    if "вероятност" in question and ("найдите вероятность" in question or "вероятность того" in question):
        number = 5
        evidence = "The question explicitly asks for an event probability; the official basic-math specification assigns probability to task 5."
    elif re.search(r"найдите корень уравнения|решите уравнение", question):
        number = 17
        evidence = "The question explicitly asks to solve an equation or find its root; the official basic-math specification assigns equations to task 17."
    elif "производн" in question and ("касательн" in question or "график функции" in question):
        number = 7
        evidence = "The question explicitly asks about a function derivative/its tangent graph; the official basic-math specification assigns functions and derivatives to task 7."
    elif re.search(r"решите неравенств|найдите решени.{0,20}неравенств|система.{0,15}неравенств", question):
        number = 18
        evidence = "The question explicitly asks to solve an inequality; the official basic-math specification assigns inequalities to task 18."
    elif re.search(r"докажите|обоснуйте", question) and re.search(r"следует ли|верно ли утверждени|доказательств", question):
        number = 8
        evidence = "The short-response task explicitly asks for a proof or justification, matching the official basic-math reasoning position."

    if number is None or number not in allowed:
        return None
    title = (titles or {}).get(number, "")
    if not title:
        return None
    return {
        "exam_number": number,
        "topic": title,
        "source_url": MATH_SPECIFICATION_URL,
        "classification_method": "official_math_basic_specification_task_form",
        "classification_evidence": evidence,
        "requires_human_review": False,
        "validation_status": "auto_accepted_by_rule",
        "answer_key_verified": False,
        "task_semantic_validation": "not_performed",
    }



def _official_form_entry(
    number: int,
    allowed: dict[int, list[str]],
    titles: dict[int, str] | None,
    source_url: str,
    method: str,
    evidence: str,
) -> dict | None:
    if number not in allowed:
        return None
    title = (titles or {}).get(number, "")
    if not title:
        return None
    return {
        "exam_number": number,
        "topic": title,
        "source_url": source_url,
        "classification_method": method,
        "classification_evidence": evidence,
        "requires_human_review": False,
        "validation_status": "auto_accepted_by_rule",
        "answer_key_verified": False,
        "task_semantic_validation": "not_performed",
    }


BIOLOGY_SPECIFICATION_URL = OFFICIAL_INDEX


def classify_biology_task_form(
    item: dict,
    allowed: dict[int, list[str]],
    titles: dict[int, str] | None = None,
) -> dict | None:
    """Classify only biology forms whose answer format and task wording identify one KIM position."""
    question = normalize(item.get("question") or "")
    kes = normalize(" ".join(str(x) for x in (item.get("kes") or [])))
    text = f"{question} {kes}".strip()
    answer_type = normalize(item.get("answer_type") or "")
    if not question:
        return None

    is_short = "краткий ответ" in answer_type
    is_extended = "развернутый ответ" in answer_type
    number = None
    evidence = ""

    # Part 2 genetics is position 28; the short-response Mendelian task is position 4.
    if (
        re.search(r"скрещиван|генотип|фенотип|аллел|расщеплен|гамет|родител", text)
        and re.search(r"схем[ауе].{0,30}скрещиван|сцепленн.{0,25}наследован|генеалогическ.{0,25}анализ|определите генотип|генотип.{0,30}родител", question)
    ):
        if is_extended:
            number = 28
            evidence = "The extended-response item explicitly requires a genetic cross scheme, linkage analysis, or pedigree/genotype analysis."
        elif is_short and re.search(r"потомств|вероятност|соотношени|доля|процент|какие генотип", question):
            number = 4
            evidence = "The short-response item asks for inheritance outcomes or probabilities in a genetic cross."

    # The short-response experimental-data task is distinct from extended experimental methodology/conclusions.
    if number is None and is_short and (
        re.search(r"график|диаграмм|таблиц", question)
        and re.search(r"эксперимент|опыт|контрольн|влияни|изменени|зависимост|показател", text)
        and re.search(r"вывод|результат|данн|сравнит|определите.*измен", question)
    ):
        number = 21
        evidence = "The short-response item interprets experimental results presented as a graph, chart, or data table."

    if number is None and is_extended and (
        re.search(r"цель исследован|сформулируйте гипотез|независимая переменн|зависимая переменн|контрольн.{0,20}опыт", question)
        and re.search(r"эксперимент|опыт|исследован", text)
    ):
        number = 22
        evidence = "The extended-response item explicitly asks for experimental purpose, hypothesis, or variables."

    if number is None and is_extended and (
        re.search(r"сформулируйте вывод|сделайте вывод|составьте прогноз|спрогнозируйте", question)
        and re.search(r"эксперимент|опыт|результат|данн|таблиц|график", text)
    ):
        number = 23
        evidence = "The extended-response item explicitly asks for a conclusion or prediction based on experimental results."

    if number is None and is_short and (
        re.search(r"процент|сколько нуклеотид|число нуклеотид|количество.*аминокислот|длина.*молекул|масса.*молекул", question)
        and re.search(r"днк|дезоксирибонуклеин|рнк|нуклеотид|аминокислот|белк", text)
        and re.search(r"найдите|определите|вычислите|рассчитайте", question)
    ):
        number = 3
        evidence = "The short-response item requires a quantitative calculation involving biological molecules or their composition."

    if number is None and is_short and (
        re.search(r"метод биологическ|какой метод|назовите метод|установите соответствие.*метод", question)
        and re.search(r"наблюден|эксперимент|измерен|микроскоп|центрифуг|сравнен|моделирован", text)
    ):
        number = 2
        evidence = "The short-response task explicitly identifies or matches a biological research method."

    if number is None:
        return None
    return _official_form_entry(
        number, allowed, titles, BIOLOGY_SPECIFICATION_URL,
        "official_biology_specification_task_form", evidence,
    )

INFORMATICS_SPECIFICATION_URL = OFFICIAL_INDEX


def classify_informatics_task_form(
    item: dict,
    allowed: dict[int, list[str]],
    titles: dict[int, str] | None = None,
) -> dict | None:
    """Accept distinctive informatics task forms; leave broad programming topics unresolved."""
    question = normalize(item.get("question") or "")
    if not question:
        return None

    number = None
    evidence = ""
    if re.search(r"маск[ауы].{0,35}подсет|ip адрес|адрес сети|подсет", question):
        number, evidence = 10, "The question explicitly concerns IP addressing or subnet masks."
    elif re.search(r"услови[ея].{0,25}фано|кодировани.{0,30}декодировани|однозначно декодируем", question):
        number, evidence = 4, "The task explicitly concerns prefix-code construction or decoding (including the Fano condition)."
    elif re.search(r"таблиц[ауы].{0,20}истинност|постройте таблицу истинност", question):
        number, evidence = 2, "The question explicitly requires a logical truth table."
    elif re.search(r"информационн.{0,25}объем.{0,25}сообщен|информационн.{0,25}объём.{0,25}сообщен", question):
        number, evidence = 11, "The task explicitly asks for the information volume of a message."
    elif re.search(r"формул[а-я]{0,3}.{0,20}(хартли|шеннон)|энтропи[яию].{0,25}информац", question):
        number, evidence = 8, "The task explicitly invokes Hartley/Shannon information measures."
    elif re.search(r"переведите.{0,35}(двоич|восьмерич|шестнадцатич)|систем[ауы].{0,20}счислен", question):
        number, evidence = 14, "The task explicitly requires conversion or operations in positional numeral systems."
    elif (
        re.search(r"размер|объем|объём|информационн", question)
        and re.search(r"изображен|пиксел|разрешени|глубин.{0,15}цвет|частот.{0,15}дискрет|аудио|звуков", question)
    ):
        number, evidence = 7, "The task calculates graphical or audio information volume from encoding parameters."
    elif re.search(r"реляционн.{0,20}баз|баз[ауы].{0,20}данн|запрос.{0,20}выборк", question):
        number, evidence = 3, "The task explicitly concerns searching or querying a relational database."
    elif re.search(r"пут.{0,20}граф|маршрут.{0,20}граф|граф.{0,30}(пут|маршрут)|матриц[ауы].{0,20}смежност", question):
        number, evidence = 23, "The task explicitly analyzes paths or routes in a graph."
    elif re.search(r"ход.{0,25}исполнен.{0,25}алгоритм|анализ.{0,25}ход.{0,25}алгоритм", question):
        number, evidence = 13, "The task explicitly asks to analyze the execution trace of an algorithm."
    elif (
        re.search(r"логическ.{0,20}выражен|законы логик|логическ.{0,20}тождеств", question)
        and re.search(r"упрост|преобраз|эквивалент|тождеств|законы логик", question)
    ):
        number, evidence = 15, "The task explicitly requires logical-expression transformations or application of logic laws."
    elif re.search(r"параллельн.{0,20}вычислен|многопроцессорн.{0,20}систем|распределенн.{0,20}вычислен", question):
        number, evidence = 22, "The task explicitly concerns parallel or distributed computing."
    elif re.search(r"кластеризац.{0,20}данн|постройте.{0,25}модел.{0,25}данн|сформируйте.{0,25}модел.{0,25}данн|анализ.{0,25}данн.{0,25}обоснуйте.{0,25}модел", question):
        number, evidence = 27, "The prompt explicitly requires constructing or justifying a data model."
    elif re.search(r"выигрышн.{0,20}стратег|стратеги.{0,20}выигрыш", question):
        if re.search(r"дерев[оа].{0,30}игр|постройте дерев", question):
            number, evidence = 21, "The task explicitly requires a game tree and winning strategy."
        elif re.search(r"найдите|определите|укажите", question):
            number, evidence = 20, "The task explicitly asks to determine a winning strategy."
    elif (
        re.search(r"информационн.{0,20}модел|схем[ауы].{0,35}(объект|процесс|соединен|дорог)|графическ.{0,20}модел", question)
        and re.search(r"определите|используя|представлен|по схем|по графическ", question)
    ):
        number, evidence = 1, "The prompt explicitly identifies a schematic or graphical information model, not a generic spreadsheet."
    if number is None:
        return None
    return _official_form_entry(
        number, allowed, titles, INFORMATICS_SPECIFICATION_URL,
        "official_informatics_specification_task_form", evidence,
    )

MATH_PROFILE_SPECIFICATION_URL = MATH_SPECIFICATION_URL


def classify_math_profile_task_form(item: dict, allowed: dict[int, list[str]], titles: dict[int, str] | None = None) -> dict | None:
    question = normalize(item.get("question") or "")
    answer_type = normalize(item.get("answer_type") or "")
    if not question or "развернутый ответ" not in answer_type:
        return None
    number = None
    evidence = ""
    if re.search(r"параметр|при каких значениях", question) and re.search(r"уравнен|неравен|систем|корн", question):
        number, evidence = 18, "The extended-response task explicitly asks for a parameter-dependent equation, inequality, or solution set."
    elif re.search(r"делимост|делится на|остаток от делени|прост.{0,15}числ|натуральн.{0,15}числ", question) and re.search(r"докаж|обосну|доказательств|всех цел", question):
        number, evidence = 19, "The extended-response task explicitly requires a number-theory proof or divisibility argument."
    elif re.search(r"кредит|вклад|аннуитет|погашен|платеж|платежа|процентн.{0,15}ставк", question):
        number, evidence = 16, "The extended-response task explicitly concerns financial mathematics such as loans, deposits, or annuity payments."
    elif re.search(r"призм|пирамид|цилиндр|конус|сфер|параллелепипед|куб|плоскост.{0,15}пространств", question):
        number, evidence = 14, "The extended-response task explicitly concerns spatial geometry (stereometry)."
    elif re.search(r"треуголь|окружност|вписанн.{0,15}угол|описанн.{0,15}окруж|трапец|ромб|параллелограмм", question):
        number, evidence = 17, "The extended-response task explicitly concerns plane geometry (planimetry)."
    if number is None:
        return None
    return _official_form_entry(number, allowed, titles, MATH_PROFILE_SPECIFICATION_URL, "official_math_profile_specification_task_form", evidence)


LANGUAGE_WRITING_SPECIFICATION_URL = OFFICIAL_INDEX
LANGUAGE_WRITING_SUBJECTS = {"english", "german", "french", "spanish", "chinese"}


def classify_language_writing_task_form(
    item: dict,
    subject: str,
    allowed: dict[int, list[str]],
    titles: dict[int, str] | None = None,
) -> dict | None:
    """Classify only explicitly identified writing formats; do not infer audio/reading item numbers."""
    question = normalize(item.get("question") or "")
    answer_type = normalize(item.get("answer_type") or "")
    if not question or not (
        "развернутый ответ" in answer_type or "extended" in answer_type
    ):
        return None
    email_number = 28 if subject == "chinese" else 37
    essay_number = 29 if subject == "chinese" else 38
    number = None
    evidence = ""
    if re.search(r"электронн.{0,15}письм|электронн.{0,15}сообщен|e mail|email|напишите письмо|write.{0,12}email|write.{0,12}e mail", question):
        number = email_number
        evidence = "The extended-response item explicitly requires an email or electronic message."
    elif re.search(r"развернут.{0,15}высказыван|write.{0,12}essay|write.{0,12}text|express.{0,15}opinion|your opinion|comment on the statement", question):
        number = essay_number
        evidence = "The extended-response item explicitly requires a developed written statement or opinion text."
    if number is None:
        return None
    return _official_form_entry(
        number, allowed, titles, LANGUAGE_WRITING_SPECIFICATION_URL,
        "official_language_writing_task_form", evidence,
    )


PHYSICS_SPECIFICATION_URL = OFFICIAL_INDEX


def classify_physics_task_form(item: dict, allowed: dict[int, list[str]], titles: dict[int, str] | None = None) -> dict | None:
    question = normalize(item.get("question") or "")
    answer_type = normalize(item.get("answer_type") or "")
    if not question:
        return None
    short = "краткий ответ" in answer_type
    extended = "развернутый ответ" in answer_type
    number = None
    evidence = ""
    if short and re.search(r"цена деления|погрешност|абсолютн.{0,15}погреш|относительн.{0,15}погреш", question):
        number, evidence = 19, "The short-response task explicitly asks for a measurement uncertainty or instrument scale division."
    elif short and re.search(r"спланируйте эксперимент|предложите эксперимент|план эксперимент", question) and re.search(r"измер|оборудован|зависимост|величин", question):
        number, evidence = 20, "The short-response task explicitly asks to plan a physics experiment and identify measurements or equipment."
    elif extended and re.search(r"обоснуйте применимость модели|обоснуйте использование модели|модель материальной точки|модель абсолютно твердого тела", question):
        number, evidence = 26, "The extended-response task explicitly requires justification of a mechanics model."
    elif extended and re.search(r"качественн.{0,20}задач|объясните качественно|обоснуйте", question) and re.search(r"электрическ|магнитн|электромагнит|индукц|электрическ.{0,15}ток", question):
        number, evidence = 21, "The extended-response task is explicitly qualitative and concerns electrodynamics."
    elif extended and re.search(r"рассчитайте|определите|найдите", question) and re.search(r"температур|теплот|внутренн.{0,15}энерг|газов.{0,15}процесс|давлени", question) and re.search(r"нескольк.{0,15}этап|два этап|сначала.{0,80}затем", question):
        number, evidence = 24, "The extended-response task explicitly combines multiple stages of a thermal process."
    elif extended and re.search(r"рассчитайте|определите|найдите", question) and re.search(r"температур|теплот|внутренн.{0,15}энерг|газов.{0,15}процесс|давлени", question):
        number, evidence = 23, "The extended-response calculation explicitly concerns molecular physics or thermodynamics."
    elif extended and re.search(r"рассчитайте|определите|найдите", question) and re.search(r"скорост|ускорени|импульс|траектор|сила тяжест|трени|механическ.{0,15}работ", question):
        number, evidence = 22, "The extended-response calculation explicitly concerns mechanics."
    elif extended and re.search(r"рассчитайте|определите|найдите", question) and re.search(r"электрическ.{0,15}ток|напряжени|сопротивлени|конденсатор|электрическ.{0,15}заряд|электрическ.{0,15}мощност|магнитн.{0,15}поток", question):
        number, evidence = 25, "The extended-response calculation explicitly concerns electrodynamics."
    if number is None:
        return None
    return _official_form_entry(number, allowed, titles, PHYSICS_SPECIFICATION_URL, "official_physics_specification_task_form", evidence)


CHEMISTRY_SPECIFICATION_URL = OFFICIAL_INDEX


def classify_chemistry_task_form(item: dict, allowed: dict[int, list[str]], titles: dict[int, str] | None = None) -> dict | None:
    question = normalize(item.get("question") or "")
    answer_type = normalize(item.get("answer_type") or "")
    if not question or "развернутый ответ" not in answer_type:
        return None
    number = None
    evidence = ""
    if re.search(r"электронн.{0,15}баланс|метод электронного баланса", question) and re.search(r"окислитель|восстановител|коэффициент", question):
        number, evidence = 29, "The extended-response task explicitly requires an oxidation-reduction electron balance."
    elif re.search(r"полное ионное уравнен|сокращенное ионное уравнен|сокращённое ионное уравнен|молекулярное уравнение", question) and re.search(r"ионн.{0,15}обмен|реакци.{0,20}раствор", question):
        number, evidence = 30, "The extended-response task explicitly requires molecular and ionic equations for an ion-exchange reaction."
    elif re.search(r"цепочк.{0,20}превращен|осуществите превращен|напишите уравнени.{0,20}реакц", question) and re.search(r"органическ|углеводород|спирт|альдегид|карбонов.{0,15}кислот|эфир", question):
        number, evidence = 32, "The extended-response task explicitly asks for a chain of organic transformations."
    elif re.search(r"цепочк.{0,20}превращен|осуществите превращен|напишите уравнени.{0,20}реакц", question) and re.search(r"неорганическ|оксид|кислот|основани|соль|металл", question):
        number, evidence = 31, "The extended-response task explicitly asks for a chain of inorganic transformations."
    elif re.search(r"молекулярн.{0,20}формул|установите формул|выведите формул", question) and re.search(r"массов.{0,15}дол|продукт.{0,20}сгорани|плотност.{0,20}пара|органическ.{0,15}веществ", question):
        number, evidence = 33, "The extended-response task explicitly requires determining the molecular formula of an organic compound from analytical data."
    if number is None:
        return None
    return _official_form_entry(number, allowed, titles, CHEMISTRY_SPECIFICATION_URL, "official_chemistry_specification_task_form", evidence)


HISTORY_SPECIFICATION_URL = OFFICIAL_INDEX


def classify_history_task_form(item: dict, allowed: dict[int, list[str]], titles: dict[int, str] | None = None) -> dict | None:
    question = normalize(item.get("question") or "")
    answer_type = normalize(item.get("answer_type") or "")
    if not question or "развернутый ответ" not in answer_type:
        return None
    number = None
    evidence = ""
    if re.search(r"приведите аргумент|приведите аргументы|аргументируйте", question) and re.search(r"истори.{0,20}росси|росси.{0,20}истори|отечественн.{0,15}истори", question):
        number, evidence = 22, "The extended-response task explicitly requires historical argumentation about Russian history."
    elif re.search(r"сравните", question) and re.search(r"историческ.{0,20}событи|историческ.{0,20}процесс|период.{0,20}правлен", question):
        number, evidence = 21, "The extended-response task explicitly asks to compare historical events or processes."
    elif re.search(r"раскройте смысл (?:историческ.{0,15})?понятия|объясните смысл (?:историческ.{0,15})?понятия|укажите значение историческ.{0,15}термина", question):
        number, evidence = 20, "The extended-response task explicitly asks to explain a historical concept."
    elif re.search(r"причин.{0,25}следств|последстви.{0,25}событи|причины и последствия", question):
        number, evidence = 19, "The extended-response task explicitly asks for causes and consequences of a historical event."
    elif re.search(r"сравните позиции|сравните точки зрения|сопоставьте позиции", question) and re.search(r"источник|автор|документ", question):
        number, evidence = 18, "The extended-response task explicitly compares positions expressed in historical sources."
    if number is None:
        return None
    return _official_form_entry(number, allowed, titles, HISTORY_SPECIFICATION_URL, "official_history_specification_task_form", evidence)


GEOGRAPHY_SPECIFICATION_URL = OFFICIAL_INDEX


def classify_geography_task_form(item: dict, allowed: dict[int, list[str]], titles: dict[int, str] | None = None) -> dict | None:
    question = normalize(item.get("question") or "")
    answer_type = normalize(item.get("answer_type") or "")
    if not question or "развернутый ответ" not in answer_type:
        return None
    number = None
    evidence = ""
    if re.search(r"сформулируйте аргумент|приведите аргумент|обоснуйте географическ", question) and re.search(r"географическ.{0,20}проблем|природопользован|устойчив.{0,15}развити", question):
        number, evidence = 29, "The extended-response task explicitly requires argumentation on a geographical problem."
    elif re.search(r"по карте|используя карту|определите по карте", question) and re.search(r"рассчитайте|определите расстояни|координат|масштаб|азимут", question):
        number, evidence = 28, "The extended-response task explicitly requires a calculation or determination using a geographical map."
    elif re.search(r"обоснуйте вывод|сделайте вывод|сформулируйте вывод", question) and re.search(r"статистическ|диаграмм|таблиц|данн", question):
        number, evidence = 27, "The extended-response task explicitly asks to justify a conclusion from geographical data."
    elif re.search(r"объясните причины|назовите причины|укажите причины", question) and re.search(r"географическ.{0,20}явлен|климат|миграц|размещени|природн.{0,15}зон|хозяйств", question):
        number, evidence = 26, "The extended-response task explicitly asks for causes of a geographical phenomenon."
    elif re.search(r"сравните роль сельского хозяйства|сравните значение сельского хозяйства", question):
        number, evidence = 25, "The extended-response task explicitly compares the role of agriculture in national economies."
    elif re.search(r"сравните страны|сопоставьте страны", question) and re.search(r"статистическ|показател|данн|таблиц", question):
        number, evidence = 24, "The extended-response task explicitly compares countries using statistical indicators."
    elif re.search(r"объясните географическ.{0,20}явлен|раскройте значение географическ.{0,20}явлен|объясните значение.{0,35}(?:явлен|ресурс|климат|миграц|природн)", question):
        number, evidence = 23, "The extended-response task explicitly explains a geographical phenomenon and its significance."
    elif re.search(r"объясните термин|раскройте смысл термина|дайте определение географическ", question):
        number, evidence = 22, "The extended-response task explicitly asks to explain a geographical term."
    if number is None:
        return None
    return _official_form_entry(number, allowed, titles, GEOGRAPHY_SPECIFICATION_URL, "official_geography_specification_task_form", evidence)


SOCIAL_STUDIES_SPECIFICATION_URL = OFFICIAL_INDEX


def classify_social_studies_task_form(item: dict, allowed: dict[int, list[str]], titles: dict[int, str] | None = None) -> dict | None:
    question = normalize(item.get("question") or "")
    answer_type = normalize(item.get("answer_type") or "")
    if not question or "развернутый ответ" not in answer_type:
        return None
    number = None
    evidence = ""
    if re.search(r"приведите пример|приведите примеры", question) and re.search(r"обоснуйте|покажите на примере|проиллюстрируйте", question):
        number, evidence = 25, "The extended-response task explicitly requires a justification supported by examples."
    elif re.search(r"составьте сложный план|сложный план по теме", question):
        number, evidence = 24, "The extended-response task explicitly requires a complex plan."
    elif re.search(r"конституци.{0,20}законодательств|согласно конституци|положени.{0,20}конституци", question) and re.search(r"объясните|укажите|раскройте", question):
        number, evidence = 23, "The extended-response task explicitly applies constitutional or legislative provisions."
    elif re.search(r"задач[ауы].{0,20}ситуац|ситуационн.{0,20}задач|решите ситуац", question):
        number, evidence = 22, "The extended-response task explicitly presents a case or situational problem."
    elif re.search(r"график спроса|график предложения|спроса и предложения", question):
        number, evidence = 21, "The extended-response task explicitly analyzes a supply-and-demand graph."
    elif re.search(r"приведите аргумент|приведите аргументы|аргументируйте", question) and re.search(r"суждени|позици|утверждени", question):
        number, evidence = 20, "The extended-response task explicitly requires arguments supporting or refuting statements."
    elif re.search(r"конкретизируйте|приведите примеры", question) and re.search(r"признак.{0,20}поняти|поняти.{0,20}признак", question):
        number, evidence = 19, "The extended-response task explicitly asks to illustrate concept features with examples."
    elif re.search(r"раскройте смысл понятия|объясните смысл понятия", question) and re.search(r"признак|связь|взаимосвяз", question):
        number, evidence = 18, "The extended-response task explicitly explains a concept and its features or relationship."
    elif re.search(r"используя текст|на основе текста", question) and re.search(r"найдите информацию|извлеките информацию|укажите информацию", question):
        number, evidence = 17, "The extended-response task explicitly requires extracting information from a supplied text."
    if number is None:
        return None
    return _official_form_entry(number, allowed, titles, SOCIAL_STUDIES_SPECIFICATION_URL, "official_social_studies_specification_task_form", evidence)


RUSSIAN_SPECIFICATION_URL = OFFICIAL_INDEX


def classify_russian_task_form(
    item: dict,
    allowed: dict[int, list[str]],
    titles: dict[int, str] | None = None,
) -> dict | None:
    question = normalize(item.get("question") or "")
    answer_type = normalize(item.get("answer_type") or "")
    if not question or "краткий ответ" not in answer_type and "развернутый" not in answer_type:
        return None
    short = "краткий ответ" in answer_type
    extended = "развернутый" in answer_type
    number = None
    evidence = ""
    if extended and (
        re.search(r"сочинени|проблем[аеы].{0,30}текст|позици[яию].{0,30}автор", question)
        and re.search(r"прочитанн|исходн.{0,20}текст|предложенн.{0,20}текст", question)
    ):
        number, evidence = 27, "The item explicitly requires an extended essay based on a supplied/read text."
    elif short and re.search(r"логико смыслов.{0,25}отношен|смыслов.{0,20}отношен.{0,20}предложен|средств.{0,20}связи.{0,20}предложен", question):
        number, evidence = 1, "The short-response task explicitly identifies semantic relations or links between text sentences."
    elif short and re.search(r"лексическ.{0,20}значен|фразеолог|лексическ.{0,20}анализ слова", question):
        number, evidence = 2, "The short-response task explicitly asks for lexical meaning, phraseology, or lexical analysis."
    elif short and re.search(r"функциональн.{0,20}стил|стилистическ.{0,20}особенност.{0,20}текст|определите стиль текста", question):
        number, evidence = 3, "The short-response task explicitly identifies functional style or stylistic features of a text."
    elif short and re.search(r"орфоэпическ|поставьте ударени|ударени.{0,20}слов", question):
        number, evidence = 4, "The short-response task explicitly tests orthoepic stress norms."
    elif short and re.search(r"пароним", question):
        number, evidence = 5, "The short-response task explicitly tests paronyms and their usage."
    elif short and re.search(r"плеоназм|тавтолог|лексическ.{0,20}сочетаемост", question):
        number, evidence = 6, "The short-response task explicitly tests lexical compatibility, tautology, or pleonasm."
    elif short and re.search(r"морфологическ.{0,20}норм|образовани.{0,20}форм.{0,20}слов|формообразовани", question):
        number, evidence = 7, "The short-response task explicitly tests morphological norms or word-form formation."
    elif short and re.search(r"синтаксическ.{0,20}норм|грамматическ.{0,20}ошибк|нарушени.{0,20}синтаксическ", question):
        number, evidence = 8, "The short-response task explicitly tests syntactic norms or grammatical errors."
    elif short and re.search(r"правописани.{0,20}корн|гласн.{0,20}в корн|согласн.{0,20}в корн|чередующ.{0,20}корн", question):
        number, evidence = 9, "The short-response task explicitly tests spelling of roots."
    elif short and re.search(r"правописани.{0,20}пристав|ъ и ь|ы и и после пристав|приставк.{0,15}з и с", question):
        number, evidence = 10, "The short-response task explicitly tests prefixes, hard/soft signs, or Ы/И after prefixes."
    elif short and re.search(r"(?:правописани|написани).{0,20}суффикс", question) and not re.search(r"окончани", question):
        number, evidence = 11, "The short-response task explicitly tests suffix spelling without an ending component."
    elif short and re.search(r"(?:правописани|написани).{0,20}(суффикс.{0,20}окончани|окончани)|суффикс.{0,20}и.{0,20}окончани", question):
        number, evidence = 12, "The short-response task explicitly tests both suffixes and endings."
    elif short and re.search(r"не и ни|правописани.{0,20}не и ни|частиц.{0,15}не|частиц.{0,15}ни", question):
        number, evidence = 13, "The short-response task explicitly tests spelling of НЕ and НИ."
    elif short and re.search(r"слитн.{0,20}дефисн.{0,20}раздельн|слитное.{0,20}раздельное.{0,20}дефисное|дефисн.{0,20}написан", question):
        number, evidence = 14, "The short-response task explicitly tests joined, hyphenated, and separate spelling."
    elif short and re.search(r"н и нн|нн в слов|одну или две н|правописани.{0,20}нн", question):
        number, evidence = 15, "The short-response task explicitly tests Н and НН spelling."
    elif short and re.search(r"однородн.{0,25}член|запят.{0,25}однородн", question):
        number, evidence = 16, "The short-response task explicitly targets punctuation with homogeneous sentence members."
    elif short and re.search(r"обособленн|причастн.{0,15}оборот|деепричастн.{0,15}оборот", question):
        number, evidence = 17, "The short-response task explicitly targets detached constructions."
    elif short and re.search(r"вводн.{0,20}слов|обращени|междомет", question):
        number, evidence = 18, "The short-response task explicitly targets introductory constructions, forms of address, or interjections."
    elif short and re.search(r"разными видами связи|сочинительн.{0,20}подчинительн.{0,20}бессоюзн|различн.{0,20}вид.{0,15}связи", question):
        number, evidence = 20, "The short-response task explicitly targets a complex sentence with different types of syntactic connection."
    elif short and re.search(r"пунктуационн.{0,15}анализ|анализ пунктуац", question):
        number, evidence = 21, "The short-response task explicitly requests punctuation analysis."
    elif short and re.search(r"сложносочинен|сложноподчинен|бессоюзн.{0,15}сложн|сложн.{0,20}предложен", question):
        number, evidence = 19, "The short-response task explicitly targets punctuation in a complex sentence."
    elif short and re.search(r"средств.{0,20}выразительн|троп|стилистическ.{0,15}прием", question):
        number, evidence = 22, "The short-response task explicitly asks to identify expressive language devices."
    if number is None:
        return None
    return _official_form_entry(
        number, allowed, titles, RUSSIAN_SPECIFICATION_URL,
        "official_russian_specification_task_form", evidence,
    )

def task_form_conflicts_with_official_evidence(
    item: dict,
    proposed_number: int,
    allowed: dict[int, list[str]],
    subject: str,
) -> bool:
    """Never let a text-form heuristic override a parser number or a unique official KES match."""
    detected = item.get("parser_detected_exam_number")
    if detected is None:
        detected = item.get("exam_number")
    candidate_numbers = list(allowed)
    if detected is not None:
        if not isinstance(detected, int) or isinstance(detected, bool) or detected not in allowed:
            return True
        if detected != proposed_number:
            return True
        candidate_numbers = [detected]

    if subject == "math-profile":
        answer_type = normalize(item.get("answer_type") or "")
        if "краткий ответ" in answer_type:
            candidate_numbers = [n for n in candidate_numbers if 1 <= n <= 12]
        elif "развернутый ответ" in answer_type:
            candidate_numbers = [n for n in candidate_numbers if 13 <= n <= 19]

    kes_values = item.get("kes") or []
    codes = extract_kes_codes(kes_values if isinstance(kes_values, list) else [])
    if not codes:
        return False

    unique_positions: set[int] = set()
    for code in codes:
        pattern = re.compile(rf"(?<!\d){re.escape(code)}(?![\d.])")
        positions = {
            number
            for number in candidate_numbers
            if any(pattern.search(topic) for topic in allowed[number])
        }
        if len(positions) == 1:
            unique_positions.add(next(iter(positions)))

    return len(unique_positions) > 1 or bool(unique_positions and proposed_number not in unique_positions)


def classify_item(
    item: dict,
    allowed: dict[int, list[str]],
    titles: dict[int, str] | None = None,
    subject: str = "",
) -> tuple[dict | None, str]:
    if subject == "literature":
        literature_entry = classify_literature_specification_form(item, allowed, titles)
        if literature_entry is not None and not task_form_conflicts_with_official_evidence(item, literature_entry["exam_number"], allowed, subject):
            return literature_entry, "auto_classified_literature_specification"
    if subject == "math-basic":
        math_entry = classify_math_basic_task_form(item, allowed, titles)
        if math_entry is not None and not task_form_conflicts_with_official_evidence(item, math_entry["exam_number"], allowed, subject):
            return math_entry, "auto_classified_math_basic_specification"
    if subject == "math-profile":
        profile_entry = classify_math_profile_task_form(item, allowed, titles)
        if profile_entry is not None and not task_form_conflicts_with_official_evidence(item, profile_entry["exam_number"], allowed, subject):
            return profile_entry, "auto_classified_math_profile_specification"
    if subject == "biology":
        biology_entry = classify_biology_task_form(item, allowed, titles)
        if biology_entry is not None and not task_form_conflicts_with_official_evidence(item, biology_entry["exam_number"], allowed, subject):
            return biology_entry, "auto_classified_biology_specification"
    if subject == "informatics":
        informatics_entry = classify_informatics_task_form(item, allowed, titles)
        if informatics_entry is not None and not task_form_conflicts_with_official_evidence(item, informatics_entry["exam_number"], allowed, subject):
            return informatics_entry, "auto_classified_informatics_specification"
    if subject == "russian":
        russian_entry = classify_russian_task_form(item, allowed, titles)
        if russian_entry is not None and not task_form_conflicts_with_official_evidence(item, russian_entry["exam_number"], allowed, subject):
            return russian_entry, "auto_classified_russian_specification"
    if subject in LANGUAGE_WRITING_SUBJECTS:
        language_entry = classify_language_writing_task_form(item, subject, allowed, titles)
        if language_entry is not None and not task_form_conflicts_with_official_evidence(item, language_entry["exam_number"], allowed, subject):
            return language_entry, "auto_classified_language_writing_specification"
    subject_classifiers = {
        "physics": (classify_physics_task_form, "auto_classified_physics_specification"),
        "chemistry": (classify_chemistry_task_form, "auto_classified_chemistry_specification"),
        "history": (classify_history_task_form, "auto_classified_history_specification"),
        "geography": (classify_geography_task_form, "auto_classified_geography_specification"),
        "social-studies": (classify_social_studies_task_form, "auto_classified_social_studies_specification"),
    }
    if subject in subject_classifiers:
        classifier_fn, status = subject_classifiers[subject]
        subject_entry = classifier_fn(item, allowed, titles)
        if subject_entry is not None and not task_form_conflicts_with_official_evidence(item, subject_entry["exam_number"], allowed, subject):
            return subject_entry, status
    kes_values = item.get("kes") or []
    if not isinstance(kes_values, list) or not any(str(x).strip() for x in kes_values):
        return None, "missing_kes"
    codes = extract_kes_codes(kes_values)
    if not codes:
        return None, "missing_kes_code"

    detected = item.get("parser_detected_exam_number")
    if detected is None:
        detected = item.get("exam_number")
    if detected is not None:
        if not isinstance(detected, int) or isinstance(detected, bool) or detected not in allowed:
            return None, "invalid_detected_exam_number"
        candidate_numbers = [detected]
    else:
        candidate_numbers = list(allowed)

    if subject == "math-profile":
        answer_type = normalize(item.get("answer_type") or "")
        if "краткий ответ" in answer_type:
            candidate_numbers = [number for number in candidate_numbers if 1 <= number <= 12]
        elif "развернутый ответ" in answer_type:
            candidate_numbers = [number for number in candidate_numbers if 13 <= number <= 19]
        if not candidate_numbers:
            return None, "answer_type_conflicts_with_official_math_profile_position"

    code_positions: dict[str, set[int]] = {}
    code_topics: dict[str, dict[int, str]] = {}
    for code in codes:
        positions: set[int] = set()
        topics_for_code: dict[int, str] = {}
        code_pattern = re.compile(rf"(?<!\d){re.escape(code)}(?![\d.])")
        for number in candidate_numbers:
            for topic in allowed[number]:
                if code_pattern.search(topic):
                    positions.add(number)
                    topics_for_code.setdefault(number, topic)
        code_positions[code] = positions
        code_topics[code] = topics_for_code

    if any(not positions for positions in code_positions.values()):
        return None, "kes_code_not_in_official_structure"
    if any(len(positions) > 1 for positions in code_positions.values()):
        return None, "ambiguous_kes_code_position"

    resolved_numbers = {next(iter(positions)) for positions in code_positions.values()}
    if len(resolved_numbers) != 1:
        return None, "kes_codes_point_to_different_positions"

    number = next(iter(resolved_numbers))
    # Store the canonical exam-position title, not an arbitrary first KES subtopic.
    title_map = titles or {}
    topic = title_map.get(number) or next(
        (code_topics[code][number] for code in codes if number in code_topics[code]),
        "",
    )
    if not topic:
        return None, "missing_official_topic_for_kes_code"

    return {
        "exam_number": number,
        "topic": topic,
        "source_url": OFFICIAL_INDEX,
        "classification_method": "unique_official_kes_code_position",
        "classification_evidence": "Every KES code occurs in exactly one matching official 2027 exam position",
        "kes_codes": codes,
        "requires_human_review": False,
        "validation_status": "auto_accepted_by_rule",
        "answer_key_verified": False,
        "task_semantic_validation": "not_performed",
    }, "auto_classified"


STOP_WORDS = {
    "это", "как", "что", "для", "при", "или", "его", "ее", "их", "они",
    "она", "оно", "этот", "эта", "эти", "так", "также", "может", "быть",
    "который", "которая", "которые", "которых", "между", "после", "перед",
    "над", "под", "через", "всех", "все", "всего", "один", "одна",
    "основные", "основной", "основная", "общие", "общий", "общая",
    "данных", "данные", "информация", "информации",
    "задания", "задание", "объектов", "объекты",
    "различных", "различные", "содержания", "основного",
    "понятие", "понятия", "виды", "вид", "роль", "значение", "система",
}


def _stem_token(token: str) -> str:
    suffixes = (
        "иями", "иями", "ями", "ами", "иях", "иям", "ием", "ией",
        "ого", "ему", "ому", "ими", "ыми", "его",
        "ться", "тся", "ать", "ять", "ить", "еть",
        "ая", "яя", "ое", "ее", "ые", "ие", "ых", "их",
        "ую", "юю", "ей", "ий", "ый", "ой",
        "ам", "ям", "ах", "ях", "ов", "ев", "ом", "ем",
        "а", "я", "ы", "и", "е", "о", "у", "ю",
    )
    for suffix in sorted(set(suffixes), key=len, reverse=True):
        if len(token) > len(suffix) + 3 and token.endswith(suffix):
            return token[:-len(suffix)]
    return token


def _meaningful_tokens(text: str) -> set[str]:
    return {
        _stem_token(token)
        for token in re.findall(r"[a-zа-я]{3,}", normalize(text))
        if token not in STOP_WORDS
    }


DOMAIN_HINTS = {
    "math-basic": [
        (r"треуголь|параллелограмм|ромб|трапец|медиан|биссектрис|диагонал|угол|площад|периметр", ["Планиметрия", "плоские геометрические фигуры"]),
        (r"призм|цилиндр|конус|сфер|пирамид|объем|объём", ["Стереометрия", "пространственные фигуры"]),
        (r"вероят|жреб|карточ|случайн", ["Вероятность", "простейшая вероятность событий"]),
        (r"функц|график|производн|возраст|убыва", ["Функции и производная", "значения и свойства функции"]),
        (r"уравнен|корен|логарифм|показател", ["Уравнения", "рациональные и иррациональные уравнения"]),
        (r"неравен", ["Неравенства", "показательные и логарифмические неравенства"]),
        (r"автобус|пассажир|процент|скорост|поезд|вклад|кредит|смесь|сплав", ["Текстовые задачи", "практические текстовые задачи"]),
        (r"дроб|выражен|числ|вычисл|делится|остаток|степен|корен", ["Вычисление значений и преобразование выражений", "числовые выражения и преобразования"]),
        (r"таблиц|диаграм|график", ["Извлечение информации", "таблицы диаграммы и графики"]),
        (r"докаж|обоснуй|следует ли", ["Доказательные рассуждения"]),
    ],
    "math-profile": [
        (r"треуголь|параллелограмм|ромб|трапец|медиан|биссектрис|диагонал|угол|площад|периметр", ["Планиметрия", "плоские геометрические фигуры"]),
        (r"призм|цилиндр|конус|сфер|пирамид|объем|объём", ["Стереометрия", "пространственные фигуры"]),
        (r"вектор|координат", ["Векторы", "координаты вектора"]),
        (r"вероят|жреб|карточ|случайн", ["Вероятность", "простейшая вероятность событий"]),
        (r"комбинатор|независим|условн", ["Сложная вероятность и комбинаторика", "формулы сложения и умножения вероятностей"]),
        (r"уравнен|неравен|систем", ["Уравнения, неравенства и системы", "рациональные и иррациональные уравнения"]),
        (r"логарифм|степен|корен|дроб", ["Вычисления и преобразования", "степени и логарифмы"]),
        (r"производн|функц|экстремум|касательн|первообразн|интеграл", ["Функции и математический анализ", "производная и касательная"]),
        (r"кредит|вклад|процент|платеж|платёж", ["Финансовая и прикладная математика", "финансовая математика"]),
        (r"делимост|остаток|нод|нок|простое число", ["Теория чисел и доказательства", "делимость и остатки"]),
        (r"параметр", ["Уравнения, неравенства и параметры"]),
        (r"движен|путь|скорост|работа|производительност", ["Математическое моделирование", "Текстовые задачи"]),
        (r"прогресси|последовательност", ["Вычисления и преобразования"]),
    ],
    "physics": [
        (r"скорост|ускорен|движен|путь|время", ["Кинематика", "равномерное и равноускоренное движение"]),
        (r"ньютон|трени|пружин|упруг|сила", ["Динамика", "законы ньютона"]),
        (r"импульс|энерги|столкнов", ["Законы сохранения в механике", "импульс и механическая энергия"]),
        (r"температур|теплот|газ|давлен|объем|объём", ["Молекулярно-кинетическая теория", "Термодинамика"]),
        (r"ток|напряж|сопротив|цеп|кулон|электр", ["Электрическое поле и постоянный ток", "напряжённость и потенциал"]),
        (r"магнит|лоренц|ампер|индукц", ["Магнитное поле и электромагнитная индукция", "сила ампера и сила лоренца"]),
        (r"фотон|фотоэффект|ядр|радиоактив|атом", ["Квантовая и ядерная физика", "фотоны и фотоэффект"]),
        (r"линз|оптик|прелом|зеркал|фокус", ["Электромагнитные колебания и оптика", "оптика"]),
        (r"погрешност|измерен|прибор", ["Измерения и погрешности", "прямые и косвенные измерения"]),
        (r"колебан|волна|частот|период|маятник|резонанс", ["Статика, механические колебания и волны"]),
        (r"эксперимент|гипотез|планировани|измерени", ["Планирование эксперимента", "Измерения и погрешности"]),
        (r"изобар|изохор|изотерм|газов процесс", ["Газовые процессы: соответствие", "Газовые процессы"]),
    ],
    "geography": [
        (r"координат|широт|долгот|масштаб|азимут|карта", ["географические модели и координаты", "географические координаты и план и карта"]),
        (r"часов|местное время|поясное время", ["часовые пояса", "местное и поясное время"]),
        (r"страна|столиц|государств", ["страны и регионы мира", "политическая карта и государства"]),
        (r"населен|демограф|миграц|плотност|рождаемост", ["население мира", "численность и воспроизводство"]),
        (r"климат|температур|осадк", ["климат россии и мира", "климатообразующие факторы"]),
        (r"рек|озер|вод|ледник", ["внутренние воды", "реки и озера"]),
        (r"нефт|газ|угл|ресурс|руда", ["природные ресурсы", "минеральные водные земельные ресурсы"]),
        (r"экономик|хозяйств|промышлен|сельск", ["география отраслей хозяйства", "промышленность и энергетика"]),
        (r"регион|област|район", ["регионы россии", "экономико-географические районы"]),
    ],
    "history": [
        (r"дата|год|век|хронолог|последовательност", ["События и даты отечественной истории", "Хронология ключевых событий России"]),
        (r"битв|войн|фронт|операци|армия|сражен", ["Великая Отечественная война: изображение", "Военные события и операции"]),
        (r"карт|город|границ|поход|территор", ["Историческая карта: время событий", "Города, границы и направления походов"]),
        (r"источник|документ|летопис|указ|манифест", ["Исторический источник: анализ", "Определение эпохи и автора"]),
        (r"правител|царь|княз|император|генерал|полковод", ["Исторические личности", "Правители и политические деятели"]),
        (r"архитектур|памятник|художник|культур|музык", ["История культуры", "Архитектура и изобразительное искусство"]),
        (r"причин|последств|реформ|преобразован", ["Причины и следствия исторических событий", "Причины, предпосылки и последствия"]),
        (r"сравн|сопостав", ["Сравнение исторических событий и процессов", "Критерии и аргументы сравнения"]),
    ],
    "biology": [
        (r"генетик|генотип|фенотип|аллел|скрещиван|мендел|наследован", ["Генетические задачи и вероятности", "Моногибридное и дигибридное скрещивание"]),
        (r"клетк|органоид|митохондр|хлоропласт|мембран|цитоплазм", ["Клетка: строение и функции", "Органоиды клетки"]),
        (r"митоз|мейоз|биосинтез|транскрипц|трансляц|белк", ["Последовательности клеточных процессов", "Биосинтез белка"]),
        (r"растени|гриб|животн|бактери|систематик|таксон", ["Растения, грибы и животные", "Систематика и распознавание организмов"]),
        (r"человек|нервн|гормон|иммунитет|кровообращ|дыхани|пищевар", ["Человек: строение и функции", "Физиология человека"]),
        (r"эксперимент|гипотез|выборк|контрольн|переменн|наблюдени", ["Методы биологических исследований", "Методология эксперимента"]),
        (r"эволюц|естественн|популяц|видообразован", ["Эволюция: анализ текста", "Доказательства эволюции"]),
        (r"экосистем|биосфер|пищев цеп|эколог|сообществ", ["Экосистемы и биосфера", "Экология и биосфера"]),
    ],
    "chemistry": [
        (r"атом|электрон|протон|нейтрон|ядр", ["Строение атома"]),
        (r"периодическ|групп элемент|период элемент", ["Периодический закон и свойства элементов"]),
        (r"степен|окисл|валентност", ["Степень окисления и валентность"]),
        (r"химическ связ|ионн связ|ковалентн|металлическ связ|кристалл", ["Химическая связь и строение вещества"]),
        (r"кислот|основан|соль|оксид|гидроксид", ["Классы неорганических веществ", "Реакции неорганических веществ"]),
        (r"металл|неметалл", ["Металлы и их соединения", "Неметаллы и их соединения"]),
        (r"органическ|углеводород|изомер|спирт|альдегид|карбонов|амин", ["Классы органических соединений", "Строение и изомерия органических веществ"]),
        (r"скорост|катализ|температур|концентрац", ["Скорость химической реакции"]),
        (r"равновес|смещени равновес", ["Химическое равновесие", "Расчёты равновесного состава"]),
        (r"электролиз|анод|катод", ["Электролиз"]),
        (r"гидролиз|водородн показател|ph", ["Гидролиз и среда раствора"]),
        (r"раствор|массов дол|молярн концентрац", ["Растворы: массовая доля и концентрация"]),
        (r"теплов эффект|энтальпи|теплот реакц", ["Тепловой эффект реакции"]),
        (r"уравнен реакц|количеств веществ|масса продукт", ["Расчёты по уравнениям реакций"]),
    ],
    "informatics": [
        (r"таблиц|схем|вершин|ребер|рёбер|граф", ["Информационные модели: схемы, таблицы и графы", "Анализ графов: пути и маршруты"]),
        (r"логическ|таблиц истинност|высказыван|импликац", ["Алгебра логики: таблицы истинности", "Логические выражения и законы алгебры логики"]),
        (r"баз данных|sql|запис таблиц|поле таблиц", ["Реляционные базы данных: поиск информации"]),
        (r"двоичн|кодирован|декодирован|фано", ["Двоичное кодирование и декодирование"]),
        (r"исполнител|алгоритм|команд", ["Формальное исполнение алгоритма для исполнителя", "Анализ результатов выполнения простейших алгоритмов"]),
        (r"изображен|звук|пиксел|цвет|частот дискретизац", ["Объём графической и звуковой информации"]),
        (r"количеств информац|энтроп|хартли|объем сообщен", ["Количество информации и комбинаторика", "Информационный объём сообщения"]),
        (r"электронн таблиц|excel|ячейк|формул таблиц", ["Обработка числовой информации в электронных таблицах"]),
        (r"ip адрес|маск подсет|адресац|компьютерн сет", ["Маска подсети и адресация компьютерных сетей"]),
        (r"систем счислен|основан системы|позиционн", ["Позиционные системы счисления"]),
        (r"рекурс|стек|рекурсивн функц", ["Рекурсивные вычисления"]),
        (r"последовательност|массив|список|числовых данных|целочислен", ["Программирование обработки числовой последовательности", "Программирование обработки целочисленной информации"]),
        (r"строк|символ|подстрок|текстов данных", ["Программирование обработки символьной информации"]),
        (r"сортировк", ["Обработка целочисленных данных с сортировкой"]),
        (r"стратеги|куч камн|игр|выигрыш", ["Поиск выигрышной стратегии игры", "Дерево игры и выигрышная стратегия"]),
        (r"параллельн вычислен|процессор|компьютерн модел", ["Параллельные вычисления и компьютерные модели"]),
        (r"анализ данных|прогноз|кластер|моделирован|машинн обучен", ["Анализ данных и построение модели"]),
    ],
    "social-studies": [
        (r"личност|социализац|мировоззрен|деятельност|человек и общество", ["Человек и общество: понятия и признаки", "Социализация"]),
        (r"спрос|предложен|рынок|конкуренц|цен|экономическ систем", ["Экономика: верные суждения", "Рынок и конкуренция"]),
        (r"издержк|выручк|прибыл|предприниматель|фактор производств", ["Экономика: установление соответствия", "Издержки и прибыль"]),
        (r"социальн групп|стратификац|мобильност|социальн структур", ["Социальные отношения: верные суждения", "Социальная структура"]),
        (r"политическ|государств|режим|выбор|парт|суверенитет", ["Политика: верные суждения", "Политическая система"]),
        (r"конституц|гражданств|права и свобод|федератив|орган власти", ["Конституция РФ: основы строя, права и свободы", "Органы власти РФ и федеративное устройство"]),
        (r"правов|закон|правонаруш|юридическ ответствен|уголовн|административн|трудов право", ["Право: верные суждения", "Право и правовая норма"]),
        (r"диаграмм|опрос|статистическ данн", ["Анализ диаграммы социологического опроса", "Интерпретация статистических данных"]),
        (r"текст|извлечен информац|прочитан", ["Поиск информации в тексте", "Извлечение и интерпретация информации"]),
        (r"пример|обоснован|аргумент|сложн план", ["Конкретизация примерами", "Суждения и аргументы", "Сложный план"]),
    ],
    "literature": [
        (r"сопостав|сравнит|сходств|различ", ["Сопоставление эпического, лиро-эпического или драматического произведения с другим произведением", "сопоставление произведений", "общие и отличительные черты"]),
        (r"сочин|тема|литературн", ["Сочинение на одну из пяти литературных тем", "сочинение на литературную тему", "аргументация с опорой на литературное произведение"]),
        (r"стихотвор|лирик|поэти|рифм|строф|размер", ["Краткий ответ: анализ лирического произведения", "анализ лирического произведения", "лирический герой тема мотивы"]),
        (r"фрагмент|эпическ|драматическ|сюжет|композиц|конфликт|повеств", ["Краткий ответ: анализ эпического, лиро-эпического или драматического произведения", "анализ эпического произведения", "анализ и интерпретация литературного произведения"]),
        (r"герой|персонаж|характер|поступ", ["анализ эпического произведения", "герои и персонажи"]),
        (r"метафор|эпитет|олицетвор|символ|образ|мотив", ["анализ лирического произведения", "изобразительно-выразительные средства"]),
    ],
    "russian": [
        (r"орфограф|правописан", ["Правописание гласных и согласных в корне", "орфографические нормы"]),
        (r"пунктуац|знаки препинан|запят|вводн|однородн|обособлен", ["Знаки препинания в сложном предложении", "Пунктуационный анализ предложения", "пунктуационные нормы"]),
        (r"граммат|согласован|управлен|склонен|морфолог|синтаксис", ["Основные морфологические нормы современного русского литературного языка", "Основные синтаксические нормы современного русского литературного языка"]),
        (r"речев|лексическ|пароним|фразеолог|сочетаемост", ["Лексикология и фразеология", "Лексические нормы", "речевые нормы"]),
        (r"ударен|орфоэп", ["Нормы ударения в современном русском литературном языке"]),
        (r"автор|позиция|комментарий|сочинение", ["Сочинение на основе прочитанного текста", "позиция автора", "комментарий"]),
        (r"текст|смысл|связь предложен|информативност|информаци", ["Логико-смысловые отношения между предложениями в тексте", "Информативность текста"]),
        (r"метафор|эпитет|сравнен|олицетвор|выразительн средств", ["Изобразительно-выразительные средства русского языка"]),
    ],
}


def domain_hint_tokens(subject: str, text: str) -> set[str]:
    normalized = normalize(text)
    result: set[str] = set()
    for pattern, hints in DOMAIN_HINTS.get(subject, []):
        if re.search(pattern, normalized):
            for hint in hints:
                result.update(_meaningful_tokens(hint))
    return result


def suggest_candidates(item: dict, structure: dict, subject: str, limit: int = 3) -> list[dict]:
    """Rank possible positions for human review; scores are lexical similarity, not confidence."""
    groups = structure.get("subjects", {}).get(subject, {}).get("exam_numbers", [])

    documents = []
    document_frequency: Counter[str] = Counter()
    for group in groups:
        if not isinstance(group, dict):
            continue
        title = str(group.get("title") or "").strip()
        topics = group.get("topics") if isinstance(group.get("topics"), list) else []
        tokens = _meaningful_tokens(" ".join([title, *(str(topic) for topic in topics)]))
        documents.append((group, title, tokens))
        document_frequency.update(tokens)
    document_count = max(1, len(documents))

    def weight(token: str) -> float:
        return 1.0 + (document_count / (document_frequency[token] or 1)) ** 0.5

    def rank(query_tokens: set[str], evidence_source: str) -> list[dict]:
        if len(query_tokens) < 2:
            return []
        query_weight = sum(weight(token) for token in query_tokens)
        ranked = []
        for group, title, official_tokens in documents:
            if not official_tokens:
                continue
            matched = query_tokens & official_tokens
            if len(matched) < 2:
                continue
            matched_weight = sum(weight(token) for token in matched)
            official_weight = sum(weight(token) for token in official_tokens)
            query_coverage = matched_weight / max(query_weight, 0.0001)
            official_coverage = matched_weight / max(official_weight, 0.0001)
            score = 2 * query_coverage * official_coverage / max(query_coverage + official_coverage, 0.0001)
            if score < 0.12:
                continue
            ranked.append({
                "exam_number": group.get("exam_number"),
                "title": title,
                "token_overlap_score": round(score, 4),
                "query_coverage": round(query_coverage, 4),
                "matched_terms": sorted(matched)[:15],
                "evidence_source": evidence_source,
            })
        ranked.sort(key=lambda item: (-item["token_overlap_score"], item["exam_number"]))
        return ranked[:limit]

    kes_text = " ".join(str(value) for value in (item.get("kes") or []))
    kes_ranked = rank(_meaningful_tokens(kes_text), "kes")
    if kes_ranked:
        return kes_ranked

    # Fall back to the task text only when KES yields no usable candidate.
    question_text = str(item.get("question") or "")
    question_tokens = _meaningful_tokens(question_text) | domain_hint_tokens(subject, question_text)
    question_ranked = rank(question_tokens, "question_text_fallback")
    return question_ranked



def get_oral_entry(oral_subjects: dict, subject: str, qid: str) -> dict | None:
    entries = oral_subjects.get(subject, {}) if isinstance(oral_subjects, dict) else {}
    entry = entries.get(qid) if isinstance(entries, dict) else None
    return entry if isinstance(entry, dict) else None


def main() -> int:
    parser = argparse.ArgumentParser(description="Conservative FIPI KES auto-classifier (no DB writes).")
    parser.add_argument("--input-dir", required=True, help="Directory containing *_review_queue.json files")
    parser.add_argument("--structure", default=str(ROOT / "data/bank/exam_structure_2027.json"))
    parser.add_argument("--oral-classifications", default=str(ROOT / "data/bank/fipi_oral_classifications.json"))
    parser.add_argument("--output", default=str(ROOT / "data/bank/fipi_auto_classifications.json"))
    args = parser.parse_args()

    structure = load_json(Path(args.structure))
    oral_payload = load_json(Path(args.oral_classifications)) if Path(args.oral_classifications).exists() else {"subjects": {}}
    oral_subjects = oral_payload.get("subjects", {})
    # Never carry forward legacy mappings: their semantic review provenance is unknown.
    # This output contains only classifications produced by this run.
    merged: dict[str, dict] = {}
    stats: dict[str, dict] = {}
    suggestions: dict[str, dict] = {}
    oral_excluded: dict[str, dict] = {}

    for queue_path in sorted(Path(args.input_dir).glob("*_review_queue.json")):
        queue = load_json(queue_path)
        subject = str(queue.get("subject_code") or "")
        allowed = official_topics(structure, subject)
        titles = official_titles(structure, subject)
        if subject in ORAL_SUBJECTS and not oral_subjects.get(subject):
            raise ValueError(f"Missing official oral-part classifications for {subject}; refusing to mix oral and written tasks.")
        if not subject or not allowed:
            stats[queue_path.name] = {"status": "skipped_unknown_subject", "items": 0}
            continue
        target = merged.setdefault(subject, {})
        counts: Counter[str] = Counter()
        position_counts: dict[str, Counter[str]] = defaultdict(Counter)
        for item in queue.get("items", []):
            qid = str(item.get("qid", "")).strip()
            if not qid:
                counts["missing_qid"] += 1
                continue
            oral_entry = get_oral_entry(oral_subjects, subject, qid)
            if oral_entry is not None:
                counts["oral_excluded"] += 1
                oral_excluded.setdefault(subject, {})[qid] = {
                    "oral_task_number": oral_entry.get("oral_task_number"),
                    "topic": oral_entry.get("topic"),
                    "source_url": oral_entry.get("source_url"),
                    "classification_status": "separate_oral_part",
                }
                continue
            if qid in target:
                counts["already_classified"] += 1
                continue
            detected_position = item.get("parser_detected_exam_number")
            if isinstance(detected_position, int) and not isinstance(detected_position, bool) and detected_position in allowed:
                position_counts[str(detected_position)]["parser_detected"] += 1
            entry, status = classify_item(item, allowed, titles, subject)
            if entry:
                counts["auto_classified"] += 1
                if status != "auto_classified":
                    counts[status] += 1
                target[qid] = entry
                position_counts[str(entry["exam_number"])]["auto_classified"] += 1
            else:
                counts[status] += 1
                ranked = suggest_candidates(item, structure, subject)
                if ranked:
                    position_counts[str(ranked[0]["exam_number"])]["top_suggestion"] += 1
                    top_score = ranked[0]["token_overlap_score"]
                    margin = top_score - ranked[1]["token_overlap_score"] if len(ranked) > 1 else top_score
                    priority = (
                        "strong_candidate" if top_score >= 0.6 and margin >= 0.2
                        else "medium_candidate" if top_score >= 0.35
                        else "low_signal"
                    )
                    suggestions.setdefault(subject, {})[qid] = {
                        "exception_reason": status,
                        "review_priority": priority,
                        "fipi_guid": str(item.get("guid") or ""),
                        "kes_metadata": [str(value) for value in (item.get("kes") or []) if str(value).strip()],
                        "parser_detected_exam_number": item.get("parser_detected_exam_number"),
                        "candidates": ranked,
                        "requires_human_confirmation": True,
                    }
        priority_counts = Counter(
            item.get("review_priority", "low_signal")
            for item in suggestions.get(subject, {}).values()
        )
        stats[subject] = {
            "queue": len(queue.get("items", [])),
            **dict(counts),
            "suggestions": len(suggestions.get(subject, {})),
            "strong_suggestions": priority_counts.get("strong_candidate", 0),
            "medium_suggestions": priority_counts.get("medium_candidate", 0),
            "low_signal_suggestions": priority_counts.get("low_signal", 0),
            "by_exam_number": {
                number: dict(position_counts[number])
                for number in sorted(position_counts, key=lambda value: int(value))
            },
        }

    output = {
        "schema_version": 1,
        "source": OFFICIAL_INDEX,
        "status": "provisional_automated_classification",
        "policy": "Accepted mappings come only from unique official KES-to-position matches (using official profile-math answer format where needed) or narrow subject-specific task forms aligned with the official 2027 task structure for literature, basic and profile mathematics, biology, informatics, Russian, physics, chemistry, history, geography, social studies, and explicit writing formats in foreign-language exams. Ambiguous or unsupported cases remain exceptions. This is not a probability score or a claim that the answer key is verified. Legacy mappings are never copied into this output because their review provenance is unknown.",
        "subjects": merged,
        "statistics": stats,
        "suggestions": suggestions,
        "oral_excluded": oral_excluded,
        "answer_keys_verified": False,
        "sqlite_modified": False,
    }
    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(output, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(out), "subjects": stats,
                      "total_mappings": sum(len(v) for v in merged.values())},
                     ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
