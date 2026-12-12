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


def test_extended_response_is_never_autograded():
    from scripts.import_fipi_bank import _checking_for_task

    task = {
        "qid": "900",
        "guid": "GUID900",
        "answer_type": "Развернутый ответ",
        "question": "Напишите сочинение по прочитанному тексту.",
    }
    task_type, config, answer = _checking_for_task(
        task,
        {"900": {
            "answers": ["не должно применяться"],
            "source_url": "https://example.org/key",
            "verified_by": "reviewer",
        }},
    )

    assert task_type == "long_text"
    assert config["grading"]["mode"] == "manual"
    assert answer == ""


def test_short_answer_without_local_key_uses_official_fipi_checker():
    from scripts.import_fipi_bank import _checking_for_task

    task = {
        "qid": "901",
        "guid": "GUID901",
        "answer_type": "Краткий ответ",
        "question": "Решите задачу.",
    }
    task_type, config, answer = _checking_for_task(task, {})

    assert task_type == "text"
    assert config["grading"]["mode"] == "fipi_remote"
    assert answer == ""


def test_short_fipi_answer_uses_official_remote_checker():
    from scripts.import_fipi_bank import _checking_for_task

    task = {
        "qid": "903",
        "guid": "GUID903",
        "answer_type": "Краткий ответ",
        "question": "Найдите значение выражения.",
    }
    task_type, config, answer = _checking_for_task(task, {}, "PROJECT903")

    assert task_type == "text"
    assert config["grading"]["mode"] == "fipi_remote"
    assert config["fipi_guid"] == "GUID903"
    assert config["fipi_project"] == "PROJECT903"
    assert answer == ""


def test_verified_answer_key_enables_exact_checking():
    from scripts.import_fipi_bank import _checking_for_task

    task = {
        "qid": "902",
        "guid": "GUID902",
        "answer_type": "Краткий ответ",
        "question": "Решите задачу.",
    }
    task_type, config, answer = _checking_for_task(
        task,
        {"902": {
            "answers": ["42", "42,0"],
            "source_url": "https://example.org/verified-key",
            "verified_by": "two-source-check",
        }},
    )

    assert task_type == "text"
    assert config["grading"]["mode"] == "exact"
    assert config["correct_answers"] == ["42", "42,0"]
    assert answer == "42"
