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

    def get(self, *_args, **_kwargs):
        return FakeResponse(b"", "https://ege.fipi.ru/bank/questions.php?proj=PROJECT")

    def post(self, *_args, **kwargs):
        FakeFipiClient.last_post = kwargs
        return FakeResponse(FakeFipiClient.response_content)


def test_fipi_remote_checker_maps_official_statuses(monkeypatch):
    monkeypatch.setattr(fipi_remote.httpx, "Client", FakeFipiClient)
    config = {"fipi_guid": "GUID", "fipi_project": "PROJECT"}

    FakeFipiClient.response_content = b"2"
    assert fipi_remote.check_fipi_remote(config, "0.92") is False

    FakeFipiClient.response_content = b"3"
    assert checking_routes.check_fipi_remote(config, "0") is True

    # "1" means an already accepted/solved state in observed FIPI clients;
    # it is not proof that this submitted answer is correct.
    FakeFipiClient.response_content = b"1"
    assert checking_routes.check_fipi_remote(config, "0.92") is None


def test_fipi_remote_checker_rejects_non_exact_status_payloads(monkeypatch):
    monkeypatch.setattr(checking_routes.httpx, "Client", FakeFipiClient)
    config = {"fipi_guid": "GUID", "fipi_project": "PROJECT"}

    for payload in (b"", b"0", b"1", b"2 extra", b"30", b"<html>3</html>"):
        FakeFipiClient.response_content = payload
        assert checking_routes.check_fipi_remote(config, "wrong-answer") is None, payload


def test_fipi_remote_checker_sends_the_expected_multipart_fields(monkeypatch):
    monkeypatch.setattr(checking_routes.httpx, "Client", FakeFipiClient)
    FakeFipiClient.response_content = b"2"

    result = checking_routes.check_fipi_remote(
        {"fipi_guid": "GUID-123", "fipi_project": "PROJECT-456"},
        "deliberately-wrong",
    )

    assert result is False
    fields = FakeFipiClient.last_post["files"]
    assert fields["guid"] == (None, "GUID-123")
    assert fields["answer"] == (None, "deliberately-wrong")
    assert fields["ajax"] == (None, "1")
    assert fields["proj"] == (None, "PROJECT-456")


def test_fipi_remote_checker_requires_guid_project_and_text(monkeypatch):
    monkeypatch.setattr(checking_routes.httpx, "Client", FakeFipiClient)

    assert checking_routes.check_fipi_remote({}, "answer") is None
    assert checking_routes.check_fipi_remote(
        {"fipi_guid": "GUID", "fipi_project": "PROJECT"},
        {"answer": "not text"},
    ) is None


def test_fipi_remote_checker_keeps_tls_verification_enabled(monkeypatch):
    monkeypatch.setattr(checking_routes.httpx, "Client", FakeFipiClient)
    checking_routes.check_fipi_remote(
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
