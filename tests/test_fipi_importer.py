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
            "source_url": "https://ege.fipi.ru/bank/verified-key",
            "verified_by": "two-source-check",
        }},
    )

    assert task_type == "text"
    assert config["grading"]["mode"] == "exact"
    assert config["correct_answers"] == ["42", "42,0"]
    assert answer == "42"



def test_fipi_parser_reads_explicit_exam_number_without_guessing():
    html = """
    <html><body>
      <div class="qblock" id="q777">
        <input type="hidden" name="guid" value="GUID777" />
        <table><tr><td class="cell_0">Найдите ответ.</td></tr></table>
      </div>
      <div id="i777"><table>
        <tr><td>Тип ответа:</td><td>Краткий ответ</td></tr>
        <tr><td>Номер задания в КИМ:</td><td>16</td></tr>
        <tr><td>КЭС:</td><td>6.2</td></tr>
      </table></div>
    </body></html>
    """
    tasks = _parse_page(html)
    assert len(tasks) == 1
    assert tasks[0]["exam_number"] == 16


def test_fipi_classification_requires_number_topic_and_https_source(tmp_path):
    import json
    from scripts.import_fipi_bank import _load_classifications

    path = tmp_path / "classifications.json"
    path.write_text(json.dumps({
        "subjects": {
            "russian": {
                "good-qid": {
                    "exam_number": 15,
                    "topic": "Н и НН в прилагательных",
                    "source_url": "https://fipi.ru/ege/demoversii-specifikacii-kodifikatory",
                    "classification_method": "unique_official_kes_code_position",
                    "validation_status": "auto_accepted_by_rule",
                },
                "missing-source": {
                    "exam_number": 16,
                    "topic": "Пунктуация",
                },
                "bad-number": {
                    "exam_number": 0,
                    "topic": "Тема",
                    "source_url": "https://fipi.ru/",
                },
                "untrusted-domain": {
                    "exam_number": 16,
                    "topic": "Пунктуация",
                    "source_url": "https://example.org/specification",
                },
            }
        }
    }), encoding="utf-8")

    result = _load_classifications(path, "russian")
    assert list(result) == ["good-qid"]
    assert result["good-qid"]["exam_number"] == 15



def test_save_tasks_persists_explicit_exam_number_and_topic(tmp_path):
    import sqlite3
    from scripts.import_fipi_bank import _save_tasks

    database = tmp_path / "import-test.db"
    with sqlite3.connect(database) as connection:
        connection.execute("""
            CREATE TABLE tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                subject_code TEXT NOT NULL, topic TEXT NOT NULL,
                question TEXT NOT NULL, answer TEXT NOT NULL, hint TEXT,
                explanation TEXT, difficulty TEXT, source TEXT,
                task_type TEXT, options_json TEXT, media_json TEXT,
                checking_config_json TEXT, exam_number INTEGER,
                variant_label TEXT, is_active INTEGER
            )
        """)
        connection.execute("""
            CREATE TABLE topics (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                subject_code TEXT NOT NULL, name TEXT NOT NULL,
                UNIQUE(subject_code, name)
            )
        """)

    task = {
        "qid": "q-16", "guid": "GUID16", "question": "Вставьте букву.",
        "media": [], "answer_type": "Краткий ответ", "exam_number": None,
        "kes": ["6.2"],
    }
    count = _save_tasks(
        database, "russian", "PROJECT", [task], {},
        {"q-16": {
            "exam_number": 15,
            "topic": "Н и НН в прилагательных",
            "source_url": "https://fipi.ru/ege/demoversii-specifikacii-kodifikatory",
            "classification_method": "unique_official_kes_code_position",
            "validation_status": "auto_accepted_by_rule",
        }},
    )
    assert count == 1
    with sqlite3.connect(database) as connection:
        row = connection.execute(
            "SELECT topic, exam_number FROM tasks WHERE subject_code='russian'"
        ).fetchone()
    assert row == ("Н и НН в прилагательных", 15)


def test_all_subjects_selector_covers_every_supported_fipi_subject():
    from scripts.import_fipi_bank import SUBJECTS
    assert len(SUBJECTS) == 16
    assert "chinese" in SUBJECTS
    assert "russian" in SUBJECTS


def test_unreviewed_parsed_number_is_not_persisted_as_exam_number(tmp_path):
    import sqlite3
    from scripts.import_fipi_bank import _save_tasks

    database = tmp_path / "unreviewed-number.db"
    with sqlite3.connect(database) as connection:
        connection.execute("""
            CREATE TABLE tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                subject_code TEXT NOT NULL, topic TEXT NOT NULL,
                question TEXT NOT NULL, answer TEXT NOT NULL, hint TEXT,
                explanation TEXT, difficulty TEXT, source TEXT,
                task_type TEXT, options_json TEXT, media_json TEXT,
                checking_config_json TEXT, exam_number INTEGER,
                variant_label TEXT, is_active INTEGER
            )
        """)
        connection.execute("""
            CREATE TABLE topics (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                subject_code TEXT NOT NULL, name TEXT NOT NULL,
                UNIQUE(subject_code, name)
            )
        """)

    task = {
        "qid": "q-unreviewed", "guid": "GUID-UNREVIEWED",
        "question": "Условие задания.", "media": [],
        "answer_type": "Краткий ответ", "exam_number": 16,
        "kes": ["6.2"],
    }
    _save_tasks(database, "russian", "PROJECT", [task], {}, {})
    with sqlite3.connect(database) as connection:
        row = connection.execute(
            "SELECT exam_number FROM tasks WHERE subject_code='russian'"
        ).fetchone()
    assert row == (None,)


def test_fipi_classification_rejects_topic_not_in_official_structure(tmp_path):
    import json
    from scripts.import_fipi_bank import _load_classifications

    path = tmp_path / "classifications.json"
    path.write_text(json.dumps({
        "subjects": {
            "russian": {
                "wrong-topic": {
                    "exam_number": 16,
                    "topic": "Орфография — случайная тема",
                    "source_url": "https://fipi.ru/ege/demoversii-specifikacii-kodifikatory",
                }
            }
        }
    }), encoding="utf-8")

    assert _load_classifications(path, "russian") == {}


def test_official_russian_2027_catalog_covers_all_27_positions():
    import json
    from pathlib import Path
    from scripts.import_fipi_bank import ROOT

    catalog = json.loads(
        (ROOT / "data" / "bank" / "exam_structure_2027.json").read_text(encoding="utf-8")
    )
    groups = catalog["subjects"]["russian"]["exam_numbers"]

    assert [group["exam_number"] for group in groups] == list(range(1, 28))
    by_number = {group["exam_number"]: group for group in groups}
    assert "Правописание Н и НН" in by_number[15]["title"]
    assert "однородными членами" in by_number[16]["title"]
    assert "обособлении" in by_number[17]["title"]
    assert all(group["topics"] for group in groups)


def test_review_queue_export_is_explicitly_unclassified_and_local(tmp_path):
    import json
    from scripts.import_fipi_bank import _write_review_queue

    target = _write_review_queue(
        tmp_path,
        "russian",
        [{
            "qid": "q-review",
            "guid": "GUID-REVIEW",
            "exam_number": 16,
            "answer_type": "Краткий ответ",
            "question": "Условие задания.",
            "kes": ["6.2"],
        }],
    )
    payload = json.loads(target.read_text(encoding="utf-8"))

    assert payload["classification_status"] == "requires_human_review"
    item = payload["items"][0]
    assert item["parser_detected_exam_number"] == 16
    assert item["qid"] == "q-review"
    classification = payload["subjects"]["russian"]["q-review"]
    assert classification["exam_number"] is None
    assert classification["topic"] is None
    assert classification["source_url"].startswith("https://fipi.ru/")



def test_answer_key_loader_requires_explicit_verifier_and_official_source(tmp_path):
    import json
    from scripts.import_fipi_bank import _load_answer_keys

    path = tmp_path / "answer-keys.json"
    path.write_text(json.dumps({
        "answers": {
            "accepted": {
                "answers": ["42"],
                "verified": True,
                "verified_by": "two-person-check",
                "source_url": "https://ege.fipi.ru/bank/answer-key",
            },
            "untrusted-domain": {
                "answers": ["42"],
                "verified": True,
                "verified_by": "reviewer",
                "source_url": "https://example.org/answer-key",
            },
            "missing-reviewer": {
                "answers": ["42"],
                "verified": True,
                "source_url": "https://fipi.ru/answer-key",
            },
            "blank-answer": {
                "answers": ["  "],
                "verified": True,
                "verified_by": "reviewer",
                "source_url": "https://fipi.ru/answer-key",
            },
            "not-verified": {
                "answers": ["42"],
                "verified": False,
                "verified_by": "reviewer",
                "source_url": "https://fipi.ru/answer-key",
            },
        }
    }), encoding="utf-8")

    result = _load_answer_keys(path)
    assert list(result) == ["accepted"]
    assert result["accepted"]["answers"] == ["42"]



def test_official_russian_essay_rubric_is_validated_and_attached():
    from scripts.import_fipi_bank import _checking_for_task, _load_rubrics

    rubrics = _load_rubrics()
    rubric = rubrics["russian"]["27"]
    assert rubric["max_score"] == 22
    assert sum(item["max_score"] for item in rubric["criteria"]) == 22
    assert len(rubric["criteria"]) == 10
    task = {
        "qid": "ESSAY-1",
        "guid": "GUID-1",
        "answer_type": "Развёрнутый ответ",
        "question": "Напишите сочинение по прочитанному тексту.",
    }
    task_type, config, answer = _checking_for_task(
        task, {}, "PROJECT", "russian", 27, rubrics
    )
    assert task_type == "long_text"
    assert answer == ""
    assert config["grading"]["mode"] == "manual"
    assert config["grading"]["max_score"] == 22
    assert config["rubric_id"] == "fipi_ru_ege_2027_task_27"
    assert config["word_count_min"] == 150
    assert config["ai_policy"]["auto_grade_allowed"] is False


def test_rubric_loader_rejects_non_fipi_source_and_bad_score_total(tmp_path):
    import json
    from scripts.import_fipi_bank import _load_rubrics

    payload = {
        "exam_year": 2027,
        "subjects": {
            "russian": {
                "27": {
                    "source_url": "https://example.org/rubric",
                    "max_score": 1,
                    "criteria": [
                        {"id": "K1", "name": "Критерий", "description": "Описание", "max_score": 1}
                    ],
                }
            },
            "literature": {
                "11": {
                    "source_url": "https://fipi.ru/rubric",
                    "max_score": 2,
                    "criteria": [
                        {"id": "K1", "name": "Критерий", "description": "Описание", "max_score": 1}
                    ],
                }
            },
        }
    }
    path = tmp_path / "rubrics.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    assert _load_rubrics(path) == {}


def test_extended_response_detection_handles_russian_yo():
    from scripts.import_fipi_bank import _is_extended_response

    assert _is_extended_response({
        "answer_type": "Развёрнутый ответ",
        "question": "Обоснуйте свой ответ.",
    })



def test_official_literature_rubrics_cover_all_extended_positions():
    from scripts.import_fipi_bank import _checking_for_task, _load_rubrics

    rubrics = _load_rubrics()
    assert set(rubrics["literature"]) == {"4", "5", "9", "10", "11"}
    assert rubrics["literature"]["4"]["max_score"] == 4
    assert rubrics["literature"]["5"]["max_score"] == 7
    assert rubrics["literature"]["11"]["max_score"] == 20
    task_type, config, _ = _checking_for_task(
        {
            "qid": "LIT-ESSAY",
            "guid": "GUID-LIT",
            "answer_type": "Развёрнутый ответ",
            "question": "Напишите сочинение.",
        },
        {},
        "PROJECT",
        "literature",
        11,
        rubrics,
    )
    assert task_type == "long_text"
    assert config["grading"]["max_score"] == 20
    assert config["word_count_min"] == 200



def test_importer_accepts_explicit_human_verified_classification(tmp_path):
    import json
    from pathlib import Path
    from scripts.import_fipi_bank import _load_classifications

    structure_path = Path(__file__).resolve().parents[1] / "data/bank/exam_structure_2027.json"
    mappings_path = tmp_path / "human-classifications.json"
    mappings_path.write_text(json.dumps({
        "subjects": {
            "russian": {
                "Q-HUMAN": {
                    "exam_number": 15,
                    "topic": "Н и НН в прилагательных",
                    "source_url": "https://fipi.ru/ege/demoversii-specifikacii-kodifikatory",
                    "review_status": "human_verified",
                    "verified_by": "teacher-review",
                    "classification_method": "human_verified",
                    "validation_status": "human_verified",
                }
            }
        }
    }), encoding="utf-8")
    loaded = _load_classifications(mappings_path, "russian", structure_path)
    assert loaded["Q-HUMAN"]["exam_number"] == 15
    assert loaded["Q-HUMAN"]["validation_status"] == "human_verified"



def test_split_oral_tasks_keeps_oral_qids_out_of_written_list():
    from scripts.import_fipi_bank import split_oral_tasks

    tasks = [
        {"qid": "WRITTEN-1"},
        {"qid": "ORAL-1"},
        {"qid": "WRITTEN-2"},
    ]
    written, oral = split_oral_tasks(tasks, {"ORAL-1"})
    assert [item["qid"] for item in written] == ["WRITTEN-1", "WRITTEN-2"]
    assert [item["qid"] for item in oral] == ["ORAL-1"]


def test_review_queue_exports_oral_tasks_to_separate_file(tmp_path):
    import json
    from scripts.import_fipi_bank import _write_review_queue

    tasks = [
        {"qid": "WRITTEN-1", "guid": "GW", "question": "Written task", "kes": []},
        {"qid": "ORAL-1", "guid": "GO", "question": "Speaking task", "kes": []},
    ]
    written = [tasks[0]]
    oral = [tasks[1]]
    written_path = _write_review_queue(
        tmp_path,
        "english",
        written,
        oral,
        {"ORAL-1": {"oral_task_number": 3, "topic": "Монолог"}},
    )
    written_payload = json.loads(written_path.read_text(encoding="utf-8"))
    oral_payload = json.loads((tmp_path / "english_oral_review_queue.json").read_text(encoding="utf-8"))
    assert [item["qid"] for item in written_payload["items"]] == ["WRITTEN-1"]
    assert [item["qid"] for item in oral_payload["items"]] == ["ORAL-1"]
    assert oral_payload["items"][0]["oral_task_number"] == 3
    assert oral_payload["classification_status"] == "separate_oral_part"



def test_official_social_studies_task_25_rubric_is_attached():
    from scripts.import_fipi_bank import _checking_for_task, _load_rubrics

    rubrics = _load_rubrics()
    rubric = rubrics["social-studies"]["25"]
    assert rubric["max_score"] == 6
    assert len(rubric["criteria"]) == 3
    task_type, config, _ = _checking_for_task(
        {
            "qid": "SOC-25",
            "guid": "GUID-SOC",
            "answer_type": "Развернутый ответ",
            "question": "Обоснуйте положение, ответьте на вопрос и приведите примеры.",
        },
        {},
        "PROJECT",
        "social-studies",
        25,
        rubrics,
    )
    assert task_type == "long_text"
    assert config["grading"]["max_score"] == 6
    assert config["rubric_id"] == "fipi_social_studies_2027_task_25"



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



def test_metadata_only_cannot_be_combined_with_confirm_import(monkeypatch):
    import sys
    from scripts import import_fipi_bank as importer

    monkeypatch.setattr(
        sys,
        "argv",
        ["import_fipi_bank.py", "--metadata-only", "--confirm-import"],
    )
    try:
        importer.main()
    except SystemExit as exc:
        assert exc.code == 2
    else:
        raise AssertionError("metadata-only must never run with --confirm-import")



def test_importer_filters_tasks_using_verified_position_quota_only():
    from scripts.import_fipi_bank import _filter_tasks_by_position_quota

    tasks = [
        {"qid": "Q1", "question": "first"},
        {"qid": "Q2", "question": "second"},
        {"qid": "Q3", "question": "third"},
    ]
    quota = {
        "selected_qids": {
            "informatics": {
                "1": ["Q1", "Q3"],
                "2": [],
            }
        }
    }
    selected = _filter_tasks_by_position_quota(tasks, quota, "informatics")
    assert [task["qid"] for task in selected] == ["Q1", "Q3"]


def test_importer_rejects_position_quota_for_missing_subject():
    from scripts.import_fipi_bank import _filter_tasks_by_position_quota

    try:
        _filter_tasks_by_position_quota(
            [{"qid": "Q1"}],
            {"selected_qids": {"russian": {"1": ["Q1"]}}},
            "informatics",
        )
    except ValueError as exc:
        assert "informatics" in str(exc)
    else:
        raise AssertionError("Quota must be subject-specific")


def test_unknown_fipi_answer_type_is_not_silently_sent_to_remote_checker():
    from scripts.import_fipi_bank import _checking_for_task

    task_type, config, answer = _checking_for_task(
        {
            "qid": "UNKNOWN-1",
            "guid": "GUID-UNKNOWN",
            "answer_type": "",
            "question": "Выполните задание.",
        },
        {"UNKNOWN-1": {
            "answers": ["42"],
            "source_url": "https://fipi.ru/key",
            "verified_by": "reviewer",
        }},
        "PROJECT",
    )

    assert task_type == "text"
    assert config["grading"]["mode"] == "manual"
    assert "Формат ответа ФИПИ не распознан" in config["note"]
    assert answer == ""


def test_only_explicit_short_answer_metadata_uses_remote_checker():
    from scripts.import_fipi_bank import _checking_for_task

    for answer_type in ("Краткий ответ", "Короткий ответ", "Short answer"):
        task_type, config, _ = _checking_for_task(
            {
                "qid": "SHORT-1",
                "guid": "GUID-SHORT",
                "answer_type": answer_type,
                "question": "Выполните задание.",
            },
            {},
            "PROJECT",
        )
        assert task_type == "text"
        assert config["grading"]["mode"] == "fipi_remote"


def test_selection_or_unrecognized_answer_type_is_not_assumed_short():
    from scripts.import_fipi_bank import _checking_for_task

    for answer_type in ("Выбор из списка", "Соответствие", "Таблица", ""):
        _, config, _ = _checking_for_task(
            {
                "qid": "NON-SHORT",
                "guid": "GUID-NON-SHORT",
                "answer_type": answer_type,
                "question": "Выберите или сопоставьте ответ.",
            },
            {},
            "PROJECT",
        )
        assert config["grading"]["mode"] == "manual"


def test_fipi_parser_extracts_checkbox_choices_and_binary_mask():
    from scripts.import_fipi_bank import _parse_page

    html = """
    <div class="qblock" id="qselect1">
      <input type="hidden" name="guid" value="0123456789ABCDEF0123456789ABCDEF">
      <table><tr><td class="cell_0">Выберите все верные утверждения.</td></tr></table>
      <form>
        <table class="distractors-table">
          <tr><td><input type="checkbox" name="ans1" value="1"></td><td>А</td><td>Первый вариант</td></tr>
          <tr><td><input type="checkbox" name="ans2" value="1"></td><td>Б</td><td>Второй вариант</td></tr>
          <tr><td><input type="checkbox" name="ans3" value="1"></td><td>В</td><td>Третий вариант</td></tr>
        </table>
      </form>
    </div>
    """
    task = _parse_page(html)[0]

    assert task["fipi_interaction"]["kind"] == "multiple_choice"
    assert task["fipi_interaction"]["answer_encoding"] == "binary_mask"
    assert [item["id"] for item in task["options"]] == ["ans1:1", "ans2:1", "ans3:1"]
    assert task["options"][0]["label"] == "А Первый вариант"


def test_fipi_parser_extracts_matching_controls_and_order():
    from scripts.import_fipi_bank import _parse_page

    html = """
    <div class="qblock" id="qmatch1">
      <input type="hidden" name="guid" value="0123456789ABCDEF0123456789ABCDEF">
      <table><tr><td class="cell_0">Установите соответствие.</td></tr></table>
      <form>
        <table class="answer-table"><tr><td>А</td><td>Б</td></tr></table>
        <select name="ansA"><option value="0">—</option><option value="1">1</option><option value="2">2</option></select>
        <select name="ansB"><option value="0">—</option><option value="1">1</option><option value="2">2</option></select>
      </form>
    </div>
    """
    task = _parse_page(html)[0]

    assert task["fipi_interaction"]["kind"] == "matching"
    assert task["fipi_interaction"]["answer_encoding"] == "concatenated_select_values"
    assert [item["name"] for item in task["fipi_interaction"]["controls"]] == ["ansA", "ansB"]
    assert task["options"]["left"] == [{"id": "ansA", "label": "А"}, {"id": "ansB", "label": "Б"}]
    assert [item["id"] for item in task["options"]["right"]] == ["1", "2"]
    assert all(option["value"] != "0" for control in task["fipi_interaction"]["controls"] for option in control["options"])


def test_importer_configures_structured_fipi_tasks_for_remote_checking():
    from scripts.import_fipi_bank import _checking_for_task

    task = {
        "qid": "SEL-1",
        "guid": "0123456789ABCDEF0123456789ABCDEF",
        "answer_type": "Выбор из нескольких вариантов",
        "fipi_interaction": {
            "kind": "multiple_choice",
            "answer_encoding": "binary_mask",
            "controls": [
                {"id": "a:1", "name": "a", "type": "checkbox", "value": "1"},
                {"id": "b:1", "name": "b", "type": "checkbox", "value": "1"},
            ],
        },
    }
    task_type, config, answer = _checking_for_task(task, {}, "PROJECT")

    assert task_type == "multiple_choice"
    assert config["grading"]["mode"] == "fipi_remote"
    assert config["fipi_answer_encoding"] == "binary_mask"
    assert config["fipi_controls"] == task["fipi_interaction"]["controls"]
    assert answer == ""


def test_unknown_present_fipi_form_is_not_assumed_to_be_raw_text():
    from scripts.import_fipi_bank import _checking_for_task

    task_type, config, answer = _checking_for_task(
        {
            "qid": "UNKNOWN-FORM",
            "guid": "0123456789ABCDEF0123456789ABCDEF",
            "answer_type": "Краткий ответ",
            "fipi_interaction": {
                "kind": "unknown",
                "answer_encoding": "unknown",
                "controls": [],
                "form_present": True,
            },
        },
        {},
        "PROJECT",
    )

    assert task_type == "text"
    assert config["grading"]["mode"] == "manual"
    assert answer == ""



def test_fipi_parser_preserves_all_info_rows_and_diagnostic_attributes():
    html = """
    <html><body>
      <div class="qblock" id="qmeta" data-position="12" data-custom-tag="official">
        <input type="hidden" name="guid" value="GUIDMETA" />
        <table><tr><td class="cell_0">Условие задания.</td></tr></table>
      </div>
      <div id="imeta"><table>
        <tr><th>Тип ответа</th><th>Краткий ответ</th></tr>
        <tr><td>Номер задания в КИМ</td><td>12</td></tr>
        <tr><td>Дополнительное поле</td><td>Значение для диагностики</td></tr>
        <tr><td>КЭС</td><td>1.2</td></tr>
      </table></div>
    </body></html>
    """
    task = _parse_page(html)[0]

    assert task["exam_number"] == 12
    assert task["exam_number_source"] == "fipi_page_attribute:data-position"
    assert task["fipi_info_present"] is True
    assert {"label": "дополнительное поле", "value": "Значение для диагностики"} in task["fipi_info_rows"]
    assert task["fipi_block_attributes"]["data-custom-tag"] == "official"


def test_review_queue_exports_fipi_diagnostic_metadata(tmp_path):
    import json
    from scripts.import_fipi_bank import _write_review_queue

    target = _write_review_queue(
        tmp_path,
        "math-basic",
        [{
            "qid": "q-meta",
            "guid": "GUID-META",
            "answer_type": "Краткий ответ",
            "question": "Условие.",
            "kes": ["1.2"],
            "fipi_info_present": True,
            "fipi_info_rows": [{"label": "дополнительное поле", "value": "позиция 4"}],
            "fipi_block_attributes": {"data-custom": "source-value"},
        }],
    )
    payload = json.loads(target.read_text(encoding="utf-8"))
    item = payload["items"][0]

    assert item["fipi_info_present"] is True
    assert item["fipi_info_rows"][0]["value"] == "позиция 4"
    assert item["fipi_block_attributes"]["data-custom"] == "source-value"
    assert payload["subjects"]["math-basic"]["q-meta"]["fipi_info_rows"] == item["fipi_info_rows"]



def test_importer_disambiguates_math_profile_kes_by_official_response_type(tmp_path):
    import json
    from scripts.import_fipi_bank import _auto_classify_unique_kes_positions

    source_url = "https://doc.fipi.ru/ege/demoversii-specifikacii-kodifikatory/2027/ma_11_2027.zip"
    structure_path = tmp_path / "math-profile-structure.json"
    structure_path.write_text(json.dumps({
        "subjects": {
            "math-profile": {
                "exam_numbers": [
                    {
                        "exam_number": 1,
                        "title": "Планиметрия",
                        "topics": ["Плоские геометрические фигуры"],
                        "part": 1,
                        "answer_type": "short",
                        "kes_codes": ["7.1"],
                        "kes_codes_source_url": source_url,
                    },
                    {
                        "exam_number": 17,
                        "title": "Планиметрия",
                        "topics": ["Плоские геометрические фигуры"],
                        "part": 2,
                        "answer_type": "extended",
                        "kes_codes": ["7.1"],
                        "kes_codes_source_url": source_url,
                    },
                ]
            }
        }
    }), encoding="utf-8")
    tasks = [
        {"qid": "SHORT", "answer_type": "Краткий ответ", "kes": ["7.1"]},
        {"qid": "EXTENDED", "answer_type": "Развернутый ответ", "kes": ["7.1"]},
        {"qid": "UNKNOWN", "answer_type": "", "kes": ["7.1"]},
    ]

    result = _auto_classify_unique_kes_positions(tasks, "math-profile", structure_path)

    assert result["SHORT"]["exam_number"] == 1
    assert result["EXTENDED"]["exam_number"] == 17
    assert "UNKNOWN" not in result


def test_unique_kes_classifier_ignores_codes_embedded_in_topic_text(tmp_path):
    import json
    from scripts.import_fipi_bank import _auto_classify_unique_kes_positions

    path = tmp_path / "structure.json"
    path.write_text(json.dumps({
        "subjects": {"sample": {"exam_numbers": [
            {"exam_number": 1, "title": "Topic 1.2", "topics": ["KES 1.2"], "answer_type": "short"}
        ]}}
    }), encoding="utf-8")
    result = _auto_classify_unique_kes_positions(
        [{"qid": "Q1", "kes": ["1.2"], "answer_type": "Краткий ответ"}],
        "sample",
        path,
    )
    assert result == {}


def test_unique_kes_classifier_requires_official_provenance(tmp_path):
    import json
    from scripts.import_fipi_bank import _auto_classify_unique_kes_positions

    path = tmp_path / "structure.json"
    path.write_text(json.dumps({
        "subjects": {"sample": {"exam_numbers": [
            {"exam_number": 1, "title": "Topic", "kes_codes": ["1.2"],
             "kes_codes_source_url": "https://example.org/codifier", "answer_type": "short"}
        ]}}
    }), encoding="utf-8")
    result = _auto_classify_unique_kes_positions(
        [{"qid": "Q1", "kes": ["1.2"], "answer_type": "Краткий ответ"}],
        "sample",
        path,
    )
    assert result == {}


def test_unique_kes_classifier_rejects_answer_type_mismatch(tmp_path):
    import json
    from scripts.import_fipi_bank import _auto_classify_unique_kes_positions

    path = tmp_path / "structure.json"
    path.write_text(json.dumps({
        "subjects": {"sample": {"exam_numbers": [
            {"exam_number": 1, "title": "Topic", "kes_codes": ["1.2"],
             "kes_codes_source_url": "https://fipi.ru/codifier", "answer_type": "short"}
        ]}}
    }), encoding="utf-8")
    result = _auto_classify_unique_kes_positions(
        [{"qid": "Q1", "kes": ["1.2"], "answer_type": "Развернутый ответ"}],
        "sample",
        path,
    )
    assert result == {}


def test_math_specification_evidence_maps_only_unique_complete_kes(tmp_path):
    import json
    from scripts.import_fipi_bank import _auto_classify_specification_kes_positions

    structure_path = tmp_path / "structure.json"
    structure_path.write_text(json.dumps({
        "subjects": {"math-basic": {"exam_numbers": [
            {"exam_number": 1, "title": "Вычисления", "answer_type": "short", "part": 1},
            {"exam_number": 2, "title": "Задачи", "answer_type": "short", "part": 1},
        ]}}
    }), encoding="utf-8")
    evidence_path = tmp_path / "position_evidence_report.json"
    evidence_path.write_text(json.dumps({
        "exam_year": 2027,
        "purpose": "evidence_only_no_open_bank_qid_classification",
        "documents": [{
            "subject": "math-basic",
            "file": "МА-11_спецификация.pdf",
            "archive_url": "https://doc.fipi.ru/ege/demoversii-specifikacii-kodifikatory/2027/ma_11_2027.zip",
            "archive_sha256": "a" * 64,
            "pdf_sha256": "b" * 64,
            "official_exam_plan": [
                {"exam_number": number, "content_codes": [1.1] if number == 1 else [1.2] if number == 2 else []}
                for number in range(1, 22)
            ],
            "exam_plan_validation": {
                "expected_positions": 21,
                "numbers_complete": True,
                "duplicate_numbers": [],
                "missing_numbers": [],
            },
        }],
    }), encoding="utf-8")

    result = _auto_classify_specification_kes_positions(
        [
            {"qid": "UNIQUE", "kes": ["1.1"], "answer_type": "Краткий ответ"},
            {"qid": "MISSING", "kes": ["9.9"], "answer_type": "Краткий ответ"},
            {"qid": "CONFLICT", "kes": ["1.1", "1.2"], "answer_type": "Краткий ответ"},
        ],
        "math-basic",
        evidence_path,
        structure_path,
    )
    assert result["UNIQUE"]["exam_number"] == 1
    assert result["UNIQUE"]["classification_method"] == "official_math_specification_task_form"
    assert "MISSING" not in result
    assert "CONFLICT" not in result


def test_math_specification_evidence_rejects_incomplete_or_wrong_year_report(tmp_path):
    import json
    from scripts.import_fipi_bank import _auto_classify_specification_kes_positions

    evidence_path = tmp_path / "position_evidence_report.json"
    evidence_path.write_text(json.dumps({
        "exam_year": 2026,
        "purpose": "evidence_only_no_open_bank_qid_classification",
        "documents": [{
            "subject": "math-basic",
            "file": "specification.pdf",
            "official_exam_plan": [{"exam_number": 1, "content_codes": [1.1]}],
            "exam_plan_validation": {
                "numbers_complete": True,
                "duplicate_numbers": [],
                "missing_numbers": [],
            },
        }],
    }), encoding="utf-8")
    assert _auto_classify_specification_kes_positions(
        [{"qid": "Q1", "kes": ["1.1"], "answer_type": "Краткий ответ"}],
        "math-basic",
        evidence_path,
    ) == {}


def test_russian_task_16_and_17_kes_remain_distinct():
    from scripts.import_fipi_bank import _auto_classify_unique_kes_positions

    result = _auto_classify_unique_kes_positions(
        [
            {"qid": "RUS-16-UNIQUE", "kes": ["3.8.4"], "answer_type": "Краткий ответ"},
            {"qid": "RUS-17", "kes": ["3.8.5"], "answer_type": "Краткий ответ"},
            {"qid": "RUS-AMBIGUOUS", "kes": ["3.8.7"], "answer_type": "Краткий ответ"},
        ],
        "russian",
    )
    assert result["RUS-16-UNIQUE"]["exam_number"] == 16
    assert result["RUS-17"]["exam_number"] == 17
    assert "RUS-AMBIGUOUS" not in result


def test_review_reason_distinguishes_missing_and_ambiguous_kes(tmp_path):
    import json
    from scripts.import_fipi_bank import _classification_review_reason

    path = tmp_path / "structure.json"
    path.write_text(json.dumps({
        "subjects": {"sample": {"exam_numbers": [
            {"exam_number": 1, "kes_codes": ["1.2"], "kes_codes_source_url": "https://fipi.ru/spec"},
            {"exam_number": 2, "kes_codes": ["1.2"], "kes_codes_source_url": "https://doc.fipi.ru/spec"},
            {"exam_number": 3, "kes_codes": ["2.1"], "kes_codes_source_url": "https://fipi.ru/spec"},
        ]}}
    }), encoding="utf-8")

    assert _classification_review_reason({"kes": []}, "sample", path) == "missing_kes_metadata"
    assert _classification_review_reason({"kes": ["9.9"]}, "sample", path) == "kes_not_in_official_mapping"
    assert _classification_review_reason({"kes": ["1.2"]}, "sample", path) == "kes_maps_to_multiple_positions"
    assert _classification_review_reason({"kes": ["2.1"]}, "sample", path) == "no_verified_unique_mapping"


def test_review_reason_detects_conflicting_kes_codes(tmp_path):
    import json
    from scripts.import_fipi_bank import _classification_review_reason

    path = tmp_path / "structure.json"
    path.write_text(json.dumps({
        "subjects": {"sample": {"exam_numbers": [
            {"exam_number": 1, "kes_codes": ["1.1"], "kes_codes_source_url": "https://fipi.ru/spec"},
            {"exam_number": 2, "kes_codes": ["1.2"], "kes_codes_source_url": "https://fipi.ru/spec"},
        ]}}
    }), encoding="utf-8")

    assert _classification_review_reason(
        {"kes": ["1.1", "1.2"]}, "sample", path
    ) == "kes_codes_point_to_different_positions"


def test_review_reason_rejects_non_official_kes_sources(tmp_path):
    import json
    from scripts.import_fipi_bank import _classification_review_reason

    path = tmp_path / "structure.json"
    path.write_text(json.dumps({
        "subjects": {"sample": {"exam_numbers": [
            {"exam_number": 1, "kes_codes": ["1.1"], "kes_codes_source_url": "https://example.org/spec"},
        ]}}
    }), encoding="utf-8")

    assert _classification_review_reason({"kes": ["1.1"]}, "sample", path) == "official_kes_mapping_unavailable"
