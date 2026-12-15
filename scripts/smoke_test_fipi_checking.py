"""Read-only live smoke test for the official FIPI short-answer checker.

For each EGE subject, fetch a small public sample, select an explicitly marked
short-answer task (excluding configured oral tasks), and submit a deliberately
invalid sentinel answer. FIPI must explicitly return its incorrect-answer code.
No answer enumeration, key extraction, or database writes are performed.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import httpx
import truststore

truststore.inject_into_ssl()

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fipi_remote import check_fipi_remote
from scripts.import_fipi_bank import (
    BASE_URL,
    SUBJECTS,
    _fetch_subject,
    _is_short_answer,
)


def load_oral_qids(path: Path) -> dict[str, set[str]]:
    if not path.exists():
        return {}
    payload = json.loads(path.read_text(encoding="utf-8"))
    subjects = payload.get("subjects", {})
    if not isinstance(subjects, dict):
        return {}
    return {
        str(subject): set(entries.keys())
        for subject, entries in subjects.items()
        if isinstance(entries, dict)
    }


def build_invalid_probe(task: dict) -> str | None:
    interaction = task.get("fipi_interaction") or {}
    encoding = interaction.get("answer_encoding")
    controls = interaction.get("controls", [])
    if encoding == "raw_text":
        return "VISHY_BALL_INVALID_ANSWER_7F3A9C"
    if encoding == "binary_mask" and isinstance(controls, list) and controls:
        return "0" * len(controls)
    if encoding == "concatenated_select_values" and isinstance(controls, list) and controls:
        return "0" * len(controls)
    if _is_short_answer(task) and not interaction.get("form_present", False):
        return "VISHY_BALL_INVALID_ANSWER_7F3A9C"
    return None


def run(subject_codes: list[str], sample_limit: int, delay: float) -> dict:
    oral_qids = load_oral_qids(ROOT / "data/bank/fipi_oral_classifications.json")
    results = []
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/120.0.0.0 Safari/537.36"
        ),
        "Accept-Language": "ru-RU,ru;q=0.9",
    }

    for subject_code in subject_codes:
        subject_name, project = SUBJECTS[subject_code]
        try:
            with httpx.Client(
                base_url=BASE_URL,
                headers=headers,
                timeout=httpx.Timeout(20.0, connect=8.0),
                follow_redirects=True,
                verify=True,
            ) as client:
                tasks = _fetch_subject(
                    client,
                    project,
                    limit=sample_limit,
                    delay=delay,
                )

            candidates = [
                task for task in tasks
                if build_invalid_probe(task) is not None
                and str(task.get("qid", "")) not in oral_qids.get(subject_code, set())
            ]
            if not candidates:
                results.append({
                    "subject": subject_code,
                    "subject_name": subject_name,
                    "status": "NO_SHORT_ANSWER_SAMPLE",
                    "sampled_tasks": len(tasks),
                })
                continue

            task = candidates[0]
            probe = build_invalid_probe(task)
            verdict = check_fipi_remote({
                "fipi_guid": task["guid"],
                "fipi_project": project,
            }, probe)

            if verdict is False:
                state = "PASS"
                detail = "FIPI explicitly rejected the deliberately invalid answer."
            elif verdict is True:
                state = "FAIL"
                detail = "FIPI accepted the deliberately invalid sentinel answer."
            else:
                state = "UNVERIFIED"
                detail = (
                    "FIPI returned an unknown/not-found status or was unavailable; "
                    "the checker correctly did not award points."
                )

            results.append({
                "subject": subject_code,
                "subject_name": subject_name,
                "status": state,
                "qid": task["qid"],
                "guid_present": bool(task.get("guid")),
                "answer_type": task.get("answer_type", ""),
                "interaction_kind": (task.get("fipi_interaction") or {}).get("kind"),
                "probe_format": (task.get("fipi_interaction") or {}).get("answer_encoding", "raw_text"),
                "sampled_tasks": len(tasks),
                "detail": detail,
            })
        except Exception as exc:
            results.append({
                "subject": subject_code,
                "subject_name": subject_name,
                "status": "ERROR",
                "detail": f"{type(exc).__name__}: {exc}",
            })

        time.sleep(delay)

    passed = sum(item["status"] == "PASS" for item in results)
    report = {
        "schema_version": 1,
        "test": "live_fipi_short_answer_rejection",
        "database_modified": False,
        "answers_enumerated": False,
        "subjects_total": len(subject_codes),
        "passed": passed,
        "not_passed": len(results) - passed,
        "results": results,
    }
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--subjects", default="all")
    parser.add_argument("--sample-limit", type=int, default=20)
    parser.add_argument("--delay", type=float, default=1.5)
    parser.add_argument("--report", type=Path, default=Path("fipi-live-checking-report.json"))
    args = parser.parse_args()

    if args.sample_limit < 1 or args.sample_limit > 100:
        parser.error("--sample-limit must be between 1 and 100")
    if args.delay < 1:
        parser.error("--delay must be at least 1 second")

    subjects = list(SUBJECTS) if args.subjects == "all" else [
        item.strip() for item in args.subjects.split(",") if item.strip()
    ]
    unknown = sorted(set(subjects) - set(SUBJECTS))
    if unknown:
        parser.error(f"Unknown subjects: {', '.join(unknown)}")

    report = run(subjects, args.sample_limit, args.delay)
    args.report.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))

    # A subject without a sample is not silently counted as a pass.
    return 0 if report["passed"] == report["subjects_total"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
