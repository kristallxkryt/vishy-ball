"""Read-only quality gate for the FIPI exam structure, classifications and review queues."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
EXPECTED_SUBJECTS = {
    "russian", "math-basic", "math-profile", "physics", "chemistry",
    "informatics", "biology", "history", "geography", "social-studies",
    "literature", "english", "german", "french", "spanish", "chinese",
}
TRUSTED_HOSTS = {"fipi.ru", "www.fipi.ru", "ege.fipi.ru", "doc.fipi.ru"}


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def validate_structure(payload: dict) -> tuple[list[str], list[str], dict]:
    errors: list[str] = []
    warnings: list[str] = []
    subjects = payload.get("subjects")
    if not isinstance(subjects, dict):
        return ["structure.subjects must be an object"], warnings, {}
    missing = sorted(EXPECTED_SUBJECTS - set(subjects))
    extra = sorted(set(subjects) - EXPECTED_SUBJECTS)
    if missing:
        errors.append(f"Missing subjects: {', '.join(missing)}")
    if extra:
        warnings.append(f"Unexpected subjects: {', '.join(extra)}")
    summary = {}
    for subject, data in subjects.items():
        groups = data.get("exam_numbers") if isinstance(data, dict) else None
        if not isinstance(groups, list) or not groups:
            errors.append(f"{subject}: exam_numbers must be a non-empty list")
            continue
        seen_numbers: set[int] = set()
        total_topics = 0
        for index, group in enumerate(groups):
            if not isinstance(group, dict):
                errors.append(f"{subject}: exam_numbers[{index}] must be an object")
                continue
            number = group.get("exam_number")
            if not isinstance(number, int) or isinstance(number, bool) or number < 1:
                errors.append(f"{subject}: invalid exam_number at index {index}")
                continue
            if number in seen_numbers:
                errors.append(f"{subject}: duplicate exam_number {number}")
            seen_numbers.add(number)
            if subject == "informatics" and number == 27:
                answer_format = group.get("answer_format")
                if (
                    not isinstance(answer_format, dict)
                    or answer_format.get("kind") != "two_numbers_one_line"
                    or answer_format.get("number_count") != 2
                    or answer_format.get("line_count") != 1
                    or answer_format.get("separator") != "single_space"
                ):
                    errors.append("informatics #27: missing or invalid 2027 single-line two-number answer format")
                else:
                    answer_source = urlparse(str(answer_format.get("source_url") or ""))
                    if answer_source.scheme != "https" or answer_source.hostname not in TRUSTED_HOSTS:
                        errors.append("informatics #27: answer-format source must be official FIPI HTTPS")
            topics = group.get("topics")
            if not isinstance(topics, list) or not topics:
                errors.append(f"{subject} #{number}: topics must be a non-empty list")
                continue
            for topic in topics:
                if not isinstance(topic, str) or not topic.strip():
                    errors.append(f"{subject} #{number}: empty/non-string topic")
                else:
                    total_topics += 1
        summary[subject] = {
            "exam_positions": len(seen_numbers),
            "topics": total_topics,
            "numbers": sorted(seen_numbers),
        }
    source = str(payload.get("source_index") or payload.get("source") or "")
    parsed = urlparse(source)
    if parsed.scheme != "https" or parsed.hostname not in TRUSTED_HOSTS:
        errors.append("Structure source must be an HTTPS FIPI URL")
    return errors, warnings, summary


def validate_classifications(payload: dict, structure: dict) -> tuple[list[str], dict]:
    errors: list[str] = []
    counts = {"total": 0, "accepted_by_rule": 0, "human_verified": 0}
    subject_structures = structure.get("subjects", {})
    subjects = payload.get("subjects", {})
    if not isinstance(subjects, dict):
        return ["classifications.subjects must be an object"], counts
    for subject, entries in subjects.items():
        if not isinstance(entries, dict):
            errors.append(f"{subject}: classifications must be an object")
            continue
        groups = subject_structures.get(subject, {}).get("exam_numbers", [])
        allowed = {
            group.get("exam_number"): {
                *group.get("topics", []),
                *([str(group.get("title") or "").strip()] if str(group.get("title") or "").strip() else []),
            }
            for group in groups if isinstance(group, dict)
        }
        for qid, entry in entries.items():
            counts["total"] += 1
            if not isinstance(entry, dict):
                errors.append(f"{subject}/{qid}: entry must be an object")
                continue
            number = entry.get("exam_number")
            topic = str(entry.get("topic") or "").strip()
            source = urlparse(str(entry.get("source_url") or ""))
            method = entry.get("classification_method")
            status = entry.get("validation_status")
            accepted_auto_methods = {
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
            is_auto = status == "auto_accepted_by_rule" and method in accepted_auto_methods
            is_human = entry.get("review_status") == "human_verified" and bool(str(entry.get("verified_by") or "").strip())
            if not (is_auto or is_human):
                errors.append(f"{subject}/{qid}: missing or invalid provenance")
            elif is_auto:
                counts["accepted_by_rule"] += 1
                if entry.get("answer_key_verified") is not False:
                    errors.append(f"{subject}/{qid}: classification must not imply answer-key verification")
                if entry.get("task_semantic_validation") != "not_performed":
                    errors.append(f"{subject}/{qid}: task semantic validation state must be explicit")
            else:
                counts["human_verified"] += 1
            if not isinstance(number, int) or isinstance(number, bool) or number not in allowed:
                errors.append(f"{subject}/{qid}: exam_number not in official structure")
            elif topic not in allowed[number]:
                errors.append(f"{subject}/{qid}: topic does not belong to exam_number {number}")
            if source.scheme != "https" or source.hostname not in TRUSTED_HOSTS:
                errors.append(f"{subject}/{qid}: untrusted source URL")
    return errors, counts


def validate_rubrics(payload: dict, structure: dict | None = None) -> tuple[list[str], dict]:
    errors: list[str] = []
    summary = {"subjects": 0, "rubrics": 0, "criteria": 0}
    if payload.get("exam_year") != 2027:
        errors.append("rubrics.exam_year must be 2027")
    subjects = payload.get("subjects", {})
    if not isinstance(subjects, dict):
        return ["rubrics.subjects must be an object"], summary
    summary["subjects"] = len(subjects)
    for subject, positions in subjects.items():
        if not isinstance(positions, dict):
            errors.append(f"{subject}: rubric positions must be an object")
            continue
        allowed_positions = None
        if structure is not None:
            allowed_positions = {
                str(group.get("exam_number"))
                for group in structure.get("subjects", {}).get(subject, {}).get("exam_numbers", [])
                if isinstance(group, dict)
            }
        for position, rubric in positions.items():
            summary["rubrics"] += 1
            if allowed_positions is not None and str(position) not in allowed_positions:
                errors.append(f"{subject}/{position}: rubric position is not in official exam structure")
            if not isinstance(rubric, dict):
                errors.append(f"{subject}/{position}: rubric must be an object")
                continue
            source = urlparse(str(rubric.get("source_url") or ""))
            if source.scheme != "https" or source.hostname not in TRUSTED_HOSTS:
                errors.append(f"{subject}/{position}: rubric source is not official FIPI HTTPS")
            criteria = rubric.get("criteria")
            if not isinstance(criteria, list) or not criteria:
                errors.append(f"{subject}/{position}: criteria must be a non-empty list")
                continue
            ids = set()
            total = 0.0
            for criterion in criteria:
                if not isinstance(criterion, dict):
                    errors.append(f"{subject}/{position}: criterion must be an object")
                    continue
                criterion_id = str(criterion.get("id") or "").strip()
                max_score = criterion.get("max_score")
                if not criterion_id or criterion_id in ids:
                    errors.append(f"{subject}/{position}: missing or duplicate criterion id")
                ids.add(criterion_id)
                if not isinstance(max_score, (int, float)) or isinstance(max_score, bool) or max_score < 0:
                    errors.append(f"{subject}/{position}/{criterion_id}: invalid max_score")
                else:
                    total += float(max_score)
                if not str(criterion.get("description") or "").strip():
                    errors.append(f"{subject}/{position}/{criterion_id}: missing criterion description")
                summary["criteria"] += 1
            rubric_max = rubric.get("max_score")
            if not isinstance(rubric_max, (int, float)) or isinstance(rubric_max, bool) or abs(total - float(rubric_max)) > 1e-9:
                errors.append(f"{subject}/{position}: criterion maxima do not sum to rubric max_score")
            policy = rubric.get("ai_policy", {})
            if (
                not isinstance(policy, dict)
                or policy.get("advisory_only") is not True
                or policy.get("human_confirmation_required") is not True
                or policy.get("auto_grade_allowed") is not False
            ):
                errors.append(f"{subject}/{position}: AI rubric must remain advisory with human confirmation")
            for dependency in rubric.get("score_dependencies", []):
                if not isinstance(dependency, dict):
                    errors.append(f"{subject}/{position}: invalid score dependency")
                    continue
                condition = dependency.get("when", {})
                referenced = [condition.get("criterion_id")] if isinstance(condition, dict) and condition.get("criterion_id") else []
                if isinstance(condition, dict) and isinstance(condition.get("sum_criteria"), list):
                    referenced.extend(condition["sum_criteria"])
                referenced.extend(dependency.get("force_zero", []))
                if any(str(item) not in ids for item in referenced):
                    errors.append(f"{subject}/{position}: score dependency references unknown criterion")
            minimum = rubric.get("word_count_min")
            if minimum is not None and (not isinstance(minimum, int) or isinstance(minimum, bool) or minimum < 1):
                errors.append(f"{subject}/{position}: invalid word_count_min")
    return errors, summary


def validate_suggestions(payload: dict, structure: dict) -> tuple[list[str], int]:
    errors: list[str] = []
    count = 0
    suggestions = payload.get("suggestions", {})
    accepted = payload.get("subjects", {})
    if not isinstance(suggestions, dict):
        return ["suggestions must be an object"], 0
    for subject, entries in suggestions.items():
        if not isinstance(entries, dict):
            errors.append(f"{subject}: suggestions must be an object")
            continue
        groups = structure.get("subjects", {}).get(subject, {}).get("exam_numbers", [])
        allowed_numbers = {
            group.get("exam_number") for group in groups if isinstance(group, dict)
        }
        accepted_qids = set(accepted.get(subject, {})) if isinstance(accepted.get(subject, {}), dict) else set()
        for qid, suggestion in entries.items():
            count += 1
            if qid in accepted_qids:
                errors.append(f"{subject}/{qid}: cannot be both accepted and suggested")
            if not isinstance(suggestion, dict) or suggestion.get("requires_human_confirmation") is not True:
                errors.append(f"{subject}/{qid}: candidate suggestions must require human confirmation")
                continue
            if suggestion.get("review_priority") not in {"strong_candidate", "medium_candidate", "low_signal"}:
                errors.append(f"{subject}/{qid}: invalid review priority")
            candidates = suggestion.get("candidates")
            if not isinstance(candidates, list) or not candidates:
                errors.append(f"{subject}/{qid}: candidates must be a non-empty list")
                continue
            for candidate in candidates:
                if not isinstance(candidate, dict):
                    errors.append(f"{subject}/{qid}: candidate must be an object")
                    continue
                number = candidate.get("exam_number")
                score = candidate.get("token_overlap_score")
                terms = candidate.get("matched_terms")
                evidence_source = candidate.get("evidence_source")
                if evidence_source not in {"kes", "question_text_fallback"}:
                    errors.append(f"{subject}/{qid}: invalid suggestion evidence source")
                if not isinstance(number, int) or isinstance(number, bool) or number not in allowed_numbers:
                    errors.append(f"{subject}/{qid}: suggestion points outside official exam structure")
                if not isinstance(score, (int, float)) or isinstance(score, bool) or not 0 <= score <= 1:
                    errors.append(f"{subject}/{qid}: invalid token overlap score")
                if not isinstance(terms, list) or len(terms) < 2 or not all(isinstance(term, str) for term in terms):
                    errors.append(f"{subject}/{qid}: candidate must provide at least two matched terms")
    return errors, count


def validate_oral_exclusions(
    payload: dict,
    oral_payload: dict,
    queue_dir: Path | None = None,
) -> tuple[list[str], int]:
    errors: list[str] = []
    written = payload.get("subjects", {})
    suggestions = payload.get("suggestions", {})
    excluded = payload.get("oral_excluded", {})
    oral_subjects = oral_payload.get("subjects", {})
    count = 0
    queue_qids: dict[str, set[str]] = {}
    if queue_dir:
        for path in queue_dir.glob("*_review_queue.json"):
            queue = read_json(path)
            subject = str(queue.get("subject_code") or "")
            queue_qids[subject] = {
                str(item.get("qid") or "").strip()
                for item in queue.get("items", []) if isinstance(item, dict)
            }
    if not isinstance(excluded, dict):
        return ["oral_excluded must be an object"], 0
    for subject, entries in excluded.items():
        if not isinstance(entries, dict):
            errors.append(f"{subject}: oral exclusions must be an object")
            continue
        official = oral_subjects.get(subject, {})
        for qid, entry in entries.items():
            count += 1
            if qid not in official:
                errors.append(f"{subject}/{qid}: not present in official oral classification file")
            if qid in written.get(subject, {}) or qid in suggestions.get(subject, {}):
                errors.append(f"{subject}/{qid}: oral QID mixed into written classifications")
            expected = official.get(qid, {})
            if not isinstance(entry, dict) or entry.get("classification_status") != "separate_oral_part":
                errors.append(f"{subject}/{qid}: invalid oral separation status")
                continue
            if entry.get("oral_task_number") != expected.get("oral_task_number"):
                errors.append(f"{subject}/{qid}: oral task number mismatch")
    if queue_dir:
        for subject, official in oral_subjects.items():
            present = queue_qids.get(subject, set())
            expected_qids = set(official) & present if isinstance(official, dict) else set()
            excluded_qids = set(excluded.get(subject, {})) if isinstance(excluded.get(subject, {}), dict) else set()
            missing = expected_qids - excluded_qids
            if missing:
                errors.append(f"{subject}: {len(missing)} oral QIDs were not separated from written queue")
    return errors, count


def validate_queues(queue_dir: Path) -> tuple[list[str], list[str], dict]:
    errors: list[str] = []
    warnings: list[str] = []
    summary = {"files": 0, "items": 0, "subjects": {}}
    seen_subjects: set[str] = set()
    for path in sorted(queue_dir.glob("*_review_queue.json")):
        payload = read_json(path)
        subject = str(payload.get("subject_code") or "")
        items = payload.get("items")
        summary["files"] += 1
        if not subject or not isinstance(items, list):
            errors.append(f"{path.name}: missing subject_code or items array")
            continue
        if subject in seen_subjects:
            errors.append(f"{path.name}: duplicate queue for subject {subject}")
        seen_subjects.add(subject)
        qids: set[str] = set()
        malformed = 0
        for item in items:
            if not isinstance(item, dict):
                malformed += 1
                continue
            qid = str(item.get("qid") or "").strip()
            if not qid or qid in qids or not str(item.get("guid") or "").strip():
                malformed += 1
            qids.add(qid)
        if malformed:
            errors.append(f"{path.name}: {malformed} malformed/duplicate queue items")
        summary["items"] += len(items)
        summary["subjects"][subject] = {
            "items": len(items),
            "with_kes": sum(bool(item.get("kes")) for item in items if isinstance(item, dict)),
            "with_parser_position": sum(
                isinstance(item.get("parser_detected_exam_number"), int)
                and not isinstance(item.get("parser_detected_exam_number"), bool)
                for item in items if isinstance(item, dict)
            ),
        }
    missing = sorted(EXPECTED_SUBJECTS - seen_subjects)
    if missing:
        warnings.append(f"No review queue found for: {', '.join(missing)}")
    return errors, warnings, summary


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate FIPI data without modifying the database.")
    parser.add_argument("--structure", type=Path, default=ROOT / "data/bank/exam_structure_2027.json")
    parser.add_argument("--classifications", type=Path)
    parser.add_argument("--rubrics", type=Path)
    parser.add_argument("--oral-classifications", type=Path)
    parser.add_argument("--queues-dir", type=Path)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()

    structure = read_json(args.structure)
    errors, warnings, structure_summary = validate_structure(structure)
    report = {
        "status": "passed",
        "read_only": True,
        "sqlite_modified": False,
        "structure": structure_summary,
        "classifications": None,
        "rubrics": None,
        "oral_exclusions": None,
        "queues": None,
        "errors": errors,
        "warnings": warnings,
    }
    if args.classifications and args.classifications.exists():
        classification_payload = read_json(args.classifications)
        class_errors, counts = validate_classifications(classification_payload, structure)
        suggestion_errors, suggestion_count = validate_suggestions(classification_payload, structure)
        report["errors"].extend(class_errors)
        report["errors"].extend(suggestion_errors)
        report["classifications"] = counts
        report["suggestions"] = {"human_confirmation_required": suggestion_count}
    if args.rubrics and args.rubrics.exists():
        rubric_errors, rubric_summary = validate_rubrics(read_json(args.rubrics), structure)
        report["errors"].extend(rubric_errors)
        report["rubrics"] = rubric_summary
    if args.queues_dir:
        queue_errors, queue_warnings, queue_summary = validate_queues(args.queues_dir)
        report["errors"].extend(queue_errors)
        report["warnings"].extend(queue_warnings)
        report["queues"] = queue_summary
    if args.oral_classifications and args.oral_classifications.exists():
        oral_errors, oral_count = validate_oral_exclusions(
            read_json(args.classifications) if args.classifications and args.classifications.exists() else {},
            read_json(args.oral_classifications),
            args.queues_dir,
        )
        report["errors"].extend(oral_errors)
        report["oral_exclusions"] = {"separate_oral_qids": oral_count}
    if report["errors"]:
        report["status"] = "failed"
    serialized = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(serialized, encoding="utf-8")
    print(serialized, end="")
    return 1 if report["errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
