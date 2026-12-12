from __future__ import annotations

import checking_routes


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
    monkeypatch.setattr(checking_routes.httpx, "Client", FakeFipiClient)
    config = {"fipi_guid": "GUID", "fipi_project": "PROJECT"}

    FakeFipiClient.response_content = b"2"
    assert checking_routes.check_fipi_remote(config, "0.92") is False

    FakeFipiClient.response_content = b"3"
    assert checking_routes.check_fipi_remote(config, "0") is True

    FakeFipiClient.response_content = b"1"
    assert checking_routes.check_fipi_remote(config, "0.92") is None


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
    # The mocked client records constructor options to ensure TLS is not disabled.
    # This assertion is repeated by inspecting the options set in __init__.
    assert FakeFipiClient.last_options.get("verify") is True
