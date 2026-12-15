[object Object]


def test_fipi_fetch_retries_transient_connection_timeout(monkeypatch):
    import httpx
    from scripts import import_fipi_bank as importer

    request = httpx.Request("GET", "https://ege.fipi.ru/bank/questions.php")
    html = """
    <div class="qblock" id="q1">
      <input type="hidden" name="guid" value="GUID1" />
      <table><tr><td class="cell_0">Тестовое задание</td></tr></table>
    </div>
    """
    response = httpx.Response(200, content=html.encode("windows-1251"), request=request)

    class FakeClient:
        calls = 0

        def get(self, *args, **kwargs):
            self.calls += 1
            if self.calls == 1:
                raise httpx.ConnectTimeout("temporary connection timeout", request=request)
            return response

    sleeps = []
    monkeypatch.setattr(importer.time, "sleep", lambda seconds: sleeps.append(seconds))
    client = FakeClient()
    tasks = importer._fetch_subject(client, "PROJECT", limit=1, delay=1)

    assert len(tasks) == 1
    assert client.calls == 2
    assert sleeps == [2]
