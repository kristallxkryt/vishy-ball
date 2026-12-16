import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STRUCTURE = json.loads((ROOT / "data/bank/exam_structure_2027.json").read_text(encoding="utf-8"))
VARIANTS = {
    "math-basic": ("ege_2027_math_basic_variant_001.json", 21),
    "math-profile": ("ege_2027_math_profile_variant_001.json", 19),
    "russian": ("ege_2027_russian_variant_001.json", 27),
    "informatics": ("ege_2027_informatics_variant_001.json", 27),
}


def load_variant(subject):
    filename, _ = VARIANTS[subject]
    return json.loads((ROOT / "data/bank" / filename).read_text(encoding="utf-8"))


def test_exactly_four_complete_featured_variants_exist():
    assert sum(count for _, count in VARIANTS.values()) == 94
    for subject, (_, expected_count) in VARIANTS.items():
        payload = load_variant(subject)
        assert payload["subject_code"] == subject
        assert payload["variant_label"] == "Авторский вариант 001"
        assert payload["task_count"] == expected_count
        assert len(payload["tasks"]) == expected_count


def test_each_featured_variant_has_exactly_one_task_for_every_official_position():
    for subject in VARIANTS:
        payload = load_variant(subject)
        official = {
            int(item["exam_number"]): item["answer_type"]
            for item in STRUCTURE["subjects"][subject]["exam_numbers"]
        }
        grouped = {}
        for task in payload["tasks"]:
            grouped.setdefault(int(task["exam_number"]), []).append(task)
        assert set(grouped) == set(official)
        assert all(len(items) == 1 for items in grouped.values())
        for number, items in grouped.items():
            task = items[0]
            assert task.get("question", "").strip()
            assert task.get("answer") not in (None, "")
            assert task.get("hint", "").strip()
            assert task.get("explanation", "").strip()
            allowed = {"long_text"} if official[number] == "extended" else {"text", "multiple_choice", "ordering"}
            assert (task.get("task_type") or "text") in allowed


def test_profile_extended_positions_are_manual_review():
    tasks = load_variant("math-profile")["tasks"]
    extended = [task for task in tasks if 13 <= int(task["exam_number"]) <= 19]
    assert len(extended) == 7
    for task in extended:
        assert task["task_type"] == "long_text"
        assert task["checking_config"]["grading"]["mode"] == "manual"
        assert task["checking_config"]["grading"]["criteria"]


def test_russian_variant_has_corrected_first_positions_and_manual_essay():
    tasks = {int(task["exam_number"]): task for task in load_variant("russian")["tasks"]}
    assert "<…>" in tasks[1]["question"]
    assert tasks[1]["answer"] == "такая"
    assert tasks[2]["answer"] == "135"
    assert tasks[2]["checking_config"]["correct_option_ids"] == ["1", "3", "5"]
    essay = tasks[27]
    assert essay["task_type"] == "long_text"
    assert essay["checking_config"]["grading"]["mode"] == "manual"
    assert len(essay["answer"].split()) >= 150


def test_default_seed_loader_targets_only_four_curated_variant_files():
    source = (ROOT / "scripts/seed_exam_bank.py").read_text(encoding="utf-8")
    expected = {filename for filename, _ in VARIANTS.values()}
    configured = {
        line.split('"')[1].split("/")[-1]
        for line in source.splitlines()
        if "ege_2027_" in line and "PROJECT_ROOT /" in line
    }
    assert configured == expected
