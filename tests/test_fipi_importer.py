from scripts.import_fipi_bank import _parse_page


def test_fipi_parser_extracts_condition_guid_kes_and_mathml():
    html = """
    <html><body>
      <div class="qblock" id="q12345">
        <input type="hidden" name="guid" value="ABCDEF0123456789" />
        <table><tr><td class="cell_0">
          Найдите значение выражения:
          <math><mrow><mi>x</mi><mo>+</mo><mn>2</mn></mrow></math>
          <img src="/bank/picture/example.png" alt="Схема" />
        </td></tr></table>
      </div>
      <div id="i12345">
        <table>
          <tr><td>Тип ответа:</td><td>Краткий ответ</td></tr>
          <tr><td>КЭС:</td><td>1.1</td></tr>
        </table>
      </div>
    </body></html>
    """

    tasks = _parse_page(html)

    assert len(tasks) == 1
    task = tasks[0]
    assert task["qid"] == "12345"
    assert task["guid"] == "ABCDEF0123456789"
    assert "Найдите значение выражения" in task["question"]
    assert "x+2" in task["question"]
    assert task["kes"] == ["1.1"]
    assert task["answer_type"] == "Краткий ответ"
    assert task["media"][0]["url"] == "https://ege.fipi.ru/bank/picture/example.png"
