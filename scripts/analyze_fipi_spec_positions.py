"""Create an evidence-only position index from extracted FIPI specification PDFs.

This tool does not classify open-bank qids. It records explicit mentions of
numbered exam tasks with their document/page context for later safe matching.
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from urllib.parse import urlparse
from collections import defaultdict

POSITION_PATTERNS = (
    re.compile(r"\b(?:задани(?:е|я|ю|ем|и)\s*(?:№\s*)|номер\s+задани[яе]\s*(?:№\s*)?)(\d{1,2})\b", re.IGNORECASE),
    re.compile(r"\bпозици[яиюи]\s+(?:в\s+КИМ\s*)?(\d{1,2})\b", re.IGNORECASE),
)


def find_position_evidence(text: str) -> list[dict]:
    found = []
    for pattern in POSITION_PATTERNS:
        for match in pattern.finditer(text):
            number = int(match.group(1))
            if not 1 <= number <= 60:
                continue
            start = max(0, match.start() - 180)
            end = min(len(text), match.end() + 260)
            found.append({
                "exam_number": number,
                "matched_phrase": match.group(0),
                "context": text[start:end].strip(),
                "offset": match.start(),
            })
    unique = {}
    for item in found:
        key = (item["exam_number"], item["offset"])
        unique[key] = item
    return sorted(unique.values(), key=lambda item: item["offset"])


def parse_math_exam_plan(pages: list[dict]) -> list[dict]:
    """Parse official math specification tables into position-level metadata."""
    start_pattern = re.compile(r"^\s*(\d{1,2})\s+([А-Яа-яЁёA-Za-z].+)$")
    code = r"\d+(?:\.\d+){0,2}"
    code_list = rf"{code}(?:\s*,\s*{code})*"
    metadata_pattern = re.compile(
        rf"(?m)({code_list})\s+({code_list}(?:\s*[–-]\s*{code})?)\s+"
        r"([БПВ])\s+(\d+)\s+(–|\d+)(?:\s+(–|\d+))?\s*$"
    )
    rows = []
    for page in pages:
        lines = str(page.get("text") or "").splitlines()
        starts = []
        for index, line in enumerate(lines):
            match = start_pattern.match(line)
            if match and 1 <= int(match.group(1)) <= 60:
                starts.append((index, int(match.group(1))))
        for row_index, (start, number) in enumerate(starts):
            end = starts[row_index + 1][0] if row_index + 1 < len(starts) else len(lines)
            block = "\n".join(lines[start:end])
            matches = list(metadata_pattern.finditer(block))
            if not matches:
                continue
            match = matches[-1]
            requirement_codes = [value.strip() for value in match.group(1).split(",")]
            raw_content_codes = re.sub(r"\s+", "", match.group(2))
            range_match = re.fullmatch(r"(.+?)[–-](.+)", raw_content_codes)
            if range_match:
                first, last = range_match.groups()
                first_parts = first.split(".")
                last_parts = last.split(".")
                if len(first_parts) == len(last_parts) and first_parts[:-1] == last_parts[:-1]:
                    start_value, end_value = int(first_parts[-1]), int(last_parts[-1])
                    if 0 <= end_value - start_value <= 50:
                        prefix = ".".join(first_parts[:-1])
                        content_codes = [
                            f"{prefix}.{value}" if prefix else str(value)
                            for value in range(start_value, end_value + 1)
                        ]
                    else:
                        content_codes = [raw_content_codes]
                else:
                    content_codes = [raw_content_codes]
            else:
                content_codes = [value.strip() for value in raw_content_codes.split(",")]
            rows.append({
                "exam_number": number,
                "requirement_codes": requirement_codes,
                "content_codes": content_codes,
                "difficulty": match.group(3),
                "max_score": int(match.group(4)),
                "time_basic_minutes": match.group(5),
                "time_profile_minutes": match.group(6),
                "source_page": page.get("page"),
            })
    return sorted(rows, key=lambda item: item["exam_number"])




def parse_physics_exam_plan(pages: list[dict]) -> list[dict]:
    """Parse the 2027 physics appendix, preserving all 26 official positions."""
    row_start = re.compile(r"^\s*(\d{1,2})\s+([А-ЯЁA-Z].*)$")
    code = r"\d+(?:\.\d+){0,3}"
    code_item = rf"{code}(?:\s*[–-]\s*{code})?"
    code_list = rf"{code_item}(?:\s*,\s*{code_item})*"
    metadata_pattern = re.compile(
        rf"(?P<requirements>{code_list})\s+(?P<content>{code_list})\s+"
        r"(?P<difficulty>[БПВ])\s+(?P<score>\d+)\s*$",
        re.IGNORECASE | re.MULTILINE,
    )
    flattened = []
    for page in pages:
        page_text = str(page.get("text") or "").replace("\\n", "\n").replace("\\r", "\n")
        flattened.extend((page.get("page"), line.strip()) for line in page_text.splitlines())

    starts = []
    for index, (_, line) in enumerate(flattened):
        match = row_start.match(line)
        if match and 1 <= int(match.group(1)) <= 26:
            starts.append((index, int(match.group(1)), match.group(2)))

    rows = []
    for row_index, (start, number, first_title_line) in enumerate(starts):
        end = starts[row_index + 1][0] if row_index + 1 < len(starts) else len(flattened)
        block_lines = [line for _, line in flattened[start:end] if line]
        if not block_lines:
            continue
        block_lines[0] = first_title_line
        block = "\n".join(block_lines)
        match = metadata_pattern.search(block)
        if not match:
            continue
        title = block[:match.start()]
        title = re.sub(r"(?<=[А-Яа-яЁё])[-–]\s*\n\s*(?=[А-Яа-яЁё])", "", title)
        title = re.sub(r"\s+", " ", title).strip(" \t\n–-")
        if not title:
            continue

        def expand_codes(raw: str) -> list[str]:
            values = []
            for item in re.split(r"\s*,\s*", raw.strip()):
                item = re.sub(r"\s+", "", item)
                range_match = re.fullmatch(r"(.+?)[–-](.+)", item)
                if range_match:
                    first, last = range_match.groups()
                    first_parts, last_parts = first.split("."), last.split(".")
                    if len(first_parts) == len(last_parts) and first_parts[:-1] == last_parts[:-1]:
                        low, high = int(first_parts[-1]), int(last_parts[-1])
                        if 0 <= high - low <= 50:
                            prefix = ".".join(first_parts[:-1])
                            values.extend(
                                f"{prefix}.{value}" if prefix else str(value)
                                for value in range(low, high + 1)
                            )
                            continue
                values.append(item)
            return values

        answer_type = (
            "extended" if number >= 21
            else "multiple_choice" if number in {5, 9, 14, 18}
            else "short"
        )
        rows.append({
            "exam_number": number,
            "title": title,
            "requirement_codes": expand_codes(match.group("requirements")),
            "content_codes": expand_codes(match.group("content")),
            "difficulty": match.group("difficulty").upper(),
            "max_score": int(match.group("score")),
            "part": 1 if number <= 20 else 2,
            "answer_type": answer_type,
            "source_page": next((page_no for page_no, _ in flattened[start:end] if page_no is not None), None),
        })
    return sorted(rows, key=lambda item: item["exam_number"])


def validate_physics_exam_plan(rows: list[dict]) -> dict:
    numbers = [item["exam_number"] for item in rows]
    expected = list(range(1, 27))
    return {
        "expected_positions": 26,
        "positions_found": len(rows),
        "numbers_complete": numbers == expected,
        "missing_numbers": [number for number in expected if number not in numbers],
        "duplicate_numbers": sorted({number for number in numbers if numbers.count(number) > 1}),
        "short_answer_positions": sum(item.get("answer_type") != "extended" for item in rows),
        "extended_answer_positions": sum(item.get("answer_type") == "extended" for item in rows),
        "direct_qid_mapping": False,
    }



def parse_chemistry_exam_plan(pages: list[dict]) -> list[dict]:
    """Parse the 2027 chemistry appendix into 34 numbered task positions."""
    code = r"\d+(?:\.\d+){0,3}"
    code_item = rf"{code}(?:\s*[–-]\s*{code})?"
    code_list = rf"{code_item}(?:\s*,\s*{code_item})*"
    metadata_pattern = re.compile(
        rf"(?P<content>{code_list})\s+(?P<requirements>{code_list})\s+"
        r"(?P<difficulty>[БПВ])\s+(?P<score>\d+)\s+"
        r"(?P<time>\d+\s*[–-]\s*\d+)\s*$",
        re.IGNORECASE | re.MULTILINE,
    )
    row_start = re.compile(r"^\s*(\d{1,2})\s+([А-ЯЁA-Z].*)$")
    # A wrapped metadata row such as "14 В 3 12–15" begins with a number,
    # but is not a new task title. Exclude it from task-boundary detection.
    metadata_continuation = re.compile(
        r"^\s*\d+\s+[БПВ]\s+\d+\s+\d+\s*[–-]\s*\d+\s*$",
        re.IGNORECASE,
    )
    flattened = []
    for page in pages:
        page_text = str(page.get("text") or "")
        page_text = re.sub(r"\\+\r?\n", "\n", page_text).replace("\\r\\n", "\n").replace("\\n", "\n").replace("\\r", "\n")
        flattened.extend((page.get("page"), line.strip()) for line in page_text.splitlines())

    starts = []
    for index, (_, line) in enumerate(flattened):
        match = row_start.match(line)
        if match and not metadata_continuation.match(line) and 1 <= int(match.group(1)) <= 34:
            starts.append((index, int(match.group(1)), match.group(2)))

    def expand_codes(raw: str) -> list[str]:
        values = []
        for item in re.split(r"\s*,\s*", raw.strip()):
            item = re.sub(r"\s+", "", item)
            range_match = re.fullmatch(r"(.+?)[–-](.+)", item)
            if range_match:
                first, last = range_match.groups()
                first_parts, last_parts = first.split("."), last.split(".")
                if len(first_parts) == len(last_parts) and first_parts[:-1] == last_parts[:-1]:
                    low, high = int(first_parts[-1]), int(last_parts[-1])
                    if 0 <= high - low <= 50:
                        prefix = ".".join(first_parts[:-1])
                        values.extend(
                            f"{prefix}.{value}" if prefix else str(value)
                            for value in range(low, high + 1)
                        )
                        continue
            values.append(item)
        return values

    rows = []
    for row_index, (start, number, first_title_line) in enumerate(starts):
        end = starts[row_index + 1][0] if row_index + 1 < len(starts) else len(flattened)
        block_lines = [line for _, line in flattened[start:end] if line]
        if not block_lines:
            continue
        block_lines[0] = first_title_line
        block = "\n".join(block_lines)
        match = metadata_pattern.search(block)
        if not match:
            continue
        title = block[:match.start()]
        title = re.sub(r"(?<=[А-Яа-яЁё])[-–]\s*\n\s*(?=[А-Яа-яЁё])", "", title)
        title = re.sub(r"\s+", " ", title).strip(" \t\n–-")
        if not title:
            continue
        rows.append({
            "exam_number": number,
            "title": title,
            "content_codes": expand_codes(match.group("content")),
            "requirement_codes": expand_codes(match.group("requirements")),
            "difficulty": match.group("difficulty").upper(),
            "max_score": int(match.group("score")),
            "time_minutes": re.sub(r"\s+", "", match.group("time")),
            "part": 1 if number <= 28 else 2,
            "answer_type": "extended" if number >= 29 else "short",
            "source_page": next((page_no for page_no, _ in flattened[start:end] if page_no is not None), None),
        })
    return sorted(rows, key=lambda item: item["exam_number"])


def parse_biology_exam_plan(pages: list[dict]) -> list[dict]:
    """Parse the 2027 biology appendix into 28 official task positions."""
    code = r"\d+(?:\.\d+){0,3}"
    code_item = rf"{code}(?:\s*[–-]\s*{code})?"
    code_list = rf"{code_item}(?:\s*,\s*{code_item})*"
    metadata_pattern = re.compile(
        rf"(?P<content>{code_list})\s+(?P<requirements>{code_list})\s+"
        r"(?P<difficulty>[БПВ])[ \t]+(?P<score>\d+)[ \t]*$",
        re.MULTILINE,
    )
    row_start = re.compile(r"^\s*(\d{1,2})\s+([А-ЯЁA-Z].*)$")
    flattened = []
    for page in pages:
        page_text = str(page.get("text") or "")
        page_text = re.sub(r"\\+\r?\n", "\n", page_text)
        page_text = page_text.replace("\\r\\n", "\n").replace("\\n", "\n").replace("\\r", "\n")
        flattened.extend((page.get("page"), line.strip()) for line in page_text.splitlines())

    # PDF text extraction places the last three metadata columns on a
    # separate line, e.g. "7 Б 1". Such a line starts with a number and
    # uppercase Cyrillic letter, so it otherwise looks exactly like a task
    # title to row_start and truncates the preceding task block.
    metadata_continuation = re.compile(r"^\\s*\\d+\\s+[БПВ]\\s+\\d+\\s*$")
    starts = []
    for index, (_, line) in enumerate(flattened):
        match = row_start.match(line)
        if (
            match
            and not metadata_continuation.match(line)
            and 1 <= int(match.group(1)) <= 28
        ):
            starts.append((index, int(match.group(1)), match.group(2)))

    def expand_codes(raw: str) -> list[str]:
        values = []
        for item in re.split(r"\s*,\s*", raw.strip()):
            item = re.sub(r"\s+", "", item)
            range_match = re.fullmatch(r"(.+?)[–-](.+)", item)
            if range_match:
                first, last = range_match.groups()
                first_parts, last_parts = first.split("."), last.split(".")
                if len(first_parts) == len(last_parts) and first_parts[:-1] == last_parts[:-1]:
                    low, high = int(first_parts[-1]), int(last_parts[-1])
                    if 0 <= high - low <= 50:
                        prefix = ".".join(first_parts[:-1])
                        values.extend(
                            f"{prefix}.{value}" if prefix else str(value)
                            for value in range(low, high + 1)
                        )
                        continue
            values.append(item)
        return values

    rows = []
    for row_index, (start, number, first_title_line) in enumerate(starts):
        end = starts[row_index + 1][0] if row_index + 1 < len(starts) else len(flattened)
        block_lines = [line for _, line in flattened[start:end] if line]
        if not block_lines:
            continue
        block_lines[0] = first_title_line
        block = "\n".join(block_lines)
        match = metadata_pattern.search(block)
        if not match:
            continue
        title = block[:match.start()]
        title = re.sub(r"(?<=[А-Яа-яЁё])[-–]\s*\n\s*(?=[А-Яа-яЁё])", "", title)
        title = re.sub(r"\s+", " ", title).strip(" \t\n–-")
        if not title:
            continue
        rows.append({
            "exam_number": number,
            "title": title,
            "content_codes": expand_codes(match.group("content")),
            "requirement_codes": expand_codes(match.group("requirements")),
            "difficulty": match.group("difficulty").upper(),
            "max_score": int(match.group("score")),
            "part": 1 if number <= 21 else 2,
            "answer_type": "extended" if number >= 22 else "short",
            "source_page": next((page_no for page_no, _ in flattened[start:end] if page_no is not None), None),
        })
    return sorted(rows, key=lambda item: item["exam_number"])


def validate_biology_exam_plan(rows: list[dict]) -> dict:
    numbers = [item["exam_number"] for item in rows]
    expected = list(range(1, 29))
    return {
        "expected_positions": 28,
        "positions_found": len(rows),
        "numbers_complete": numbers == expected,
        "missing_numbers": [number for number in expected if number not in numbers],
        "duplicate_numbers": sorted({number for number in numbers if numbers.count(number) > 1}),
        "short_answer_positions": sum(item.get("answer_type") == "short" for item in rows),
        "extended_answer_positions": sum(item.get("answer_type") == "extended" for item in rows),
        "difficulty_counts": {
            level: sum(item.get("difficulty") == level for item in rows)
            for level in ("Б", "П", "В")
        },
        "max_score_total": sum(item.get("max_score", 0) for item in rows),
        "duration_minutes": 235,
        "direct_qid_mapping": False,
    }

def parse_informatics_exam_plan(pages: list[dict]) -> list[dict]:
    """Parse the 2027 informatics appendix into 27 official task positions."""
    code = r"\d+(?:\.\d+){0,3}"
    code_list = rf"{code}(?:\s*,\s*{code})*"
    metadata_pattern = re.compile(
        rf"(?P<content>{code_list})\s+(?P<requirements>{code_list})\s+"
        r"(?P<difficulty>[БПВ])\s+(?P<software>да|нет)\s+"
        r"(?P<score>\d+)\s+(?P<time>\d+)\s*$",
        re.IGNORECASE | re.MULTILINE,
    )
    row_start = re.compile(r"^\s*(\d{1,2})\s+([А-ЯЁA-Z].*)$")
    flattened = []
    for page in pages:
        page_text = str(page.get("text") or "")
        page_text = re.sub(r"\\+\r?\n", "\n", page_text)
        page_text = page_text.replace("\\r\\n", "\n").replace("\\n", "\n").replace("\\r", "\n")
        flattened.extend((page.get("page"), line.strip()) for line in page_text.splitlines())

    starts = []
    for index, (_, line) in enumerate(flattened):
        match = row_start.match(line)
        if match and 1 <= int(match.group(1)) <= 27:
            starts.append((index, int(match.group(1)), match.group(2)))

    def split_codes(raw: str) -> list[str]:
        return [value.strip() for value in re.split(r"\s*,\s*", raw.strip())]

    rows = []
    for row_index, (start, number, first_title_line) in enumerate(starts):
        end = starts[row_index + 1][0] if row_index + 1 < len(starts) else len(flattened)
        block_lines = [line for _, line in flattened[start:end] if line]
        if not block_lines:
            continue
        block_lines[0] = first_title_line
        block = "\n".join(block_lines)
        match = metadata_pattern.search(block)
        if not match:
            continue
        title = block[:match.start()]
        title = re.sub(r"(?<=[А-Яа-яЁё])[-–]\s*\n\s*(?=[А-Яа-яЁё])", "", title)
        title = re.sub(r"\s+", " ", title).strip(" \t\n–-")
        if not title:
            continue
        rows.append({
            "exam_number": number,
            "title": title,
            "content_codes": split_codes(match.group("content")),
            "requirement_codes": split_codes(match.group("requirements")),
            "difficulty": match.group("difficulty").upper(),
            "requires_specialized_software": match.group("software").casefold() == "да",
            "max_score": int(match.group("score")),
            "time_minutes": int(match.group("time")),
            "part": 1,
            "answer_type": "short",
            "source_page": next((page_no for page_no, _ in flattened[start:end] if page_no is not None), None),
        })
    return sorted(rows, key=lambda item: item["exam_number"])


def validate_informatics_exam_plan(rows: list[dict]) -> dict:
    numbers = [item["exam_number"] for item in rows]
    expected = list(range(1, 28))
    return {
        "expected_positions": 27,
        "positions_found": len(rows),
        "numbers_complete": numbers == expected,
        "missing_numbers": [number for number in expected if number not in numbers],
        "duplicate_numbers": sorted({number for number in numbers if numbers.count(number) > 1}),
        "difficulty_counts": {
            level: sum(item.get("difficulty") == level for item in rows)
            for level in ("Б", "П", "В")
        },
        "max_score_total": sum(item.get("max_score", 0) for item in rows),
        "time_total_minutes": sum(item.get("time_minutes", 0) for item in rows),
        "specialized_software_positions": [
            item["exam_number"] for item in rows if item.get("requires_specialized_software")
        ],
        "direct_qid_mapping": False,
    }


def validate_chemistry_exam_plan(rows: list[dict]) -> dict:
    numbers = [item["exam_number"] for item in rows]
    expected = list(range(1, 35))
    return {
        "expected_positions": 34,
        "positions_found": len(rows),
        "numbers_complete": numbers == expected,
        "missing_numbers": [number for number in expected if number not in numbers],
        "duplicate_numbers": sorted({number for number in numbers if numbers.count(number) > 1}),
        "short_answer_positions": sum(item.get("answer_type") == "short" for item in rows),
        "extended_answer_positions": sum(item.get("answer_type") == "extended" for item in rows),
        "direct_qid_mapping": False,
    }


def parse_russian_exam_plan(pages: list[dict]) -> list[dict]:
    """Parse the Russian specification's appendix table into official task rows."""
    code = r"\d+(?:\.\d+){0,3}"
    code_item = rf"{code}(?:\s*[–-]\s*{code})?"
    code_list = rf"{code_item}(?:\s*,\s*{code_item})*"
    # Metadata groups can wrap across PDF-extracted lines. The parser
    # searches only inside each numbered task block, so whitespace may safely
    # cross lines without consuming the next task's number or title.
    metadata_pattern = re.compile(
        rf"(?P<kes>{code_list})\s+(?P<requirements>{code_list})\s+"
        r"(?P<difficulty>[БПВ])[ \t]+(?P<score>\d+)[ \t]*$",
        re.IGNORECASE | re.MULTILINE,
    )
    row_start = re.compile(r"^\s*(\d{1,2})\s+([А-ЯЁA-Z].*)$", re.IGNORECASE)
    flattened = []
    for page in pages:
        page_text = str(page.get("text") or "")
        # Accept escaped newline sequences as well as real PDF-extracted line breaks.
        page_text = page_text.replace("\\r\\n", "\n").replace("\\n", "\n").replace("\\r", "\n")
        for line in page_text.splitlines():
            flattened.append((page.get("page"), line.strip()))
    starts = []
    for index, (_, line) in enumerate(flattened):
        match = row_start.match(line)
        if match and 1 <= int(match.group(1)) <= 27:
            starts.append((index, int(match.group(1)), match.group(2)))
    rows = []
    for row_index, (start, number, first_title_line) in enumerate(starts):
        end = starts[row_index + 1][0] if row_index + 1 < len(starts) else len(flattened)
        block_lines = [line for _, line in flattened[start:end] if line]
        if not block_lines:
            continue
        block_lines[0] = first_title_line
        block = "\n".join(block_lines)
        match = metadata_pattern.search(block)
        if not match:
            continue
        title = block[:match.start()]
        # Join words split by PDF line wrapping (e.g. "отноше-\\nния"),
        # while preserving genuine hyphens inside words and phrases.
        title = re.sub(r"(?<=[А-Яа-яЁё])[-–]\s*\n\s*(?=[А-Яа-яЁё])", "", title)
        title = re.sub(r"\s+", " ", title).strip(" \t\n–-")
        if not title:
            continue
        rows.append({
            "exam_number": number,
            "title": title,
            "content_codes": [value.strip() for value in re.split(r"\s*,\s*", match.group("kes"))],
            "requirement_codes": [value.strip() for value in re.split(r"\s*,\s*", match.group("requirements"))],
            "difficulty": match.group("difficulty").upper(),
            "max_score": int(match.group("score")),
            "answer_type": "extended" if number == 27 else "short",
            "source_page": flattened[start][0],
        })
    return sorted(rows, key=lambda item: item["exam_number"])


def validate_russian_exam_plan(rows: list[dict]) -> dict:
    numbers = [item["exam_number"] for item in rows]
    expected = list(range(1, 28))
    return {
        "expected_positions": 27,
        "positions_found": len(rows),
        "numbers_complete": numbers == expected,
        "missing_numbers": [number for number in expected if number not in numbers],
        "duplicate_numbers": sorted({number for number in numbers if numbers.count(number) > 1}),
        "direct_qid_mapping": False,
    }


def _is_specification_file(file_name: str) -> bool:
    """Recognize Russian and English specification filenames."""
    name = Path(file_name).name.casefold()
    return any(marker in name for marker in ("спец", "specification", "spec"))


def _math_specification_subject(file_name: str) -> str | None:
    """Identify the math level stated explicitly in the official PDF filename."""
    name = Path(file_name).name.casefold()
    if any(marker in name for marker in ("базов", "basic")):
        return "math-basic"
    if any(marker in name for marker in ("профиль", "profile")):
        return "math-profile"
    return None


def parse_literature_task_groups(pages: list[dict]) -> list[dict]:
    """Extract official literature task groups, even when PDF text spans pages."""
    groups = []
    rules = (
        {
            "required": ("первый комплекс заданий (1–5)", "задания 1–3"),
            "positions": [1, 2, 3],
            "genre": "prose_drama",
            "response": "short",
        },
        {
            "required": ("задания 4.1/4.2", "и 5 требуют развёрнутого ответа"),
            "positions": [4, 5],
            "genre": "prose_drama",
            "response": "extended",
        },
        {
            "required": ("второй комплекс заданий (6–10)", "задания 6–8"),
            "positions": [6, 7, 8],
            "genre": "poetry",
            "response": "short",
        },
        {
            "required": ("задания 9.1/9.2", "и 10 требуют развёрнутого ответа"),
            "positions": [9, 10],
            "genre": "poetry",
            "response": "extended",
        },
        {
            "required": ("11.1–11.5", "сочинения"),
            "positions": [11],
            "genre": "essay",
            "response": "extended_essay",
        },
    )
    normalized_pages = [
        {
            "page": page.get("page"),
            "text": re.sub(r"\s+", " ", str(page.get("text") or "").casefold().replace("ё", "е")),
        }
        for page in pages
    ]
    full_text = " ".join(item["text"] for item in normalized_pages)
    for rule in rules:
        required = tuple(term.casefold().replace("ё", "е") for term in rule["required"])
        if all(term in full_text for term in required):
            source_pages = sorted({
                item["page"]
                for term in required
                for item in normalized_pages
                if term in item["text"] and item["page"] is not None
            })
            groups.append({
                "positions": rule["positions"],
                "genre": rule["genre"],
                "response": rule["response"],
                "source_page": source_pages[0] if len(source_pages) == 1 else None,
                "source_pages": source_pages,
                "direct_qid_mapping": False,
            })
    return groups


def validate_literature_task_groups(groups: list[dict]) -> dict:
    numbers = sorted(
        number
        for group in groups
        for number in group.get("positions", [])
    )
    expected = list(range(1, 12))
    return {
        "expected_positions": 11,
        "positions_found": len(numbers),
        "numbers_complete": numbers == expected,
        "missing_numbers": [number for number in expected if number not in numbers],
        "duplicate_numbers": sorted({number for number in numbers if numbers.count(number) > 1}),
        "direct_qid_mapping": False,
    }


def validate_math_exam_plan(file_name: str, rows: list[dict]) -> dict:
    name = file_name.casefold()
    expected_count = 21 if any(marker in name for marker in ("базов", "basic")) else 19 if any(marker in name for marker in ("профиль", "profile")) else None
    numbers = [item["exam_number"] for item in rows]
    expected = list(range(1, expected_count + 1)) if expected_count else []
    return {
        "expected_positions": expected_count,
        "positions_found": len(rows),
        "numbers_complete": bool(expected_count) and numbers == expected,
        "missing_numbers": [number for number in expected if number not in numbers],
        "duplicate_numbers": sorted({number for number in numbers if numbers.count(number) > 1}),
        "direct_qid_mapping": False,
    }



def validate_exam_structure_catalog(structure: dict) -> dict:
    """Validate catalog numbering shape without claiming official semantic correctness."""
    subjects = structure.get("subjects", {})
    results = {}
    for subject, payload in sorted(subjects.items()):
        groups = payload.get("exam_numbers", []) if isinstance(payload, dict) else []
        numbers = [
            group.get("exam_number")
            for group in groups
            if isinstance(group, dict)
            and isinstance(group.get("exam_number"), int)
            and not isinstance(group.get("exam_number"), bool)
        ]
        duplicates = sorted({number for number in numbers if numbers.count(number) > 1})
        expected = list(range(1, max(numbers, default=0) + 1))
        results[subject] = {
            "positions_count": len(groups),
            "valid_number_entries": len(numbers),
            "missing_numbers": sorted(set(expected) - set(numbers)),
            "duplicate_numbers": duplicates,
            "out_of_range_numbers": sorted(number for number in numbers if number < 1 or number > 60),
            "numbering_contiguous_from_one": bool(numbers) and sorted(numbers) == expected and not duplicates,
            "semantic_source_verified": False,
        }
    return {
        "exam_year": structure.get("exam_year"),
        "subjects_total": len(subjects),
        "subjects": results,
        "warning": "This validates numbering shape only; it does not verify titles or topic mappings against the official PDF.",
    }


def summarize_subject_evidence(documents: list[dict], structure: dict) -> dict:
    """Summarize document coverage without treating mentions as task-bank matches."""
    expected_subjects = set(structure.get("subjects", {}))
    by_subject: dict[str, list[dict]] = defaultdict(list)
    for document in documents:
        by_subject[str(document.get("subject") or "")].append(document)

    summaries = {}
    for subject in sorted(expected_subjects | set(by_subject)):
        subject_docs = by_subject.get(subject, [])
        specs = [
            item for item in subject_docs
            if _is_specification_file(str(item.get("file") or ""))
        ]
        text_specs = [
            item for item in specs
            if item.get("status") == "ok" and int(item.get("pages_with_text") or 0) > 0
        ]
        valid_sources = [
            item for item in specs
            if urlparse(str(item.get("archive_url") or "")).scheme == "https"
            and urlparse(str(item.get("archive_url") or "")).hostname == "doc.fipi.ru"
            and re.fullmatch(r"[a-f0-9]{64}", str(item.get("archive_sha256") or "")) is not None
            and re.fullmatch(r"[a-f0-9]{64}", str(item.get("pdf_sha256") or "")) is not None
        ]
        if not subject_docs:
            status = "no_documents"
        elif not specs:
            status = "specification_not_found"
        elif not text_specs:
            status = "specification_text_unavailable"
        elif len(specs) != 1:
            status = "multiple_specification_candidates"
        elif len(valid_sources) != 1:
            status = "source_provenance_incomplete"
        elif subject in {"math-basic", "math-profile"}:
            validation = specs[0].get("exam_plan_validation") or {}
            status = (
                "complete_position_evidence"
                if validation.get("numbers_complete") is True
                and not validation.get("duplicate_numbers")
                and not validation.get("missing_numbers")
                else "position_plan_incomplete"
            )
        elif subject in {"russian", "physics", "chemistry", "informatics", "biology"}:
            validation = specs[0].get("exam_plan_validation")
            if not validation:
                status = "text_extracted_needs_subject_parser"
            else:
                status = (
                    "complete_position_evidence"
                    if validation.get("numbers_complete") is True
                    and not validation.get("duplicate_numbers")
                    and not validation.get("missing_numbers")
                    else "position_plan_incomplete"
                )
        elif subject == "literature":
            validation = specs[0].get("literature_groups_validation") or {}
            status = (
                "complete_group_evidence"
                if validation.get("numbers_complete") is True
                and not validation.get("duplicate_numbers")
                and not validation.get("missing_numbers")
                else "group_evidence_incomplete"
            )
        else:
            status = "text_extracted_needs_subject_parser"
        expected_numbers = sorted({
            int(group["exam_number"])
            for group in structure.get("subjects", {}).get(subject, {}).get("exam_numbers", [])
            if isinstance(group, dict) and str(group.get("exam_number", "")).isdigit()
        })
        # Only mentions found in specification PDFs count toward specification coverage.
        # Other FIPI documents may repeat exam numbers without being the specification.
        evidenced_numbers = sorted({
            int(position["exam_number"])
            for document in specs
            for position in document.get("positions", [])
            if (
                isinstance(position, dict)
                and isinstance(position.get("exam_number"), int)
                and not isinstance(position.get("exam_number"), bool)
            )
        })
        expected_set = set(expected_numbers)
        evidenced_set = set(evidenced_numbers)
        summaries[subject] = {
            "documents_total": len(subject_docs),
            "specification_candidates": len(specs),
            "specifications_with_text": len(text_specs),
            "specifications_with_verified_provenance": len(valid_sources),
            "expected_exam_numbers": expected_numbers,
            "exam_numbers_with_explicit_mentions": evidenced_numbers,
            "exam_numbers_without_explicit_mentions": sorted(expected_set - evidenced_set),
            "mentions_outside_official_catalog": sorted(evidenced_set - expected_set),
            "explicit_mention_coverage": (
                len(expected_set & evidenced_set) / len(expected_set)
                if expected_set else None
            ),
            "status": status,
            "automatic_qid_mapping": False,
        }

    return {
        "subjects_total": len(expected_subjects),
        "subjects_with_documents": sum(bool(by_subject.get(subject)) for subject in expected_subjects),
        "subjects_missing_documents": sorted(subject for subject in expected_subjects if not by_subject.get(subject)),
        "subjects": summaries,
    }


def build_report(text_report: dict, structure: dict) -> dict:
    documents = []
    for document in text_report.get("documents", []):
        subject = document.get("subject", "")
        pages = []
        by_number = defaultdict(list)
        for page in document.get("pages", []):
            evidence = find_position_evidence(page.get("text", ""))
            for item in evidence:
                by_number[item["exam_number"]].append({
                    "page": page.get("page"),
                    "matched_phrase": item["matched_phrase"],
                    "context": item["context"],
                })
        catalog_subject = subject
        catalog = structure.get("subjects", {}).get(catalog_subject, {}).get("exam_numbers", [])
        allowed = {
            int(group["exam_number"]): group
            for group in catalog
            if isinstance(group, dict) and str(group.get("exam_number", "")).isdigit()
        }
        for number, matches in sorted(by_number.items()):
            group = allowed.get(number)
            pages.append({
                "exam_number": number,
                "official_catalog_match": bool(group),
                "official_title": group.get("title") if group else None,
                "evidence_count": len(matches),
                "evidence": matches,
                "status": "evidence_found_needs_qid_match" if group else "number_not_in_catalog",
            })
        file_name = str(document.get("file") or "")
        if subject in {"math-basic", "math-profile"} and _is_specification_file(file_name):
            filename_subject = _math_specification_subject(file_name)
            # The official math archive is shared by both catalog subjects.
            # Keep each level's specification only under its explicit filename level.
            if filename_subject and filename_subject != subject:
                continue
        exam_plan = parse_math_exam_plan(document.get("pages", [])) if subject in {"math-basic", "math-profile"} and _is_specification_file(file_name) else []
        if subject == "russian" and _is_specification_file(file_name):
            exam_plan = parse_russian_exam_plan(document.get("pages", []))
        if subject == "physics" and _is_specification_file(file_name):
            exam_plan = parse_physics_exam_plan(document.get("pages", []))
        if subject == "chemistry" and _is_specification_file(file_name):
            exam_plan = parse_chemistry_exam_plan(document.get("pages", []))
        if subject == "informatics" and _is_specification_file(file_name):
            exam_plan = parse_informatics_exam_plan(document.get("pages", []))
        if subject == "biology" and _is_specification_file(file_name):
            exam_plan = parse_biology_exam_plan(document.get("pages", []))
        exam_plan_validation = (
            validate_math_exam_plan(file_name, exam_plan)
            if subject in {"math-basic", "math-profile"} and exam_plan
            else validate_russian_exam_plan(exam_plan)
            if subject == "russian" and exam_plan
            else validate_physics_exam_plan(exam_plan)
            if subject == "physics" and exam_plan
            else validate_chemistry_exam_plan(exam_plan)
            if subject == "chemistry" and exam_plan
            else validate_informatics_exam_plan(exam_plan)
            if subject == "informatics" and exam_plan
            else validate_biology_exam_plan(exam_plan)
            if subject == "biology" and exam_plan
            else None
        )
        literature_groups = parse_literature_task_groups(document.get("pages", [])) if subject == "literature" and _is_specification_file(file_name) else []
        documents.append({
            "subject": subject,
            "file": file_name,
            "archive_url": document.get("archive_url"),
            "archive_sha256": document.get("archive_sha256"),
            "archive_member": document.get("archive_member"),
            "pdf_sha256": document.get("pdf_sha256"),
            "pages_total": document.get("pages_total"),
            "pages_with_text": document.get("pages_with_text"),
            "status": document.get("status"),
            "positions": pages,
            "positions_found": len(pages),
            "official_exam_plan": exam_plan,
            "exam_plan_validation": exam_plan_validation,
            "literature_task_groups": literature_groups,
            "literature_groups_validation": validate_literature_task_groups(literature_groups) if literature_groups else None,
        })
    return {
        "schema_version": 1,
        "exam_year": text_report.get("exam_year"),
        "purpose": "evidence_only_no_open_bank_qid_classification",
        "automatic_qid_mapping": False,
        "documents": documents,
        "coverage": summarize_subject_evidence(documents, structure),
        "catalog_validation": validate_exam_structure_catalog(structure),
        "warning": "Position mentions are evidence only. They are not sufficient to assign a task-bank qid without a verified link.",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Собрать доказательства номеров заданий из спецификаций ФИПИ.")
    parser.add_argument("--input", type=Path, default=Path(__import__("tempfile").gettempdir()) / "vishy-ball-fipi-2027")
    parser.add_argument("--structure", type=Path, default=Path(__file__).resolve().parents[1] / "data/bank/exam_structure_2027.json")
    args = parser.parse_args()
    text_path = args.input / "specification_text_report.json"
    if not text_path.is_file():
        parser.error(f"Не найден файл {text_path}; сначала выполните extract_fipi_spec_text.py")
    report = build_report(
        json.loads(text_path.read_text(encoding="utf-8")),
        json.loads(args.structure.read_text(encoding="utf-8")),
    )
    output_path = args.input / "position_evidence_report.json"
    output_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Документов: {len(report['documents'])}")
    print(f"Упоминаний позиций: {sum(item['positions_found'] for item in report['documents'])}")
    coverage = report["coverage"]
    print(
        f"Предметов с документами: {coverage['subjects_with_documents']}/"
        f"{coverage['subjects_total']}"
    )
    for subject, summary in coverage["subjects"].items():
        print(f"  {subject}: {summary['status']}")
    print(f"Отчёт: {output_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
