from __future__ import annotations

import json

import checking_routes
import fipi_remote


class FakeResponse:
    def __init__(self, content: bytes, url: str = "https://ege.fipi.ru/bank/questions.php?proj=PROJECT"):
        self.content = content
        self.url = url

    def raise_for_status(self):
        return None


class FakeFipiClient:
    response_content = b"2"
    last_post = None
    last_options = None

    def __init__(self, *args, **kwargs):
        self.options = kwargs
        FakeFipiClient.last_options = kwargs

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return None

    calls = []

    def get(self, path, *args, **kwargs):
        FakeFipiClient.calls.append(("GET", path, kwargs.get("params")))
        if path == "questions.php":
            return FakeResponse(b"", "https://ege.fipi.ru/bank/questions.php?proj=PROJECT")
        return FakeResponse(b"", f"https://ege.fipi.ru/bank/{path}")

    def post(self, path, *args, **kwargs):
        FakeFipiClient.calls.append(("POST", path, kwargs.get("data")))
        FakeFipiClient.last_post = kwargs
        return FakeResponse(FakeFipiClient.response_content)


def test_fipi_remote_checker_maps_official_statuses(monkeypatch):
    monkeypatch.setattr(fipi_remote.httpx, "Client", FakeFipiClient)
    config = {"fipi_guid": "GUID", "fipi_project": "PROJECT"}

    FakeFipiClient.response_content = b"2"
    assert fipi_remote.check_fipi_remote(config, "0.92") is False

    FakeFipiClient.response_content = b"3"
    assert fipi_remote.check_fipi_remote(config, "0") is True

    # "1" means an already accepted/solved state in observed FIPI clients;
    # it is not proof that this submitted answer is correct.
    FakeFipiClient.response_content = b"1"
    assert fipi_remote.check_fipi_remote(config, "0.92") is None


def test_fipi_remote_checker_rejects_non_exact_status_payloads(monkeypatch):
    monkeypatch.setattr(fipi_remote.httpx, "Client", FakeFipiClient)
    config = {"fipi_guid": "GUID", "fipi_project": "PROJECT"}

    for payload in (b"", b"0", b"1", b"2 extra", b"30", b"<html>3</html>"):
        FakeFipiClient.response_content = payload
        assert fipi_remote.check_fipi_remote(config, "wrong-answer") is None, payload


def test_fipi_remote_checker_sends_the_expected_fipi_form_fields(monkeypatch):
    monkeypatch.setattr(fipi_remote.httpx, "Client", FakeFipiClient)
    FakeFipiClient.calls = []
    FakeFipiClient.response_content = b"2"

    result = fipi_remote.check_fipi_remote(
        {"fipi_guid": "GUID-123", "fipi_project": "PROJECT-456"},
        "deliberately-wrong",
    )

    assert result is False
    fields = FakeFipiClient.last_post["data"]
    assert fields == {
        "proj": "PROJECT-456",
        "guid": "GUID-123",
        "answer": "deliberately-wrong",
        "chkcode": "",
        "ajax": "1",
    }
    assert FakeFipiClient.calls == [
        ("GET", "index.php", None),
        ("GET", "index.php", {"proj": "PROJECT-456"}),
        ("GET", "questions.php", {
            "proj": "PROJECT-456",
            "page": 0,
            "pagesize": 5,
            "init_filter_themes": 1,
        }),
        ("POST", "solve.php", fields),
    ]


def test_fipi_remote_checker_requires_guid_project_and_text(monkeypatch):
    monkeypatch.setattr(fipi_remote.httpx, "Client", FakeFipiClient)

    assert fipi_remote.check_fipi_remote({}, "answer") is None
    assert fipi_remote.check_fipi_remote(
        {"fipi_guid": "GUID", "fipi_project": "PROJECT"},
        {"answer": "not text"},
    ) is None


def test_fipi_remote_checker_keeps_tls_verification_enabled(monkeypatch):
    monkeypatch.setattr(fipi_remote.httpx, "Client", FakeFipiClient)
    fipi_remote.check_fipi_remote(
        {"fipi_guid": "GUID", "fipi_project": "PROJECT"},
        "42",
    )
    assert FakeFipiClient.last_options.get("verify") is True


def test_remote_evaluation_never_turns_unknown_status_into_correct(monkeypatch):
    monkeypatch.setattr(checking_routes, "check_fipi_remote", lambda _config, _answer: None)
    task = {
        "task_type": "text",
        "checking_config_json": json.dumps({
            "grading": {"mode": "fipi_remote", "max_score": 1},
            "fipi_guid": "GUID",
            "fipi_project": "PROJECT",
        }),
        "answer": "must-not-be-used-as-a-fallback-key",
    }

    result = checking_routes.evaluate_answer(task, "wrong-answer")

    assert result["status"] == "pending_review"
    assert result["is_correct"] is None
    assert result["score"] is None


def test_remote_evaluation_keeps_explicit_incorrect_status(monkeypatch):
    monkeypatch.setattr(checking_routes, "check_fipi_remote", lambda _config, _answer: False)
    task = {
        "task_type": "text",
        "checking_config_json": json.dumps({
            "grading": {"mode": "fipi_remote", "max_score": 1},
            "fipi_guid": "GUID",
            "fipi_project": "PROJECT",
        }),
        "answer": "",
    }

    result = checking_routes.evaluate_answer(task, "wrong-answer")

    assert result == {
        "status": "checked",
        "is_correct": 0,
        "score": 0.0,
        "max_score": 1.0,
    }


def test_remote_evaluation_accepts_only_explicit_correct_status(monkeypatch):
    monkeypatch.setattr(checking_routes, "check_fipi_remote", lambda _config, _answer: True)
    task = {
        "task_type": "text",
        "checking_config_json": json.dumps({
            "grading": {"mode": "fipi_remote", "max_score": 1},
            "fipi_guid": "GUID",
            "fipi_project": "PROJECT",
        }),
        "answer": "",
    }

    result = checking_routes.evaluate_answer(task, "correct-answer")

    assert result["status"] == "checked"
    assert result["is_correct"] == 1
    assert result["score"] == result["max_score"] == 1.0


def test_fipi_answer_encoding_builds_binary_mask_in_source_order():
    controls = [
        {"id": "choice-a:1"},
        {"id": "choice-b:1"},
        {"id": "choice-c:1"},
        {"id": "choice-d:1"},
    ]
    assert checking_routes.encode_fipi_answer(
        "multiple_choice",
        ["choice-b:1", "choice-d:1"],
        {"fipi_answer_encoding": "binary_mask", "fipi_controls": controls},
    ) == "0101"
    assert checking_routes.encode_fipi_answer(
        "single_choice",
        "choice-c:1",
        {"fipi_answer_encoding": "binary_mask", "fipi_controls": controls},
    ) == "0010"


def test_fipi_answer_encoding_builds_matching_string_in_form_order():
    config = {
        "fipi_answer_encoding": "concatenated_select_values",
        "fipi_controls": [
            {"name": "left", "options": [{"value": "1"}, {"value": "2"}]},
            {"name": "right", "options": [{"value": "3"}, {"value": "4"}]},
        ],
    }
    assert checking_routes.encode_fipi_answer(
        "matching", {"right": "4", "left": "2"}, config
    ) == "24"


def test_fipi_answer_encoding_rejects_unknown_selection_and_incomplete_matching():
    import pytest
    from fastapi import HTTPException

    with pytest.raises(HTTPException):
        checking_routes.encode_fipi_answer(
            "multiple_choice",
            ["not-an-option"],
            {
                "fipi_answer_encoding": "binary_mask",
                "fipi_controls": [{"id": "a:1"}],
            },
        )

    with pytest.raises(HTTPException):
        checking_routes.encode_fipi_answer(
            "matching",
            {"left": "1"},
            {
                "fipi_answer_encoding": "concatenated_select_values",
                "fipi_controls": [
                    {"name": "left", "options": [{"value": "1"}]},
                    {"name": "right", "options": [{"value": "2"}]},
                ],
            },
        )


def test_live_fipi_probe_uses_non_correct_shaped_answers_without_enumeration():
    from scripts.smoke_test_fipi_checking import build_invalid_probe

    assert build_invalid_probe({
        "answer_type": "Краткий ответ",
        "fipi_interaction": {
            "kind": "text",
            "answer_encoding": "raw_text",
            "controls": [{"name": "answer", "type": "text"}],
            "form_present": True,
        },
    }) == "VISHY_BALL_INVALID_ANSWER_7F3A9C"

    assert build_invalid_probe({
        "fipi_interaction": {
            "kind": "multiple_choice",
            "answer_encoding": "binary_mask",
            "controls": [{"id": "a:1"}, {"id": "b:1"}, {"id": "c:1"}],
            "form_present": True,
        },
    }) == "000"

    assert build_invalid_probe({
        "fipi_interaction": {
            "kind": "matching",
            "answer_encoding": "concatenated_select_values",
            "controls": [{"name": "a"}, {"name": "b"}],
            "form_present": True,
        },
    }) == "00"

    assert build_invalid_probe({
        "answer_type": "Краткий ответ",
        "fipi_interaction": {
            "kind": "unknown",
            "answer_encoding": "unknown",
            "controls": [],
            "form_present": True,
        },
    }) is None
