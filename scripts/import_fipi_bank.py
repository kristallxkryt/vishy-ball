"""Import a small, attributed sample from the official FIPI EGE open bank.

The bank does not expose correct answers in its task listing. Short answers are
validated by FIPI's own solve.php endpoint at submission time; extended responses
remain manual and no answer key is guessed or brute-forced.
This importer is deliberately limited, rate-limited, and does not bypass
CAPTCHA, access controls, or HTTP errors.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sqlite3
import sys
import time
from pathlib import Path
from urllib.parse import urljoin, urlparse

import truststore
truststore.inject_into_ssl()

import httpx
from bs4 import BeautifulSoup, NavigableString, Tag

ROOT = Path(__file__).resolve().parents[1]
BASE_URL = "https://ege.fipi.ru/bank/"
PAGE_SIZE = 10
ORAL_SUBJECTS = {"english", "german", "french", "spanish", "chinese"}

# Official FIPI project identifiers. Subject codes match tasks_routes.SUBJECTS.
SUBJECTS: dict[str, tuple[str, str]] = {
    "russian": ("Русский язык", "AF0ED3F2557F8FFC4C06F80B6803FD26"),
    "math-basic": ("Математика (базовая)", "E040A72A1A3DABA14C90C97E0B6EE7DC"),
    "math-profile": ("Математика (профильная)", "AC437B34557F88EA4115D2F374B0A07B"),
    "informatics": ("Информатика", "B9ACA5BBB2E19E434CD6BEC25284C67F"),
    "physics": ("Физика", "BA1F39653304A5B041B656915DC36B38"),
    "chemistry": ("Химия", "EA45D8517ABEB35140D0D83E76F14A41"),
    "biology": ("Биология", "CA9D848A31849ED149D382C32A7A2BE4"),
    "history": ("История", "068A227D253BA6C04D0C832387FD0D89"),
    "social-studies": ("Обществознание", "756DF168F63F9A6341711C61AA5EC578"),
    "literature": ("Литература", "4F431E63B9C9B25246F00AD7B5253996"),
    "geography": ("География", "20E79180061DB32845C11FC7BD87C7C8"),
    "english": ("Английский язык", "4B53A6CB75B0B5E1427E596EB4931A2A"),
    "german": ("Немецкий язык", "B5963A8D84CF9020461EAE42F37F541F"),
    "french": ("Французский язык", "5BAC840990A3AF0A4EE80D1B5A1F9527"),
    "spanish": ("Испанский язык", "8C65A335D93D9DA047C42613F61416F3"),
    "chinese": ("Китайский язык", "F6298F3470D898D043E18BC680F60434"),
}


def _math_text(node: Tag) -> str:
    """Convert common MathML elements into readable linear notation."""
    name = (node.name or "").lower().split(":")[-1]
    children = [
        _math_text(child) if isinstance(child, Tag) else str(child).strip()
        for child in node.children
    ]
    value = "".join(children).strip()
    if name == "mfrac" and len(children) >= 2:
        return f"({children[0]})/({children[1]})"
    if name == "msup" and len(children) >= 2:
        return f"{children[0]}^{children[1]}"
    if name == "msub" and len(children) >= 2:
        return f"{children[0]}_{children[1]}"
    if name == "msqrt":
        return f"sqrt({value})"
    if name == "mroot" and len(children) >= 2:
        return f"root({children[0]}, {children[1]})"
    if name in {"math", "mrow", "mstyle", "semantics", "mtd", "mtr"}:
        return value
    return value


def _condition_text(cell: Tag) -> tuple[str, list[dict[str, str]]]:
    copied = BeautifulSoup(str(cell), "html.parser")
    root = copied.find("td", class_="cell_0") or copied
    for math in list(root.find_all("math")):
        math.replace_with(_math_text(math))
    media: list[dict[str, str]] = []
    for index, img in enumerate(root.find_all("img"), start=1):
        src = str(img.get("src", "")).strip()
        if not src:
            continue
        absolute = urljoin(BASE_URL, src)
        media.append({
            "url": absolute,
            "alt": str(img.get("alt", "")).strip() or f"Иллюстрация ФИПИ {index}",
        })
        img.replace_with(f" [Иллюстрация {index}] ")
    for br in root.find_all("br"):
        br.replace_with("\n")
    text = root.get_text(" ", strip=True)
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    return text.strip(), media



def _parse_fipi_interaction(block: Tag) -> tuple[dict, list[dict] | dict]:
    """Extract the actual answer controls and their FIPI serialization order."""
    form = block.find("form")
    if not isinstance(form, Tag):
        return {"kind": "unknown", "answer_encoding": "unknown", "controls": [], "form_present": False}, []

    controls: list[dict] = []
    options: list[dict] = []
    matching_left: list[dict] = []
    matching_right: dict[str, dict] = {}
    answer_table = form.find("table", class_="answer-table")
    answer_labels = []
    if isinstance(answer_table, Tag):
        first_row = answer_table.find("tr")
        if isinstance(first_row, Tag):
            answer_labels = [
                cell.get_text(" ", strip=True)
                for cell in first_row.find_all(["td", "th"], recursive=False)
            ]

    visible_types: set[str] = set()
    select_index = 0
    for node in form.find_all(["input", "select", "textarea"]):
        name = str(node.get("name", "")).strip()
        if not name or name == "guid":
            continue
        tag_name = node.name.lower()
        input_type = str(node.get("type", "select" if tag_name == "select" else tag_name)).lower()
        if input_type == "hidden":
            continue

        control = {"name": name, "type": input_type}
        if tag_name == "select":
            label = answer_labels[select_index] if select_index < len(answer_labels) else name
            select_index += 1
            select_options = []
            for option in node.find_all("option"):
                value = str(option.get("value", option.get_text(" ", strip=True))).strip()
                if not value:
                    continue
                option_label = option.get_text(" ", strip=True) or value
                if value == "0" and option_label.strip().casefold() in {"—", "-", "выберите", "выберите вариант"}:
                    continue
                select_options.append({"value": value, "label": option_label})
                matching_right.setdefault(value, {"id": value, "label": option_label})
            if not select_options:
                return {"kind": "unknown", "answer_encoding": "unknown", "controls": [], "form_present": True}, []
            control["options"] = select_options
            control["label"] = label
            controls.append(control)
            matching_left.append({"id": name, "label": label})
            visible_types.add("select")
            continue

        if input_type in {"checkbox", "radio"}:
            value = str(node.get("value", "1")).strip()
            row = node.find_parent("tr")
            label_node = node.find_parent("label")
            if isinstance(label_node, Tag):
                label = label_node.get_text(" ", strip=True)
            elif isinstance(row, Tag):
                cells = row.find_all(["td", "th"], recursive=False)
                if len(cells) >= 3:
                    label = " ".join(
                        part for part in (
                            cells[-2].get_text(" ", strip=True),
                            cells[-1].get_text(" ", strip=True),
                        ) if part
                    )
                else:
                    label = cells[-1].get_text(" ", strip=True) if cells else value
            else:
                label = value
            option_id = f"{name}:{value}"
            control.update({"id": option_id, "value": value, "label": label})
            controls.append(control)
            options.append({
                "id": option_id,
                "value": value,
                "label": label or value,
                "input_name": name,
                "input_value": value,
                "input_type": input_type,
            })
            visible_types.add(input_type)
            continue

        if input_type in {"text", "textarea"}:
            control["maxlength"] = node.get("maxlength")
            controls.append(control)
            visible_types.add("text")
            continue

        return {"kind": "unknown", "answer_encoding": "unknown", "controls": [], "form_present": True}, []

    if "select" in visible_types:
        return {
            "kind": "matching",
            "answer_encoding": "concatenated_select_values",
            "form_present": True,
            "controls": controls,
        }, {"left": matching_left, "right": list(matching_right.values())}
    if "checkbox" in visible_types:
        return {
            "kind": "multiple_choice",
            "answer_encoding": "binary_mask",
            "form_present": True,
            "controls": controls,
        }, options
    if "radio" in visible_types:
        return {
            "kind": "single_choice",
            "answer_encoding": "binary_mask",
            "form_present": True,
            "controls": controls,
        }, options
    if "text" in visible_types:
        return {
            "kind": "text",
            "answer_encoding": "raw_text",
            "form_present": True,
            "controls": controls,
        }, []
    return {"kind": "unknown", "answer_encoding": "unknown", "controls": [], "form_present": True}, []

def _parse_page(html: str) -> list[dict]:
    soup = BeautifulSoup(html, "html.parser")
    tasks: list[dict] = []
    for block in soup.select("div.qblock"):
        block_id = str(block.get("id", ""))
        if not block_id.startswith("q"):
            continue
        qid = block_id[1:]
        guid_input = block.find("input", attrs={"name": "guid"})
        guid = str(guid_input.get("value", "")).strip() if isinstance(guid_input, Tag) else ""
        cell = block.find("td", class_="cell_0")
        if not isinstance(cell, Tag):
            continue
        condition, media = _condition_text(cell)
        if not condition or not guid:
            continue

        answer_type = ""
        exam_number = None
        exam_number_source = None
        kes: list[str] = []
        info_rows: list[dict[str, str]] = []

        # Preserve official page attributes for diagnostics. Only exact numeric
        # position attributes are eligible for automatic classification.
        block_attributes = {
            str(key): " ".join(value) if isinstance(value, list) else str(value)
            for key, value in block.attrs.items()
            if str(key).lower().startswith(("data-", "aria-"))
        }
        for attr_name in ("data-exam-number", "data-task-number", "data-kim-number", "data-position"):
            raw_number = block.get(attr_name)
            match = re.fullmatch(r"\s*(\d{1,2})\s*", str(raw_number or ""))
            if match:
                exam_number = int(match.group(1))
                exam_number_source = f"fipi_page_attribute:{attr_name}"
                break

        info = soup.find(id=f"i{qid}")
        info_present = isinstance(info, Tag)
        if isinstance(info, Tag):
            for row in info.select("table tr"):
                cells = row.find_all(["td", "th"])
                if len(cells) < 2:
                    continue
                label = cells[0].get_text(" ", strip=True).lower().rstrip(":")
                value = cells[1].get_text(" ", strip=True)
                if not label and not value:
                    continue
                info_rows.append({"label": label, "value": value})
                if "тип ответа" in label:
                    answer_type = value
                elif any(marker in label for marker in (
                    "номер задания", "позиция в ким", "номер в ким",
                    "номер задания в ким", "позиция задания", "позиция ким",
                    "номер позиции", "позиция в экзаменационной работе"
                )):
                    # Do not extract a number from arbitrary prose: only a
                    # dedicated official position field with a numeric value.
                    match = re.fullmatch(r"\s*(?:№\s*)?(\d{1,2})\s*", value)
                    if match and exam_number is None:
                        exam_number = int(match.group(1))
                        exam_number_source = f"fipi_info_table:{label}"
                elif "кэс" in label:
                    kes.append(value)

        fipi_interaction, options = _parse_fipi_interaction(block)
        tasks.append({
            "qid": qid,
            "guid": guid,
            "question": condition,
            "media": media,
            "answer_type": answer_type,
            "fipi_interaction": fipi_interaction,
            "options": options,
            "exam_number": exam_number,
            "exam_number_source": exam_number_source,
            "kes": kes,
            "fipi_info_present": info_present,
            "fipi_info_rows": info_rows,
            "fipi_block_attributes": block_attributes,
        })
    return tasks


def _fetch_subject(client: httpx.Client, project: str, limit: int, delay: float) -> list[dict]:
    found: list[dict] = []
    page = 0
    while len(found) < limit:
        request_params = {
            "proj": project,
            "page": page,
            "pagesize": PAGE_SIZE,
            "init_filter_themes": 1 if page == 0 else None,
        }
        response = None
        for attempt in range(3):
            try:
                response = client.get("questions.php", params=request_params)
                break
            except httpx.TransportError as exc:
                if attempt == 2:
                    raise RuntimeError(
                        "Не удалось подключиться к открытому банку ФИПИ после трёх попыток. "
                        "Инвентаризация остановлена без обхода ограничений доступа."
                    ) from exc
                time.sleep(min(max(delay, 1.0) * (2 ** (attempt + 1)), 30.0))
        if response is None:
            raise RuntimeError("ФИПИ не вернул ответ на запрос страницы.")
        if response.status_code in (403, 429):
            raise RuntimeError(
                f"ФИПИ вернул HTTP {response.status_code}. Импорт остановлен; "
                "скрипт не пытается обходить ограничения доступа."
            )
        response.raise_for_status()
        html = response.content.decode("windows-1251", errors="replace")
        page_tasks = _parse_page(html)
        if not page_tasks:
            if page == 0:
                raise RuntimeError(
                    "Не удалось распознать задания ФИПИ. Возможно, сайт недоступен "
                    "из вашей сети или изменил разметку."
                )
            break
        found.extend(page_tasks)
        page += 1
        if len(found) < limit:
            time.sleep(delay)
    return found[:limit]



def _filter_tasks_by_position_quota(
    tasks: list[dict],
    quota_payload: dict,
    subject_code: str,
) -> list[dict]:
    selected_by_subject = quota_payload.get("selected_qids", {})
    if not isinstance(selected_by_subject, dict) or subject_code not in selected_by_subject:
        raise ValueError(f"В файле квот отсутствует предмет {subject_code}.")
    selected_by_position = selected_by_subject[subject_code]
    if not isinstance(selected_by_position, dict):
        raise ValueError(f"Некорректная квота для предмета {subject_code}.")
    selected_qids = {
        str(qid)
        for qids in selected_by_position.values()
        if isinstance(qids, list)
        for qid in qids
    }
    return [task for task in tasks if str(task.get("qid") or "") in selected_qids]

def _init_db(db_path: Path) -> None:
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    import tasks_routes

    previous = tasks_routes.DB_PATH
    try:
        tasks_routes.DB_PATH = db_path
        tasks_routes.init_tasks_db()
    finally:
        tasks_routes.DB_PATH = previous


def _load_answer_keys(path: Path | None) -> dict[str, dict]:
    """Load independently verified answer keys keyed by FIPI question ID.

    The official open bank does not expose the answer text in its listing.
    Therefore only explicitly verified entries with a source URL are eligible
    for automatic checking. Missing entries remain pending manual review.
    """
    if path is None or not path.exists():
        return {}
    payload = json.loads(path.read_text(encoding="utf-8"))
    entries = payload.get("answers", {})
    if not isinstance(entries, dict):
        raise ValueError("Файл ключей должен содержать объект answers.")
    verified: dict[str, dict] = {}
    for qid, entry in entries.items():
        if not isinstance(entry, dict) or entry.get("verified") is not True:
            continue
        answers = entry.get("answers")
        source_url = str(entry.get("source_url", "")).strip()
        verified_by = str(entry.get("verified_by", "")).strip()
        parsed_source = urlparse(source_url)
        trusted_source = (
            parsed_source.scheme == "https"
            and parsed_source.hostname in {"fipi.ru", "www.fipi.ru", "ege.fipi.ru", "doc.fipi.ru"}
        )
        normalized_answers = (
            [str(value).strip() for value in answers if str(value).strip()]
            if isinstance(answers, list)
            and all(isinstance(value, (str, int, float)) and not isinstance(value, bool) for value in answers)
            else []
        )
        if (
            str(qid).strip()
            and normalized_answers
            and trusted_source
            and verified_by
        ):
            verified[str(qid)] = {
                "answers": normalized_answers,
                "source_url": source_url,
                "verified_by": verified_by,
            }
    return verified


def _is_extended_response(task: dict) -> bool:
    answer_type = str(task.get("answer_type", "")).casefold().replace("ё", "е")
    question = str(task.get("question", "")).casefold().replace("ё", "е")
    return (
        "развернут" in answer_type
        or "сочинение" in answer_type
        or "эссе" in answer_type
        or "сочинение" in question
        or "напишите сочинение" in question
    )

def _is_short_answer(task: dict) -> bool:
    """Only explicitly declared short-answer tasks may use solve.php."""
    answer_type = str(task.get("answer_type", "")).casefold().replace("ё", "е")
    return "краткий ответ" in answer_type or "короткий ответ" in answer_type or answer_type == "short answer"




def _load_rubrics(path: Path | None = None) -> dict[str, dict[str, dict]]:
    """Load official subject/position rubrics after validating source and score totals."""
    rubric_path = path or (ROOT / "data" / "bank" / "fipi_rubrics_2027.json")
    if not rubric_path.exists():
        return {}
    payload = json.loads(rubric_path.read_text(encoding="utf-8"))
    if payload.get("exam_year") != 2027:
        return {}
    subjects = payload.get("subjects", {})
    if not isinstance(subjects, dict):
        raise ValueError("Файл критериев ФИПИ должен содержать объект subjects.")
    structure_path = ROOT / "data" / "bank" / "exam_structure_2027.json"
    structure = json.loads(structure_path.read_text(encoding="utf-8")) if structure_path.exists() else {}
    structure_subjects = structure.get("subjects", {})
    result: dict[str, dict[str, dict]] = {}
    for subject_code, positions in subjects.items():
        if not isinstance(positions, dict):
            continue
        allowed_positions = {
            str(group.get("exam_number"))
            for group in structure_subjects.get(subject_code, {}).get("exam_numbers", [])
            if isinstance(group, dict) and isinstance(group.get("exam_number"), int)
        }
        for position, rubric in positions.items():
            if str(position) not in allowed_positions:
                continue
            if not isinstance(rubric, dict):
                continue
            source_url = str(rubric.get("source_url", "")).strip()
            parsed_source = urlparse(source_url)
            if (
                parsed_source.scheme != "https"
                or parsed_source.hostname not in {"fipi.ru", "www.fipi.ru", "ege.fipi.ru", "doc.fipi.ru"}
            ):
                continue
            criteria = rubric.get("criteria")
            if not isinstance(criteria, list) or not criteria:
                continue
            valid_criteria = []
            for criterion in criteria:
                if not isinstance(criterion, dict):
                    continue
                criterion_id = str(criterion.get("id", "")).strip()
                name = str(criterion.get("name", "")).strip()
                description = str(criterion.get("description", "")).strip()
                max_score = criterion.get("max_score")
                if (
                    not criterion_id or not name or not description
                    or not isinstance(max_score, (int, float))
                    or isinstance(max_score, bool) or not math.isfinite(max_score)
                    or max_score < 0
                ):
                    valid_criteria = []
                    break
                valid_criteria.append({
                    "id": criterion_id,
                    "name": name,
                    "description": description,
                    "max_score": float(max_score),
                })
            max_score = rubric.get("max_score")
            criterion_ids = {item["id"] for item in valid_criteria}
            dependencies = rubric.get("score_dependencies", [])
            dependencies_valid = isinstance(dependencies, list)
            if dependencies_valid:
                for dependency in dependencies:
                    condition = dependency.get("when", {}) if isinstance(dependency, dict) else {}
                    referenced = [condition.get("criterion_id")] if isinstance(condition, dict) and condition.get("criterion_id") else []
                    if isinstance(condition, dict) and isinstance(condition.get("sum_criteria"), list):
                        referenced.extend(condition["sum_criteria"])
                    if isinstance(dependency, dict):
                        referenced.extend(dependency.get("force_zero", []))
                    if any(str(item) not in criterion_ids for item in referenced):
                        dependencies_valid = False
                        break
            policy = rubric.get("ai_policy", {})
            policy_valid = (
                isinstance(policy, dict)
                and policy.get("advisory_only") is True
                and policy.get("human_confirmation_required") is True
                and policy.get("auto_grade_allowed") is False
            )
            word_count_min = rubric.get("word_count_min")
            word_count_valid = (
                word_count_min is None
                or (isinstance(word_count_min, int) and not isinstance(word_count_min, bool) and word_count_min > 0)
            )
            if (
                not valid_criteria
                or not isinstance(max_score, (int, float))
                or isinstance(max_score, bool)
                or not math.isfinite(max_score)
                or abs(sum(x["max_score"] for x in valid_criteria) - float(max_score)) > 1e-9
                or not dependencies_valid
                or not policy_valid
                or not word_count_valid
            ):
                continue
            result.setdefault(str(subject_code), {})[str(position)] = {
                **rubric,
                "criteria": valid_criteria,
                "max_score": float(max_score),
            }
    return result


def _checking_for_task(
    task: dict,
    answer_keys: dict[str, dict],
    project: str = "",
    subject_code: str = "",
    exam_number: int | None = None,
    rubrics: dict[str, dict[str, dict]] | None = None,
) -> tuple[str, dict, str]:
    """Return task type, checking config and answer field without guessing."""
    if _is_extended_response(task):
        rubric = (rubrics or {}).get(subject_code, {}).get(str(exam_number), {})
        grading = {"mode": "manual", "max_score": 1}
        config = {
            "source": "fipi_open_bank",
            "fipi_guid": task["guid"],
            "fipi_qid": task["qid"],
            "note": "Развёрнутый ответ: итоговую оценку подтверждает преподаватель.",
        }
        if rubric:
            grading = {
                "mode": "manual",
                "max_score": rubric["max_score"],
                "criteria": rubric["criteria"],
            }
            config.update({
                "rubric_id": rubric.get("rubric_id"),
                "rubric_source_url": rubric.get("source_url"),
                "rubric_year": 2027,
                "rubric_context": rubric.get("rubric_context", ""),
                "score_dependencies": rubric.get("score_dependencies", []),
                "global_rules": rubric.get("global_rules", []),
                "word_count_min": rubric.get("word_count_min"),
                "ai_policy": rubric.get("ai_policy", {
                    "advisory_only": True,
                    "human_confirmation_required": True,
                    "auto_grade_allowed": False,
                }),
                "note": "Развёрнутый ответ: доступна только предварительная AI-рекомендация по критериям ФИПИ; итоговую оценку подтверждает преподаватель.",
            })
        config["grading"] = grading
        return "long_text", config, ""

    interaction = task.get("fipi_interaction") or {}
    interaction_kind = interaction.get("kind")
    answer_encoding = interaction.get("answer_encoding")
    recognized_encodings = {
        "text": "raw_text",
        "single_choice": "binary_mask",
        "multiple_choice": "binary_mask",
        "matching": "concatenated_select_values",
    }

    # The actual HTML controls are stronger evidence than a vague label.
    # Only known, serializable FIPI control formats may be auto-checked.
    if interaction_kind in recognized_encodings and answer_encoding == recognized_encodings[interaction_kind]:
        if interaction_kind == "text" and not _is_short_answer(task):
            interaction_kind = None
        else:
            key = answer_keys.get(str(task["qid"])) if interaction_kind == "text" else None
            if key and key["answers"]:
                answers = key["answers"]
                config = {
                    "grading": {"mode": "exact", "max_score": 1},
                    "correct_answers": answers,
                    "source": "fipi_open_bank",
                    "fipi_guid": task["guid"],
                    "fipi_qid": task["qid"],
                    "answer_key_source": key["source_url"],
                    "answer_key_verified": True,
                    "answer_key_verified_by": key["verified_by"],
                }
                return "text", config, answers[0]

            config = {
                "grading": {"mode": "fipi_remote", "max_score": 1},
                "source": "fipi_open_bank",
                "fipi_guid": task["guid"],
                "fipi_qid": task["qid"],
                "fipi_project": project,
                "fipi_answer_encoding": answer_encoding,
                "fipi_controls": interaction.get("controls", []),
                "note": (
                    "Ответ передаётся в официальный solve.php ФИПИ в формате "
                    "исходной формы задания."
                ),
            }
            return interaction_kind, config, ""

    # A short-answer label with no parseable form can still be a plain text
    # field. Unknown selection/matching formats are never guessed.
    if _is_short_answer(task) and not interaction.get("form_present", False):
        key = answer_keys.get(str(task["qid"]))
        if key and key["answers"]:
            answers = key["answers"]
            config = {
                "grading": {"mode": "exact", "max_score": 1},
                "correct_answers": answers,
                "source": "fipi_open_bank",
                "fipi_guid": task["guid"],
                "fipi_qid": task["qid"],
                "answer_key_source": key["source_url"],
                "answer_key_verified": True,
                "answer_key_verified_by": key["verified_by"],
            }
            return "text", config, answers[0]

        return (
            "text",
            {
                "grading": {"mode": "fipi_remote", "max_score": 1},
                "source": "fipi_open_bank",
                "fipi_guid": task["guid"],
                "fipi_qid": task["qid"],
                "fipi_project": project,
                "fipi_answer_encoding": "raw_text",
                "fipi_controls": [],
                "note": (
                    "Краткий ответ проверяется через официальный механизм ФИПИ. "
                    "Если ФИПИ временно недоступен, попытка попадёт в ожидание проверки."
                ),
            },
            "",
        )

    return (
        "text",
        {
            "grading": {"mode": "manual", "max_score": 1},
            "source": "fipi_open_bank",
            "fipi_guid": task.get("guid", ""),
            "fipi_qid": task.get("qid", ""),
            "note": (
                "Формат ответа ФИПИ не распознан как автоматически проверяемый. "
                "Автоматическая проверка отключена до подтверждения формата."
            ),
        },
        "",
    )


def _load_classifications(
    path: Path | None,
    subject_code: str,
    structure_path: Path | None = None,
) -> dict[str, dict]:
    """Load reviewed mappings and validate topics against the official subject structure."""
    if path is None or not path.exists():
        return {}
    payload = json.loads(path.read_text(encoding="utf-8"))
    structure_file = structure_path or (
        ROOT / "data" / "bank" / "exam_structure_2027.json"
    )
    allowed_topics: dict[int, set[str]] = {}
    if structure_file.exists():
        structure_payload = json.loads(structure_file.read_text(encoding="utf-8"))
        structure_subject = structure_payload.get("subjects", {}).get(subject_code, {})
        for group in structure_subject.get("exam_numbers", []):
            number = group.get("exam_number")
            topics = group.get("topics", [])
            title = str(group.get("title", "")).strip()
            if isinstance(number, int) and isinstance(topics, list):
                allowed_topics[number] = {
                    *(str(topic).strip() for topic in topics if str(topic).strip()),
                    *([title] if title else []),
                }
    subjects = payload.get("subjects", {})
    entries = subjects.get(subject_code, {}) if isinstance(subjects, dict) else {}
    if not isinstance(entries, dict):
        raise ValueError(f"Некорректная классификация для предмета {subject_code}.")
    result: dict[str, dict] = {}
    for qid, entry in entries.items():
        if not isinstance(entry, dict):
            continue
        number = entry.get("exam_number")
        topic = str(entry.get("topic", "")).strip()
        source_url = str(entry.get("source_url", "")).strip()
        parsed_source = urlparse(source_url)
        trusted_source = (
            parsed_source.scheme == "https"
            and parsed_source.hostname in {"fipi.ru", "www.fipi.ru", "ege.fipi.ru", "doc.fipi.ru"}
        )
        # Fail closed: both KIM position and topic must exist in the official structure.
        topic_is_in_structure = (
            isinstance(number, int)
            and not isinstance(number, bool)
            and number in allowed_topics
            and topic in allowed_topics[number]
        )
        method = str(entry.get("classification_method", "")).strip()
        validation_status = str(entry.get("validation_status", "")).strip()
        review_status = str(entry.get("review_status", "")).strip()
        verified_by = str(entry.get("verified_by", "")).strip()
        provenance_is_valid = (
            validation_status == "auto_accepted_by_rule"
            and method in {
                "unique_official_kes_code_position",
                "official_fipi_page_position",
                "official_literature_specification_task_form",
                "official_math_basic_specification_task_form",
                "official_math_profile_specification_task_form",
                "official_math_specification_task_form",
                "official_biology_specification_task_form",
                "official_informatics_specification_task_form",
                "official_russian_specification_task_form",
                "official_physics_specification_task_form",
                "official_chemistry_specification_task_form",
                "official_history_specification_task_form",
                "official_geography_specification_task_form",
                "official_social_studies_specification_task_form",
                "official_language_writing_task_form",
            }
        ) or (
            review_status == "human_verified"
            and bool(verified_by)
        )
        if (isinstance(number, int) and not isinstance(number, bool)
                and 1 <= number <= 99 and topic and trusted_source
                and topic_is_in_structure and provenance_is_valid):
            result[str(qid)] = {
                "exam_number": number,
                "topic": topic,
                "source_url": source_url,
                "classification_method": method or "human_verified",
                "validation_status": validation_status or review_status,
            }
    return result


def _auto_classify_official_page_positions(
    tasks: list[dict],
    subject_code: str,
    structure_path: Path | None = None,
) -> dict[str, dict]:
    """Accept explicit KIM positions exposed by official FIPI pages."""
    structure_file = structure_path or (ROOT / "data" / "bank" / "exam_structure_2027.json")
    if not structure_file.exists():
        return {}
    payload = json.loads(structure_file.read_text(encoding="utf-8"))
    subject = payload.get("subjects", {}).get(subject_code, {})
    groups = {
        group.get("exam_number"): group
        for group in subject.get("exam_numbers", [])
        if isinstance(group, dict) and isinstance(group.get("exam_number"), int)
    }
    result: dict[str, dict] = {}
    for task in tasks:
        qid = str(task.get("qid") or "").strip()
        number = task.get("exam_number")
        source = str(task.get("exam_number_source") or "")
        group = groups.get(number)
        if (
            not qid or not isinstance(number, int) or isinstance(number, bool)
            or not source.startswith(("fipi_page_attribute:", "fipi_info_table:"))
            or not isinstance(group, dict)
        ):
            continue
        topics = group.get("topics")
        if not isinstance(topics, list) or not topics:
            continue
        # The position title is the stable label for a confirmed KIM number.
        # Do not assign an arbitrary first KES subtopic to every task in that position.
        topic = str(group.get("title") or "").strip()
        if not topic:
            topic = str(topics[0]).strip()
        if not topic:
            continue
        result[qid] = {
            "exam_number": number,
            "topic": topic,
            "source_url": "https://ege.fipi.ru/bank/",
            "classification_method": "official_fipi_page_position",
            "validation_status": "auto_accepted_by_rule",
        }
    return result


def _auto_classify_unique_kes_positions(
    tasks: list[dict],
    subject_code: str,
    structure_path: Path | None = None,
) -> dict[str, dict]:
    """Accept only explicitly sourced KES codes that resolve to one KIM position."""
    structure_file = structure_path or (ROOT / "data" / "bank" / "exam_structure_2027.json")
    if not structure_file.exists():
        return {}
    payload = json.loads(structure_file.read_text(encoding="utf-8"))
    subject = payload.get("subjects", {}).get(subject_code, {})
    code_to_numbers: dict[str, set[int]] = {}
    groups_by_number: dict[int, dict] = {}
    code_pattern = re.compile(r"(?<!\d)(\d{1,2}(?:\.\d{1,2}){1,2})(?!\d)")
    trusted_hosts = {"fipi.ru", "www.fipi.ru", "doc.fipi.ru", "ege.fipi.ru"}

    for group in subject.get("exam_numbers", []):
        if not isinstance(group, dict) or not isinstance(group.get("exam_number"), int):
            continue
        number = group["exam_number"]
        groups_by_number[number] = group
        # A code is evidence only when explicitly stored as KES and accompanied
        # by an official FIPI provenance URL. Topic prose is never parsed as KES.
        source = urlparse(str(group.get("kes_codes_source_url") or ""))
        source_is_trusted = source.scheme == "https" and source.hostname in trusted_hosts
        explicit_codes = group.get("kes_codes", [])
        if source_is_trusted and isinstance(explicit_codes, list):
            for value in explicit_codes:
                for code in set(code_pattern.findall(str(value))):
                    code_to_numbers.setdefault(code, set()).add(number)

    result: dict[str, dict] = {}
    for task in tasks:
        qid = str(task.get("qid") or "").strip()
        raw_kes = task.get("kes", [])
        if not qid or not isinstance(raw_kes, list) or not raw_kes:
            continue
        task_codes: set[str] = set()
        for value in raw_kes:
            task_codes.update(code_pattern.findall(str(value)))
        if not task_codes:
            continue

        resolved_numbers: set[int] = set()
        unambiguous = True
        answer_type = str(task.get("answer_type") or "").casefold().replace("ё", "е")
        for code in task_codes:
            targets = set(code_to_numbers.get(code, set()))
            if subject_code == "math-profile":
                if "краткий ответ" in answer_type or "короткий ответ" in answer_type:
                    targets = {number for number in targets if groups_by_number[number].get("part") == 1}
                elif "развернут" in answer_type:
                    targets = {number for number in targets if groups_by_number[number].get("part") == 2}
            if len(targets) != 1:
                unambiguous = False
                break
            resolved_numbers.update(targets)
        if not unambiguous or len(resolved_numbers) != 1:
            continue

        number = next(iter(resolved_numbers))
        group = groups_by_number[number]
        expected_type = str(group.get("answer_type") or "").casefold().replace("ё", "е")
        if expected_type == "short" and not (
            "краткий ответ" in answer_type or "короткий ответ" in answer_type or answer_type == "short answer"
        ):
            continue
        if expected_type == "extended" and not (
            "развернут" in answer_type or "сочинение" in answer_type or "эссе" in answer_type
        ):
            continue
        topic = str(group.get("title") or "").strip()
        if not topic:
            topics = group.get("topics", [])
            if len(topics) != 1:
                continue
            topic = str(topics[0]).strip()
        if not topic:
            continue
        result[qid] = {
            "exam_number": number,
            "topic": topic,
            "source_url": str(group["kes_codes_source_url"]),
            "classification_method": "unique_official_kes_code_position",
            "validation_status": "auto_accepted_by_rule",
        }
    return result


def _auto_classify_specification_kes_positions(
    tasks: list[dict],
    subject_code: str,
    evidence_path: Path | None,
    structure_path: Path | None = None,
) -> dict[str, dict]:
    """Map math KES to positions only from a complete official specification table."""
    if subject_code not in {"math-basic", "math-profile"} or evidence_path is None:
        return {}
    if not evidence_path.is_file():
        return {}
    report = json.loads(evidence_path.read_text(encoding="utf-8"))
    if (
        report.get("exam_year") != 2027
        or report.get("purpose") != "evidence_only_no_open_bank_qid_classification"
    ):
        return {}
    expected_count = 21 if subject_code == "math-basic" else 19
    documents = [
        item for item in report.get("documents", [])
        if item.get("subject") == subject_code
        and any(marker in str(item.get("file") or "").casefold() for marker in ("спец", "spec"))
        and urlparse(str(item.get("archive_url") or "")).scheme == "https"
        and urlparse(str(item.get("archive_url") or "")).hostname == "doc.fipi.ru"
        and re.fullmatch(r"[a-f0-9]{64}", str(item.get("archive_sha256") or "")) is not None
        and re.fullmatch(r"[a-f0-9]{64}", str(item.get("pdf_sha256") or "")) is not None
        and len(item.get("official_exam_plan", [])) == expected_count
        and item.get("exam_plan_validation", {}).get("expected_positions") == expected_count
        and item.get("exam_plan_validation", {}).get("numbers_complete") is True
        and not item.get("exam_plan_validation", {}).get("duplicate_numbers")
        and not item.get("exam_plan_validation", {}).get("missing_numbers")
        and sorted(row.get("exam_number") for row in item.get("official_exam_plan", []))
            == list(range(1, expected_count + 1))
    ]
    if len(documents) != 1:
        return {}

    structure_file = structure_path or (ROOT / "data" / "bank" / "exam_structure_2027.json")
    if not structure_file.is_file():
        return {}
    structure = json.loads(structure_file.read_text(encoding="utf-8"))
    groups = {
        group.get("exam_number"): group
        for group in structure.get("subjects", {}).get(subject_code, {}).get("exam_numbers", [])
        if isinstance(group, dict) and isinstance(group.get("exam_number"), int)
    }
    code_to_numbers: dict[str, set[int]] = {}
    for row in documents[0]["official_exam_plan"]:
        number = row.get("exam_number")
        codes = row.get("content_codes", [])
        if not isinstance(number, int) or not isinstance(codes, list):
            continue
        for code in codes:
            code_to_numbers.setdefault(str(code), set()).add(number)

    result: dict[str, dict] = {}
    for task in tasks:
        qid = str(task.get("qid") or "").strip()
        raw_kes = task.get("kes", [])
        if not qid or not isinstance(raw_kes, list) or not raw_kes:
            continue
        task_codes: set[str] = set()
        for value in raw_kes:
            task_codes.update(re.findall(r"(?<!\d)(\d{1,2}(?:\.\d{1,2}){1,2})(?!\d)", str(value)))
        if not task_codes:
            continue

        answer_type = str(task.get("answer_type") or "").casefold().replace("ё", "е")
        resolved: set[int] = set()
        for code in task_codes:
            targets = set(code_to_numbers.get(code, set()))
            if subject_code == "math-profile":
                if "краткий ответ" in answer_type or "короткий ответ" in answer_type:
                    targets = {number for number in targets if groups.get(number, {}).get("part") == 1}
                elif "развернут" in answer_type:
                    targets = {number for number in targets if groups.get(number, {}).get("part") == 2}
            if len(targets) != 1:
                resolved = set()
                break
            resolved.update(targets)
        if len(resolved) != 1:
            continue

        number = next(iter(resolved))
        group = groups.get(number)
        if not group:
            continue
        expected_type = str(group.get("answer_type") or "").casefold()
        if expected_type == "short" and not (
            "краткий ответ" in answer_type or "короткий ответ" in answer_type or answer_type == "short answer"
        ):
            continue
        if expected_type == "extended" and not (
            "развернут" in answer_type or "сочинение" in answer_type or "эссе" in answer_type
        ):
            continue
        topic = str(group.get("title") or "").strip()
        if not topic:
            continue
        source_url = str(documents[0].get("archive_url") or "")
        parsed_source = urlparse(source_url)
        if parsed_source.scheme != "https" or parsed_source.hostname != "doc.fipi.ru":
            continue
        result[qid] = {
            "exam_number": number,
            "topic": topic,
            "source_url": source_url,
            "classification_method": "official_math_specification_task_form",
            "validation_status": "auto_accepted_by_rule",
        }
    return result


def split_oral_tasks(tasks: list[dict], oral_qids: set[str]) -> tuple[list[dict], list[dict]]:
    written: list[dict] = []
    oral: list[dict] = []
    for task in tasks:
        if str(task.get("qid", "")) in oral_qids:
            oral.append(task)
        else:
            written.append(task)
    return written, oral



def _classification_review_reason(
    task: dict,
    subject_code: str,
    structure_path: Path | None = None,
) -> str:
    """Explain why a task cannot be safely assigned to an official KIM position."""
    raw_kes = task.get("kes", [])
    if not isinstance(raw_kes, list) or not raw_kes:
        return "missing_kes_metadata"
    pattern = re.compile(r"(?<!\d)(\d{1,2}(?:\.\d{1,2}){1,2})(?!\d)")
    task_codes: set[str] = set()
    for value in raw_kes:
        task_codes.update(pattern.findall(str(value)))
    if not task_codes:
        return "no_recognized_kes_codes"

    structure_file = structure_path or (ROOT / "data" / "bank" / "exam_structure_2027.json")
    if not structure_file.is_file():
        return "official_structure_unavailable"
    payload = json.loads(structure_file.read_text(encoding="utf-8"))
    groups = payload.get("subjects", {}).get(subject_code, {}).get("exam_numbers", [])
    code_to_numbers: dict[str, set[int]] = {}
    has_official_codes = False
    for group in groups:
        if not isinstance(group, dict) or not isinstance(group.get("exam_number"), int):
            continue
        source = urlparse(str(group.get("kes_codes_source_url") or ""))
        if source.scheme != "https" or source.hostname not in {"fipi.ru", "www.fipi.ru", "doc.fipi.ru", "ege.fipi.ru"}:
            continue
        codes = group.get("kes_codes", [])
        if not isinstance(codes, list) or not codes:
            continue
        has_official_codes = True
        for value in codes:
            for code in pattern.findall(str(value)):
                code_to_numbers.setdefault(code, set()).add(group["exam_number"])

    if not has_official_codes:
        return "official_kes_mapping_unavailable"
    targets_by_code = {code: code_to_numbers.get(code, set()) for code in task_codes}
    if all(not targets for targets in targets_by_code.values()):
        return "kes_not_in_official_mapping"
    if any(len(targets) > 1 for targets in targets_by_code.values()):
        return "kes_maps_to_multiple_positions"

    answer_type = str(task.get("answer_type") or "").casefold().replace("ё", "е")
    resolved: set[int] = set()
    for code, targets in targets_by_code.items():
        if not targets:
            return "kes_not_in_official_mapping"
        filtered = set(targets)
        if subject_code == "math-profile":
            if "краткий ответ" in answer_type or "короткий ответ" in answer_type:
                filtered = {
                    number for number in filtered
                    if any(g.get("exam_number") == number and g.get("part") == 1 for g in groups)
                }
            elif "развернут" in answer_type:
                filtered = {
                    number for number in filtered
                    if any(g.get("exam_number") == number and g.get("part") == 2 for g in groups)
                }
        if not filtered:
            return "answer_type_mismatch"
        resolved.update(filtered)
    if len(resolved) > 1:
        return "kes_codes_point_to_different_positions"

    number = next(iter(resolved))
    group = next((g for g in groups if g.get("exam_number") == number), {})
    expected_type = str(group.get("answer_type") or "").casefold()
    if expected_type == "short" and not (
        "краткий ответ" in answer_type or "короткий ответ" in answer_type or answer_type == "short answer"
    ):
        return "answer_type_mismatch"
    if expected_type == "extended" and not (
        "развернут" in answer_type or "сочинение" in answer_type or "эссе" in answer_type
    ):
        return "answer_type_mismatch"
    return "no_verified_unique_mapping"

def _write_review_queue(
    output_dir: Path,
    subject_code: str,
    tasks: list[dict],
    oral_tasks: list[dict] | None = None,
    oral_classifications: dict[str, dict] | None = None,
    classifications: dict[str, dict] | None = None,
) -> Path:
    """Write a local-only review file; this never imports tasks into SQLite."""
    output_dir.mkdir(parents=True, exist_ok=True)
    source_url = (
        "https://fipi.ru/ege/demoversii-specifikacii-kodifikatory"
    )
    items = []
    classification_template: dict[str, dict] = {}
    classifications = classifications or {}
    unresolved_count = 0
    for task in tasks:
        qid = str(task["qid"])
        classification = classifications.get(qid, {})
        exam_number = classification.get("exam_number")
        topic = classification.get("topic")
        if not exam_number or not topic:
            unresolved_count += 1
        review_reason = (
            None if exam_number and topic
            else _classification_review_reason(task, subject_code)
        )
        items.append({
            "qid": qid,
            "guid": str(task["guid"]),
            "parser_detected_exam_number": task.get("exam_number"),
            "answer_type": task.get("answer_type", ""),
            "question": task.get("question", ""),
            "kes": task.get("kes", []),
            "fipi_info_present": task.get("fipi_info_present", False),
            "fipi_info_rows": task.get("fipi_info_rows", []),
            "fipi_block_attributes": task.get("fipi_block_attributes", {}),
            "classification_status": "requires_review" if not exam_number or not topic else "classified",
            "classification_reason": review_reason,
            "suggested_next_step": (
                "Check the task against the official specification and KIM position."
                if review_reason else None
            ),
        })
        # Already classified entries are retained for audit but do not require manual review.
        classification_template[qid] = {
            "exam_number": exam_number,
            "topic": topic,
            "source_url": classification.get("source_url", source_url),
            "classification_method": classification.get("classification_method", ""),
            "validation_status": classification.get("validation_status", ""),
            "parser_detected_exam_number": task.get("exam_number"),
            "question": task.get("question", ""),
            "kes": task.get("kes", []),
            "fipi_info_present": task.get("fipi_info_present", False),
            "fipi_info_rows": task.get("fipi_info_rows", []),
            "fipi_block_attributes": task.get("fipi_block_attributes", {}),
        }
    payload = {
        "schema_version": 1,
        "subject_code": subject_code,
        "classification_status": "requires_human_review" if unresolved_count else "fully_classified",
        "unresolved_count": unresolved_count,
        "warning": (
            "Only entries with classification_status=requires_review need attention. "
            "parser_detected_exam_number is diagnostic only and is not accepted as proof."
        ),
        "subjects": {subject_code: classification_template},
        "items": items,
    }
    target = output_dir / f"{subject_code}_review_queue.json"
    target.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    oral_tasks = oral_tasks or []
    oral_classifications = oral_classifications or {}
    if oral_tasks:
        oral_payload = {
            "schema_version": 1,
            "subject_code": subject_code,
            "classification_status": "separate_oral_part",
            "warning": "These oral tasks are excluded from the written task bank.",
            "items": [
                {
                    "qid": str(task["qid"]),
                    "guid": str(task["guid"]),
                    "oral_task_number": oral_classifications.get(str(task["qid"]), {}).get("oral_task_number"),
                    "topic": oral_classifications.get(str(task["qid"]), {}).get("topic"),
                    "question": task.get("question", ""),
                    "kes": task.get("kes", []),
                }
                for task in oral_tasks
            ],
        }
        oral_target = output_dir / f"{subject_code}_oral_review_queue.json"
        oral_target.write_text(
            json.dumps(oral_payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    return target


def _save_tasks(
    db_path: Path,
    subject_code: str,
    project: str,
    tasks: list[dict],
    answer_keys: dict[str, dict] | None = None,
    classifications: dict[str, dict] | None = None,
    oral_qids: set[str] | None = None,
) -> int:
    answer_keys = answer_keys or {}
    classifications = classifications or {}
    oral_qids = oral_qids or set()
    rubrics = _load_rubrics()
    inserted = 0
    conn = sqlite3.connect(db_path, timeout=15)
    try:
        conn.execute("PRAGMA foreign_keys = ON")
        for task in tasks:
            qid = task["qid"]
            if str(qid) in oral_qids:
                continue
            source = (
                f"ФИПИ — Открытый банк заданий ЕГЭ; qid={qid}; GUID={task['guid']}; "
                f"https://ege.fipi.ru/bank/index.php?proj={project}"
            )
            kes = ", ".join(task["kes"])
            classification = classifications.get(str(qid), {})
            # Only a reviewed qid mapping may assign an EGE task number.
            exam_number = classification.get("exam_number")
            topic = classification.get("topic") or (f"КЭС: {kes}" if kes else "Без тематической классификации")
            task_type, checking, answer = _checking_for_task(
                task, answer_keys, project, subject_code, exam_number, rubrics
            )
            existing = conn.execute(
                "SELECT id FROM tasks WHERE subject_code=? AND source=?",
                (subject_code, source),
            ).fetchone()
            values = (
                topic,
                task["question"],
                answer,
                (
                    "Развёрнутый ответ будет проверяться преподавателем."
                    if task_type == "long_text"
                    else (
                        "Ответ сверяется с подтверждённым ключом."
                        if checking["grading"]["mode"] == "exact"
                        else (
                            "Краткий ответ проверяется через официальный сервис ФИПИ."
                            if checking["grading"]["mode"] == "fipi_remote"
                            else "Задание ожидает ручной проверки."
                        )
                    )
                ),
                None,
                "medium",
                source,
                task_type,
                json.dumps(task.get("options", []), ensure_ascii=False),
                json.dumps(task["media"], ensure_ascii=False),
                json.dumps(checking, ensure_ascii=False),
                exam_number,
            )
            if existing:
                conn.execute(
                    """
                    UPDATE tasks SET topic=?, question=?, answer=?, hint=?,
                        explanation=?, difficulty=?, source=?, task_type=?,
                        options_json=?, media_json=?, checking_config_json=?,
                        exam_number=COALESCE(?, exam_number), is_active=1
                    WHERE id=?
                    """,
                    (*values, existing[0]),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO tasks (
                        subject_code, topic, question, answer, hint, explanation,
                        difficulty, source, task_type, options_json, media_json,
                        checking_config_json, exam_number, variant_label, is_active
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1)
                    """,
                    (subject_code, *values, f"ФИПИ · {qid}"),
                )
                inserted += 1
            conn.execute(
                "INSERT OR IGNORE INTO topics(subject_code, name) VALUES (?, ?)",
                (subject_code, topic),
            )
        conn.commit()
        return inserted
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Импортировать небольшую учебную подборку из открытого банка ФИПИ в SQLite."
    )
    parser.add_argument(
        "--subjects",
        default="russian,math-basic,math-profile",
        help="Коды предметов через запятую или all для всех 16 предметов. По умолчанию русский и оба уровня математики.",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=10,
        help="Максимум заданий для выборки на предмет за запуск (1–5000); без --confirm-import база не изменяется.",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=2.0,
        help="Пауза между страницами ФИПИ в секундах (минимум 1).",
    )
    parser.add_argument(
        "--answer-keys",
        default=str(ROOT / "data" / "bank" / "fipi_answer_keys.json"),
        help="JSON с проверенными ответами, индексированными по FIPI qid.",
    )
    parser.add_argument(
        "--classification",
        default=str(ROOT / "data" / "bank" / "fipi_classifications_final.json"),
        help="Проверенная классификация qid → номер ЕГЭ и тема; непроверенные записи игнорируются.",
    )
    parser.add_argument(
        "--position-evidence",
        default=None,
        help="Локальный position_evidence_report.json из официальных спецификаций ФИПИ; используется для строгой классификации математических КЭС.",
    )
    parser.add_argument(
        "--oral-classifications",
        default=str(ROOT / "data" / "bank" / "fipi_oral_classifications.json"),
        help="Отдельные подтверждённые классификации устной части иностранных языков.",
    )
    parser.add_argument(
        "--export-review-dir",
        default=None,
        help="Сохранить локальные очереди ручной классификации по предметам (без изменения SQLite).",
    )
    parser.add_argument(
        "--position-quota",
        default=None,
        help="JSON с заранее подтверждённым списком qid для каждой позиции ЕГЭ.",
    )
    parser.add_argument(
        "--db",
        default=str(ROOT / "users.db"),
        help="Путь к SQLite базе.",
    )
    parser.add_argument(
        "--allow-unclassified",
        action="store_true",
        help="Разрешить импорт без проверенного номера/темы. Такие задания останутся вне номерной структуры ЕГЭ.",
    )
    parser.add_argument(
        "--confirm-import",
        action="store_true",
        help="Записать полученные задания в SQLite. Без флага выполняется только предварительный просмотр.",
    )
    parser.add_argument(
        "--metadata-only",
        action="store_true",
        help="Не выводить текст заданий в консоль; подходит для read-only инвентаризации и CI.",
    )
    args = parser.parse_args()

    if not 1 <= args.limit <= 5000:
        parser.error("--limit должен быть от 1 до 5000 на предмет.")
    if args.metadata_only and args.confirm_import:
        parser.error("--metadata-only можно использовать только в режиме предварительного просмотра.")
    if args.position_quota and args.allow_unclassified:
        parser.error("--position-quota нельзя комбинировать с --allow-unclassified.")
    if args.delay < 1:
        parser.error("--delay не может быть меньше 1 секунды.")

    selected = [item.strip() for item in args.subjects.split(",") if item.strip()]
    if selected == ["all"]:
        selected = list(SUBJECTS)
    unknown = [item for item in selected if item not in SUBJECTS]
    if unknown:
        parser.error(f"Неизвестные коды предметов: {', '.join(unknown)}")

    print(
        "Внимание: используйте материалы только в рамках условий ФИПИ. "
        "Коммерческое использование запрещено; не публикуйте выгруженный корпус заданий."
    )
    answer_key_path = Path(args.answer_keys).resolve() if args.answer_keys else None
    answer_keys = _load_answer_keys(answer_key_path)
    classification_path = Path(args.classification).resolve() if args.classification else None
    position_evidence_path = Path(args.position_evidence).resolve() if args.position_evidence else None
    quota_path = Path(args.position_quota).resolve() if args.position_quota else None
    quota_payload = json.loads(quota_path.read_text(encoding="utf-8")) if quota_path and quota_path.exists() else None
    if quota_path and quota_payload is None:
        raise FileNotFoundError(f"Файл квот не найден: {quota_path}")
    oral_classification_path = Path(args.oral_classifications).resolve() if args.oral_classifications else None
    oral_payload = json.loads(oral_classification_path.read_text(encoding="utf-8")) if oral_classification_path and oral_classification_path.exists() else {"subjects": {}}
    oral_subjects = oral_payload.get("subjects", {})
    print(
        f"Загружено проверенных ключей: {len(answer_keys)}. "
        "Краткие ответы проверяются официальным endpoint ФИПИ; локальные ключи применяются только при явном подтверждении."
    )
    print("Развёрнутые ответы и сочинения всегда остаются без автоматической проверки.")

    db_path = Path(args.db).resolve()
    if args.confirm_import:
        _init_db(db_path)

    headers = {
        "User-Agent": "VysshiyBall-EGE-Study/1.0 (educational use)",
        "Accept-Language": "ru-RU,ru;q=0.9",
    }
    total = 0
    with httpx.Client(
        base_url=BASE_URL,
        headers=headers,
        timeout=60,
        follow_redirects=True,
        verify=True,
    ) as client:
        for code in selected:
            name, project = SUBJECTS[code]
            print(f"\n{name}: запрашиваю до {args.limit} заданий…")
            tasks = _fetch_subject(client, project, args.limit, args.delay)
            oral_map = oral_subjects.get(code, {}) if isinstance(oral_subjects, dict) else {}
            if code in ORAL_SUBJECTS and (not isinstance(oral_map, dict) or not oral_map):
                raise RuntimeError(
                    f"Для {code} отсутствует отдельная официальная классификация устной части. "
                    "Импорт остановлен, чтобы не смешать устные и письменные задания."
                )
            oral_qids = set(oral_map) if isinstance(oral_map, dict) else set()
            written_tasks, oral_tasks = split_oral_tasks(tasks, oral_qids)
            print(f"Письменных заданий: {len(written_tasks)}; устная часть вынесена отдельно: {len(oral_tasks)}.")
            classifications = _load_classifications(classification_path, code)
            page_classifications = _auto_classify_official_page_positions(written_tasks, code)
            kes_classifications = _auto_classify_unique_kes_positions(written_tasks, code)
            specification_classifications = _auto_classify_specification_kes_positions(
                written_tasks, code, position_evidence_path
            )
            automatic_classifications = {
                **kes_classifications,
                **specification_classifications,
                **page_classifications,
            }
            for qid, classification in automatic_classifications.items():
                classifications.setdefault(qid, classification)
            if args.export_review_dir:
                review_path = _write_review_queue(
                    Path(args.export_review_dir).resolve(),
                    code,
                    written_tasks,
                    oral_tasks,
                    oral_map,
                    classifications,
                )
                print(f"Очередь классификации сохранена: {review_path}")
                if oral_tasks:
                    oral_path = review_path.with_name(f"{code}_oral_review_queue.json")
                    print(f"Очередь устной части сохранена отдельно: {oral_path}")
            print(
                f"Автоматически классифицировано по явному номеру ФИПИ: "
                f"{len(page_classifications)}; по однозначному коду КЭС: "
                f"{len(kes_classifications)}; по полной спецификации математики: "
                f"{len(specification_classifications)}; всего уникальных автоматических связок: "
                f"{len(automatic_classifications)}."
            )
            import_tasks = written_tasks
            if quota_payload is not None:
                import_tasks = _filter_tasks_by_position_quota(written_tasks, quota_payload, code)
                print(f"По подтверждённой квоте выбрано: {len(import_tasks)}/{len(written_tasks)} письменных заданий.")
            classified_count = sum(1 for task in import_tasks if str(task["qid"]) in classifications)
            print(f"Классифицировано выбранных письменных заданий по номеру ЕГЭ и теме: {classified_count}/{len(import_tasks)}; остальные не будут отнесены к номеру наугад.")
            if args.confirm_import and classified_count < len(import_tasks) and not args.allow_unclassified:
                raise RuntimeError(
                    f"Импорт {code} остановлен: {len(import_tasks) - classified_count} выбранных письменных заданий не имеют проверенной связки qid → номер ЕГЭ → тема. "
                    "Заполните fipi_classifications_final.json либо явно укажите --allow-unclassified."
                )
            if args.confirm_import:
                count = _save_tasks(db_path, code, project, import_tasks, answer_keys, classifications, oral_qids)
                total += count
                print(f"Выбрано письменных: {len(import_tasks)}; новых записано: {count}; повторные обновлены без дублирования.")
            else:
                total += len(import_tasks)
                for task in import_tasks[:3]:
                    if args.metadata_only:
                        print(f"  qid={task['qid']} · GUID={task['guid']} · KES={len(task.get('kes') or [])} · parser_position={task.get('parser_detected_exam_number')}")
                    else:
                        print(f"  qid={task['qid']} · GUID={task['guid']} · {task['question'][:120]}")
                print(f"Предварительно найдено письменных: {len(import_tasks)}. Для записи добавьте --confirm-import.")

    if args.confirm_import:
        print(f"\nИмпорт завершён. Новых карточек: {total}. База: {db_path}")
    else:
        print(f"\nПредварительный просмотр завершён. Всего найдено: {total}; база не изменялась.")


if __name__ == "__main__":
    main()
