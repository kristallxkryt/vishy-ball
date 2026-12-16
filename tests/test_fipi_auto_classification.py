from __future__ import annotations

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load_module(name: str, relative_path: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / relative_path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


classifier = load_module("auto_classify_fipi", "scripts/auto_classify_fipi.py")
importer = load_module("import_fipi_bank", "scripts/import_fipi_bank.py")


def test_classifier_accepts_only_unique_official_kes_code():
    allowed = {4: ["4.1 Орфоэпические нормы", "Постановка ударения"]}
    entry, status = classifier.classify_item(
        {"kes": ["4.1 Орфоэпические нормы"]}, allowed
    )
    assert status == "auto_classified"
    assert entry["exam_number"] == 4
    assert entry["validation_status"] == "auto_accepted_by_rule"
    assert entry["answer_key_verified"] is False
    assert entry["task_semantic_validation"] == "not_performed"



def test_classifier_uses_canonical_exam_position_title():
    allowed = {
        4: [
            "4.1 Орфоэпические нормы",
            "4.2 Постановка ударения",
        ]
    }
    entry, status = classifier.classify_item(
        {"kes": ["4.1 Орфоэпические нормы"]},
        allowed,
        {4: "Нормы ударения и орфоэпии"},
    )
    assert status == "auto_classified"
    assert entry["topic"] == "Нормы ударения и орфоэпии"



def test_classifier_uses_explicit_russian_specification_kes_mapping():
    structure = json.loads(
        (ROOT / "data/bank/exam_structure_2027.json").read_text(encoding="utf-8")
    )
    allowed = classifier.official_topics(structure, "russian")
    titles = classifier.official_titles(structure, "russian")
    entry, status = classifier.classify_item(
        {"kes": ["3.8.6 Знаки препинания в предложениях с вводными конструкциями"]},
        allowed,
        titles,
    )
    assert status == "auto_classified"
    assert entry["exam_number"] == 18
    assert "вводных" in entry["topic"].lower()


def test_classifier_rejects_missing_kes():
    entry, status = classifier.classify_item({"kes": []}, {4: ["4.1 Орфоэпические нормы"]})
    assert entry is None
    assert status == "missing_kes"


def test_classifier_rejects_ambiguous_kes_code():
    allowed = {
        4: ["4.1 Орфоэпические нормы"],
        5: ["4.1 Орфоэпические нормы"],
    }
    entry, status = classifier.classify_item(
        {"kes": ["4.1 Орфоэпические нормы"]}, allowed
    )
    assert entry is None
    assert status == "ambiguous_kes_code_position"


def test_importer_rejects_number_missing_from_official_structure(tmp_path):
    structure = {
        "subjects": {
            "demo": {
                "exam_numbers": [
                    {"exam_number": 1, "topics": ["Тема один"]}
                ]
            }
        }
    }
    mappings = {
        "subjects": {
            "demo": {
                "Q1": {
                    "exam_number": 2,
                    "topic": "Тема два",
                    "source_url": "https://fipi.ru/example",
                    "classification_method": "unique_official_kes_code_position",
                    "validation_status": "auto_accepted_by_rule",
                }
            }
        }
    }
    structure_path = tmp_path / "structure.json"
    mappings_path = tmp_path / "mappings.json"
    structure_path.write_text(json.dumps(structure), encoding="utf-8")
    mappings_path.write_text(json.dumps(mappings), encoding="utf-8")
    assert importer._load_classifications(mappings_path, "demo", structure_path) == {}


def test_importer_rejects_topic_assigned_to_wrong_number(tmp_path):
    structure = {
        "subjects": {
            "demo": {
                "exam_numbers": [
                    {"exam_number": 1, "topics": ["Тема один"]},
                    {"exam_number": 2, "topics": ["Тема два"]},
                ]
            }
        }
    }
    mappings = {
        "subjects": {
            "demo": {
                "Q1": {
                    "exam_number": 1,
                    "topic": "Тема два",
                    "source_url": "https://fipi.ru/example",
                    "classification_method": "unique_official_kes_code_position",
                    "validation_status": "auto_accepted_by_rule",
                }
            }
        }
    }
    structure_path = tmp_path / "structure.json"
    mappings_path = tmp_path / "mappings.json"
    structure_path.write_text(json.dumps(structure), encoding="utf-8")
    mappings_path.write_text(json.dumps(mappings), encoding="utf-8")
    assert importer._load_classifications(mappings_path, "demo", structure_path) == {}


def test_importer_rejects_legacy_mapping_without_provenance(tmp_path):
    structure = {
        "subjects": {
            "demo": {"exam_numbers": [{"exam_number": 1, "topics": ["Тема один"]}]}
        }
    }
    mappings = {
        "subjects": {
            "demo": {
                "Q1": {
                    "exam_number": 1,
                    "topic": "Тема один",
                    "source_url": "https://fipi.ru/example",
                }
            }
        }
    }
    structure_path = tmp_path / "structure.json"
    mappings_path = tmp_path / "mappings.json"
    structure_path.write_text(json.dumps(structure), encoding="utf-8")
    mappings_path.write_text(json.dumps(mappings), encoding="utf-8")
    assert importer._load_classifications(mappings_path, "demo", structure_path) == {}


def test_importer_accepts_explicit_auto_accepted_mapping(tmp_path):
    structure = {
        "subjects": {
            "demo": {"exam_numbers": [{"exam_number": 1, "topics": ["Тема один"]}]}
        }
    }
    mappings = {
        "subjects": {
            "demo": {
                "Q1": {
                    "exam_number": 1,
                    "topic": "Тема один",
                    "source_url": "https://fipi.ru/example",
                    "classification_method": "unique_official_kes_code_position",
                    "validation_status": "auto_accepted_by_rule",
                }
            }
        }
    }
    structure_path = tmp_path / "structure.json"
    mappings_path = tmp_path / "mappings.json"
    structure_path.write_text(json.dumps(structure), encoding="utf-8")
    mappings_path.write_text(json.dumps(mappings), encoding="utf-8")
    loaded = importer._load_classifications(mappings_path, "demo", structure_path)
    assert loaded["Q1"]["exam_number"] == 1



def test_classifier_rejects_detected_position_not_in_structure():
    entry, status = classifier.classify_item(
        {
            "parser_detected_exam_number": 99,
            "kes": ["4.1 Орфоэпические нормы"],
        },
        {4: ["4.1 Орфоэпические нормы"]},
    )
    assert entry is None
    assert status == "invalid_detected_exam_number"



def test_unresolved_classification_gets_ranked_human_suggestions_only():
    structure = {
        "subjects": {
            "demo": {
                "exam_numbers": [
                    {"exam_number": 2, "title": "Алгебра логики", "topics": ["2.1 Алгебра логики", "Таблицы истинности"]},
                    {"exam_number": 3, "title": "Графики функций", "topics": ["Производная"]},
                ]
            }
        }
    }
    ranked = classifier.suggest_candidates(
        {"kes": ["Алгебра логики и таблицы истинности"]},
        structure,
        "demo",
    )
    assert ranked
    assert ranked[0]["exam_number"] == 2
    assert "matched_terms" in ranked[0]



def test_question_text_fallback_only_suggests_and_never_auto_classifies():
    item = {
        "kes": [],
        "question": "Алгебра логики и таблицы истинности.",
    }
    allowed = {2: ["2.1 Алгебра логики", "Таблицы истинности"]}
    entry, status = classifier.classify_item(item, allowed)
    assert entry is None
    assert status == "missing_kes"
    structure = {
        "subjects": {
            "demo": {
                "exam_numbers": [
                    {"exam_number": 2, "title": "Алгебра логики", "topics": ["2.1 Алгебра логики", "Таблицы истинности"]},
                    {"exam_number": 3, "title": "Графики функций", "topics": ["Производная"]},
                ]
            }
        }
    }
    ranked = classifier.suggest_candidates(item, structure, "demo")
    assert ranked
    assert ranked[0]["exam_number"] == 2
    assert ranked[0]["evidence_source"] == "question_text_fallback"



def test_oral_qids_are_identified_separately_from_written_bank():
    oral = {
        "english": {
            "SPEAK-1": {
                "oral_task_number": 3,
                "topic": "Монологическое описание фотографии",
            }
        }
    }
    entry = classifier.get_oral_entry(oral, "english", "SPEAK-1")
    assert entry["oral_task_number"] == 3
    assert classifier.get_oral_entry(oral, "english", "WRITTEN-1") is None
    assert classifier.get_oral_entry(oral, "russian", "SPEAK-1") is None



def test_question_text_fallback_is_used_when_kes_has_no_candidate():
    item = {
        "kes": ["Неизвестный термин без совпадений"],
        "question": "Алгебра логики и таблицы истинности.",
    }
    structure = {
        "subjects": {
            "demo": {
                "exam_numbers": [
                    {"exam_number": 2, "title": "Алгебра логики", "topics": ["2.1 Алгебра логики", "Таблицы истинности"]},
                    {"exam_number": 3, "title": "Графики функций", "topics": ["Производная"]},
                ]
            }
        }
    }
    ranked = classifier.suggest_candidates(item, structure, "demo")
    assert ranked
    assert ranked[0]["exam_number"] == 2
    assert ranked[0]["evidence_source"] == "question_text_fallback"



def test_math_domain_hints_rank_official_geometry_position():
    item = {
        "kes": ["Неизвестный код без совпадений"],
        "question": "В треугольнике ABC найдите площадь фигуры.",
    }
    structure = {
        "subjects": {
            "math-basic": {
                "exam_numbers": [
                    {"exam_number": 9, "title": "Планиметрия", "topics": ["Плоские геометрические фигуры"]},
                    {"exam_number": 11, "title": "Стереометрия", "topics": ["Пространственные фигуры"]},
                ]
            }
        }
    }
    ranked = classifier.suggest_candidates(item, structure, "math-basic")
    assert ranked
    assert ranked[0]["exam_number"] == 9
    assert ranked[0]["evidence_source"] == "question_text_fallback"



def test_new_subject_domain_hints_cover_history_biology_chemistry_informatics_and_social_studies():
    examples = {
        "history": "В каком году произошла битва и кто командовал войском?",
        "biology": "Определите генотип потомства при моногибридном скрещивании.",
        "chemistry": "Определите степень окисления серы в соединении.",
        "informatics": "Обработайте числовую последовательность и выполните сортировку.",
        "social-studies": "Как изменятся спрос и предложение на рынке?",
    }
    for subject, question in examples.items():
        hints = classifier.domain_hint_tokens(subject, question)
        assert len(hints) >= 2, subject



def test_additional_domain_hints_cover_russian_literature_math_and_physics():
    examples = {
        "math-basic": "Вычислите значение выражения с логарифмами и корнями.",
        "math-profile": "Решите уравнение с параметром.",
        "physics": "Определите период механических колебаний маятника.",
        "literature": "Определите размер стихотворения и особенности рифмовки.",
        "russian": "Укажите слово с нарушением нормы ударения.",
    }
    for subject, question in examples.items():
        assert classifier.domain_hint_tokens(subject, question), subject



def test_dry_run_reports_classified_and_suggested_tasks_by_exam_position(tmp_path, monkeypatch):
    import sys

    input_dir = tmp_path / "queues"
    input_dir.mkdir()
    structure_path = tmp_path / "structure.json"
    oral_path = tmp_path / "oral.json"
    output_path = tmp_path / "auto.json"
    structure = {
        "subjects": {
            "demo": {
                "exam_numbers": [
                    {"exam_number": 2, "title": "Алгебра логики", "topics": ["2.1 Алгебра логики", "Таблицы истинности"]},
                    {"exam_number": 3, "title": "Графики функций", "topics": ["Производная"]},
                ]
            }
        }
    }
    queue = {
        "subject_code": "demo",
        "items": [
            {"qid": "Q1", "guid": "G1", "kes": ["2.1 Алгебра логики"]},
            {"qid": "Q2", "guid": "G2", "kes": ["Неизвестный код"], "question": "Таблицы истинности"},
        ],
    }
    structure_path.write_text(json.dumps(structure), encoding="utf-8")
    oral_path.write_text(json.dumps({"subjects": {}}), encoding="utf-8")
    (input_dir / "demo_review_queue.json").write_text(json.dumps(queue), encoding="utf-8")
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "auto_classify_fipi.py",
            "--input-dir", str(input_dir),
            "--structure", str(structure_path),
            "--oral-classifications", str(oral_path),
            "--output", str(output_path),
        ],
    )
    assert classifier.main() == 0
    result = json.loads(output_path.read_text(encoding="utf-8"))
    by_position = result["statistics"]["demo"]["by_exam_number"]
    assert by_position["2"]["auto_classified"] == 1
    assert by_position["2"]["top_suggestion"] == 1


def test_importer_auto_accepts_explicit_fipi_page_position(tmp_path):
    structure = {
        "subjects": {
            "demo": {
                "exam_numbers": [
                    {"exam_number": 1, "topics": ["Тема один"]}
                ]
            }
        }
    }
    structure_path = tmp_path / "structure.json"
    structure_path.write_text(json.dumps(structure), encoding="utf-8")
    tasks = [{
        "qid": "Q1",
        "exam_number": 1,
        "exam_number_source": "fipi_info_table:номер задания в ким",
        "kes": [],
    }]
    result = importer._auto_classify_official_page_positions(
        tasks, "demo", structure_path
    )
    assert result["Q1"]["exam_number"] == 1
    assert result["Q1"]["topic"] == "Тема один"
    assert result["Q1"]["classification_method"] == "official_fipi_page_position"


def test_importer_does_not_infer_position_from_kes_without_explicit_metadata(tmp_path):
    structure = {
        "subjects": {
            "demo": {
                "exam_numbers": [
                    {"exam_number": 1, "topics": ["Тема один"]}
                ]
            }
        }
    }
    structure_path = tmp_path / "structure.json"
    structure_path.write_text(json.dumps(structure), encoding="utf-8")
    tasks = [{
        "qid": "Q1",
        "exam_number": None,
        "exam_number_source": None,
        "kes": ["1.1"],
    }]
    assert importer._auto_classify_official_page_positions(
        tasks, "demo", structure_path
    ) == {}


def test_importer_rejects_explicit_position_outside_official_structure(tmp_path):
    structure = {
        "subjects": {
            "demo": {
                "exam_numbers": [
                    {"exam_number": 1, "topics": ["Тема один"]}
                ]
            }
        }
    }
    structure_path = tmp_path / "structure.json"
    structure_path.write_text(json.dumps(structure), encoding="utf-8")
    tasks = [{
        "qid": "Q1",
        "exam_number": 99,
        "exam_number_source": "fipi_page_attribute:data-exam-number",
        "kes": ["1.1"],
    }]
    assert importer._auto_classify_official_page_positions(
        tasks, "demo", structure_path
    ) == {}



def test_literature_specification_task_form_classifies_only_explicit_forms():
    allowed = {
        4: ["Анализ эпического, лиро-эпического или драматического произведения"],
        5: ["Сопоставление эпического, лиро-эпического или драматического произведения"],
        9: ["Анализ лирического произведения"],
        10: ["Сопоставление лирического произведения"],
        11: ["Сочинение на одну из пяти литературных тем"],
    }
    titles = {
        number: topics[0]
        for number, topics in allowed.items()
    }

    essay = classifier.classify_literature_specification_form(
        {"answer_type": "Развернутый альтернативный", "kes": [], "question": "Пять тем сочинения."},
        allowed,
        titles,
    )
    assert essay["exam_number"] == 11

    prose_compare = classifier.classify_literature_specification_form(
        {
            "answer_type": "Развернутый ответ",
            "kes": ["10 Ф.М. Достоевский. Роман «Преступление и наказание»"],
            "question": "С каким произведением можно сопоставить приведённый фрагмент романа?",
        },
        allowed,
        titles,
    )
    assert prose_compare["exam_number"] == 5

    poetry_compare = classifier.classify_literature_specification_form(
        {
            "answer_type": "Развернутый ответ",
            "kes": ["40 Поэзия о Великой Отечественной войне"],
            "question": "С каким стихотворением можно сопоставить данный текст?",
        },
        allowed,
        titles,
    )
    assert poetry_compare["exam_number"] == 10

    prose_analysis = classifier.classify_literature_specification_form(
        {
            "answer_type": "Развернутый ответ",
            "kes": ["1 А.Н. Островский. Драма «Гроза»"],
            "question": "Дайте рекомендации актёру. (С опорой на текст произведения)",
        },
        allowed,
        titles,
    )
    assert prose_analysis["exam_number"] == 4

    poetry_analysis = classifier.classify_literature_specification_form(
        {
            "answer_type": "Развернутый ответ",
            "kes": ["4 Ф.И. Тютчев. Стихотворения"],
            "question": "Проанализируйте текст. (С опорой на текст произведения)",
        },
        allowed,
        titles,
    )
    assert poetry_analysis["exam_number"] == 9

    # A generic essay topic must not be mistaken for prose-analysis task 4.
    ambiguous_essay = classifier.classify_literature_specification_form(
        {
            "answer_type": "Развернутый ответ",
            "kes": ["52 Авторы прозаических произведений"],
            "question": "Тема духовного богатства личности в литературе XX века.",
        },
        allowed,
        titles,
    )
    assert ambiguous_essay is None


def test_literature_task_form_is_used_by_subject_aware_classifier():
    allowed = {
        11: ["Сочинение на одну из пяти литературных тем"],
    }
    titles = {11: allowed[11][0]}
    entry, status = classifier.classify_item(
        {
            "answer_type": "Развернутый альтернативный",
            "kes": [],
            "question": "Выберите одну из пяти тем сочинения.",
        },
        allowed,
        titles,
        "literature",
    )
    assert status == "auto_classified_literature_specification"
    assert entry["exam_number"] == 11
    assert entry["classification_method"] == "official_literature_specification_task_form"



def test_importer_accepts_official_literature_specification_task_form(tmp_path):
    structure_path = tmp_path / "structure.json"
    mappings_path = tmp_path / "mappings.json"
    structure_path.write_text(json.dumps({
        "subjects": {
            "literature": {
                "exam_numbers": [{
                    "exam_number": 10,
                    "title": "Сопоставление лирического произведения",
                    "topics": ["Сопоставление стихотворений"],
                }]
            }
        }
    }), encoding="utf-8")
    mappings_path.write_text(json.dumps({
        "subjects": {
            "literature": {
                "Q-LIT-10": {
                    "exam_number": 10,
                    "topic": "Сопоставление лирического произведения",
                    "source_url": "https://doc.fipi.ru/ege/demoversii-specifikacii-kodifikatory/2027/li_11_2027.zip",
                    "classification_method": "official_literature_specification_task_form",
                    "validation_status": "auto_accepted_by_rule",
                }
            }
        }
    }), encoding="utf-8")

    loaded = importer._load_classifications(mappings_path, "literature", structure_path)
    assert loaded["Q-LIT-10"]["exam_number"] == 10



def test_math_basic_specification_task_form_classifies_only_explicit_forms():
    allowed = {
        5: ["Вероятность"],
        7: ["Функции и производная"],
        17: ["Уравнения"],
    }
    titles = {number: topics[0] for number, topics in allowed.items()}

    probability = classifier.classify_math_basic_task_form(
        {
            "answer_type": "Краткий ответ",
            "question": "Найдите вероятность того, что событие произойдёт.",
        },
        allowed,
        titles,
    )
    assert probability["exam_number"] == 5

    equation = classifier.classify_math_basic_task_form(
        {
            "answer_type": "Краткий ответ",
            "question": "Найдите корень уравнения 3x - 8 = 5.",
        },
        allowed,
        titles,
    )
    assert equation["exam_number"] == 17

    derivative = classifier.classify_math_basic_task_form(
        {
            "answer_type": "Краткий ответ",
            "question": "Найдите значение производной по графику функции и касательной.",
        },
        allowed,
        titles,
    )
    assert derivative["exam_number"] == 7

    vague = classifier.classify_math_basic_task_form(
        {"answer_type": "Краткий ответ", "question": "Найдите значение выражения."},
        allowed,
        titles,
    )
    assert vague is None

    extended = classifier.classify_math_basic_task_form(
        {"answer_type": "Развернутый ответ", "question": "Найдите вероятность события."},
        allowed,
        titles,
    )
    assert extended is None


def test_subject_aware_classifier_uses_basic_math_specification_rule():
    allowed = {5: ["Вероятность"]}
    entry, status = classifier.classify_item(
        {
            "answer_type": "Краткий ответ",
            "question": "Найдите вероятность того, что событие произойдёт.",
            "kes": [],
        },
        allowed,
        {5: "Вероятность"},
        "math-basic",
    )
    assert status == "auto_classified_math_basic_specification"
    assert entry["exam_number"] == 5
    assert entry["classification_method"] == "official_math_basic_specification_task_form"


def test_importer_accepts_official_basic_math_specification_task_form(tmp_path):
    structure_path = tmp_path / "structure.json"
    mappings_path = tmp_path / "mappings.json"
    structure_path.write_text(json.dumps({
        "subjects": {
            "math-basic": {
                "exam_numbers": [{
                    "exam_number": 17,
                    "title": "Уравнения",
                    "topics": ["Рациональные и иррациональные уравнения"],
                }]
            }
        }
    }), encoding="utf-8")
    mappings_path.write_text(json.dumps({
        "subjects": {
            "math-basic": {
                "Q-MATH-17": {
                    "exam_number": 17,
                    "topic": "Уравнения",
                    "source_url": "https://doc.fipi.ru/ege/demoversii-specifikacii-kodifikatory/2027/ma_11_2027.zip",
                    "classification_method": "official_math_basic_specification_task_form",
                    "validation_status": "auto_accepted_by_rule",
                }
            }
        }
    }), encoding="utf-8")

    loaded = importer._load_classifications(mappings_path, "math-basic", structure_path)
    assert loaded["Q-MATH-17"]["exam_number"] == 17



def test_math_profile_answer_type_disambiguates_official_kes_positions():
    structure = json.loads(
        (ROOT / "data/bank/exam_structure_2027.json").read_text(encoding="utf-8")
    )
    allowed = classifier.official_topics(structure, "math-profile")
    titles = classifier.official_titles(structure, "math-profile")

    cases = [
        ("7.1", "Краткий ответ", 1),
        ("7.1", "Развернутый ответ", 17),
        ("7.3", "Краткий ответ", 3),
        ("7.3", "Развернутый ответ", 14),
        ("7.5", "Краткий ответ", 2),
        ("2.10", "Развернутый ответ", 18),
        ("2.4", "Краткий ответ", 6),
    ]
    for code, answer_type, expected in cases:
        entry, status = classifier.classify_item(
            {"kes": [code], "answer_type": answer_type},
            allowed,
            titles,
            "math-profile",
        )
        assert status == "auto_classified"
        assert entry["exam_number"] == expected

    # Extended equation positions 13 and 15 remain ambiguous by design.
    entry, status = classifier.classify_item(
        {"kes": ["2.4"], "answer_type": "Развернутый ответ"},
        allowed,
        titles,
        "math-profile",
    )
    assert entry is None
    assert status == "ambiguous_kes_code_position"



def test_biology_specification_rules_classify_distinctive_task_forms():
    cases = [
        ({"question": "Определите генотип потомства при моногибридном скрещивании гетерозигот.", "answer_type": "Краткий ответ"}, 4),
        ({"question": "Какой метод биологического исследования использовали для изучения клеток под микроскопом?", "answer_type": "Краткий ответ"}, 2),
        ({"question": "По графику изменения показателей в эксперименте сделайте вывод о влиянии фактора.", "answer_type": "Краткий ответ"}, 21),
        ({"question": "В молекуле ДНК аденин составляет 20%. Определите процент гуанина.", "answer_type": "Краткий ответ"}, 3),
    ]
    allowed = {n: [f"Официальная позиция {n}"] for n in range(1, 29)}
    titles = {n: f"Позиция {n}" for n in allowed}
    for item, expected in cases:
        entry, status = classifier.classify_item(item, allowed, titles, "biology")
        assert status == "auto_classified_biology_specification"
        assert entry["exam_number"] == expected
        assert entry["validation_status"] == "auto_accepted_by_rule"


def test_biology_rules_leave_ambiguous_items_unclassified():
    allowed = {n: [f"Позиция {n}"] for n in range(1, 29)}
    entry, status = classifier.classify_item(
        {"question": "Опишите строение клетки.", "answer_type": "Краткий ответ"},
        allowed, {n: f"Позиция {n}" for n in allowed}, "biology"
    )
    assert entry is None
    assert status == "missing_kes"


def test_informatics_specification_rules_classify_distinctive_task_forms():
    cases = [
        ("Определите адрес сети по IP-адресу и маске подсети.", 10),
        ("Постройте таблицу истинности логического выражения.", 2),
        ("Переведите число из двоичной системы счисления в шестнадцатеричную.", 14),
        ("Определите объём изображения при заданном разрешении и глубине цвета.", 7),
        ("Выполните запрос к реляционной базе данных и выберите записи.", 3),
        ("Найдите количество путей в графе между вершинами.", 23),
    ]
    allowed = {n: [f"Позиция {n}"] for n in range(1, 28)}
    titles = {n: f"Позиция {n}" for n in allowed}
    for question, expected in cases:
        entry, status = classifier.classify_item(
            {"question": question, "answer_type": "Краткий ответ"},
            allowed, titles, "informatics"
        )
        assert status == "auto_classified_informatics_specification"
        assert entry["exam_number"] == expected


def test_russian_specification_rule_classifies_text_based_essay():
    allowed = {27: ["Сочинение на основе прочитанного текста"]}
    entry, status = classifier.classify_item(
        {
            "question": "Напишите сочинение по прочитанному тексту. Сформулируйте проблему и позицию автора.",
            "answer_type": "Развернутый ответ",
        },
        allowed, {27: "Сочинение на основе прочитанного текста"}, "russian"
    )
    assert status == "auto_classified_russian_specification"
    assert entry["exam_number"] == 27



def test_importer_accepts_new_official_subject_specific_specification_rules(tmp_path):
    cases = [
        (
            "biology", 4, "Генетические задачи и вероятности",
            "https://fipi.ru/ege/demoversii-specifikacii-kodifikatory",
            "official_biology_specification_task_form",
        ),
        (
            "informatics", 10, "Маска подсети и адресация компьютерных сетей",
            "https://fipi.ru/ege/demoversii-specifikacii-kodifikatory",
            "official_informatics_specification_task_form",
        ),
        (
            "russian", 27, "Сочинение на основе прочитанного текста",
            "https://fipi.ru/ege/demoversii-specifikacii-kodifikatory",
            "official_russian_specification_task_form",
        ),
        ("physics", 19, "Измерения и погрешности", "https://fipi.ru/ege/demoversii-specifikacii-kodifikatory", "official_physics_specification_task_form"),
        ("chemistry", 29, "ОВР: электронный баланс", "https://fipi.ru/ege/demoversii-specifikacii-kodifikatory", "official_chemistry_specification_task_form"),
        ("history", 22, "Аргументация по истории России", "https://fipi.ru/ege/demoversii-specifikacii-kodifikatory", "official_history_specification_task_form"),
        ("geography", 29, "Аргументация по географической проблеме", "https://fipi.ru/ege/demoversii-specifikacii-kodifikatory", "official_geography_specification_task_form"),
        ("social-studies", 24, "Сложный план", "https://fipi.ru/ege/demoversii-specifikacii-kodifikatory", "official_social_studies_specification_task_form"),
        ("english", 37, "Письменная речь: электронное письмо", "https://fipi.ru/ege/demoversii-specifikacii-kodifikatory", "official_language_writing_task_form"),
        ("math-profile", 18, "Уравнения, неравенства и параметры", "https://fipi.ru/ege/demoversii-specifikacii-kodifikatory", "official_math_profile_specification_task_form"),
    ]
    for subject, number, title, source_url, method in cases:
        structure_path = tmp_path / f"{subject}-structure.json"
        mappings_path = tmp_path / f"{subject}-mappings.json"
        structure_path.write_text(json.dumps({
            "subjects": {
                subject: {
                    "exam_numbers": [{
                        "exam_number": number,
                        "title": title,
                        "topics": ["Подтверждённая официальная тема"],
                    }]
                }
            }
        }), encoding="utf-8")
        mappings_path.write_text(json.dumps({
            "subjects": {
                subject: {
                    "Q1": {
                        "exam_number": number,
                        "topic": title,
                        "source_url": source_url,
                        "classification_method": method,
                        "validation_status": "auto_accepted_by_rule",
                    }
                }
            }
        }), encoding="utf-8")
        loaded = importer._load_classifications(mappings_path, subject, structure_path)
        assert loaded["Q1"]["exam_number"] == number
        assert loaded["Q1"]["classification_method"] == method



def test_biology_extended_genetics_is_not_misclassified_as_short_task_4():
    allowed = {n: [f"Официальная позиция {n}"] for n in range(1, 29)}
    titles = {n: f"Позиция {n}" for n in allowed}
    entry, status = classifier.classify_item(
        {
            "question": "Составьте схему скрещивания и определите генотипы родителей и потомства.",
            "answer_type": "Развернутый ответ",
        },
        allowed, titles, "biology"
    )
    assert status == "auto_classified_biology_specification"
    assert entry["exam_number"] == 28


def test_biology_short_genetics_remains_task_4():
    allowed = {n: [f"Официальная позиция {n}"] for n in range(1, 29)}
    titles = {n: f"Позиция {n}" for n in allowed}
    entry, status = classifier.classify_item(
        {
            "question": "Определите генотип потомства при моногибридном скрещивании гетерозигот.",
            "answer_type": "Краткий ответ",
        },
        allowed, titles, "biology"
    )
    assert status == "auto_classified_biology_specification"
    assert entry["exam_number"] == 4


def test_biology_extended_experiment_methodology_and_conclusion_positions():
    allowed = {n: [f"Официальная позиция {n}"] for n in range(1, 29)}
    titles = {n: f"Позиция {n}" for n in allowed}
    cases = [
        (
            "Сформулируйте цель исследования и гипотезу. Укажите независимую и зависимую переменные эксперимента.",
            22,
        ),
        (
            "По результатам эксперимента сформулируйте вывод и составьте прогноз.",
            23,
        ),
    ]
    for question, expected in cases:
        entry, status = classifier.classify_item(
            {"question": question, "answer_type": "Развернутый ответ"},
            allowed, titles, "biology"
        )
        assert status == "auto_classified_biology_specification"
        assert entry["exam_number"] == expected


def test_biology_genetics_without_answer_format_is_not_auto_classified():
    allowed = {n: [f"Официальная позиция {n}"] for n in range(1, 29)}
    entry, status = classifier.classify_item(
        {"question": "Определите генотип потомства при скрещивании."},
        allowed, {n: f"Позиция {n}" for n in allowed}, "biology"
    )
    assert entry is None



def test_informatics_additional_distinctive_2027_task_forms():
    cases = [
        ("Определите информационный объём сообщения, используя заданный алфавит.", 11),
        ("Вычислите количество информации по формуле Шеннона.", 8),
        ("По схеме информационной модели определите требуемое значение.", 1),
        ("Упростите логическое выражение, используя законы алгебры логики.", 15),
        ("Опишите принцип параллельных вычислений в многопроцессорной системе.", 22),
        ("Выполните кластеризацию данных и выберите подходящую модель.", 27),
        ("Проанализируйте ход исполнения алгоритма и определите состояние переменных.", 13),
    ]
    allowed = {n: [f"Официальная позиция {n}"] for n in range(1, 28)}
    titles = {n: f"Позиция {n}" for n in allowed}
    for question, expected in cases:
        entry, status = classifier.classify_item(
            {"question": question, "answer_type": "Краткий ответ"},
            allowed, titles, "informatics"
        )
        assert status == "auto_classified_informatics_specification"
        assert entry["exam_number"] == expected


def test_informatics_broad_algorithm_question_is_not_auto_classified():
    allowed = {n: [f"Официальная позиция {n}"] for n in range(1, 28)}
    entry, status = classifier.classify_item(
        {"question": "Определите результат выполнения программы.", "answer_type": "Краткий ответ"},
        allowed, {n: f"Позиция {n}" for n in allowed}, "informatics"
    )
    assert entry is None



def test_russian_punctuation_task_forms_are_distinguished_by_exact_prompt():
    allowed = {n: [f"Официальная позиция {n}"] for n in range(1, 28)}
    titles = {n: f"Позиция {n}" for n in allowed}
    cases = [
        ("Укажите знаки препинания при однородных членах предложения.", 16),
        ("Расставьте знаки препинания при обособленных членах предложения.", 17),
        ("Найдите вводные слова и обращения.", 18),
        ("Определите знаки препинания в сложном предложении с разными видами связи.", 20),
        ("Выполните пунктуационный анализ предложения.", 21),
        ("Укажите средства выразительности русского языка.", 22),
    ]
    for question, expected in cases:
        entry, status = classifier.classify_item(
            {"question": question, "answer_type": "Краткий ответ"},
            allowed, titles, "russian"
        )
        assert status == "auto_classified_russian_specification"
        assert entry["exam_number"] == expected


def test_physics_specific_measurement_and_experiment_positions():
    allowed = {n: [f"Официальная позиция {n}"] for n in range(1, 27)}
    titles = {n: f"Позиция {n}" for n in allowed}
    cases = [
        ("Определите абсолютную погрешность измерения и цену деления прибора.", "Краткий ответ", 19),
        ("Предложите эксперимент для измерения зависимости силы тока от напряжения и укажите оборудование.", "Краткий ответ", 20),
        ("Обоснуйте применимость модели материальной точки в данной задаче.", "Развернутый ответ", 26),
    ]
    for question, answer_type, expected in cases:
        entry, status = classifier.classify_item(
            {"question": question, "answer_type": answer_type},
            allowed, titles, "physics"
        )
        assert status == "auto_classified_physics_specification"
        assert entry["exam_number"] == expected


def test_chemistry_extended_response_task_forms():
    allowed = {n: [f"Официальная позиция {n}"] for n in range(1, 35)}
    titles = {n: f"Позиция {n}" for n in allowed}
    cases = [
        ("Составьте электронный баланс и расставьте коэффициенты в окислительно-восстановительной реакции.", 29),
        ("Составьте молекулярное, полное и сокращённое ионное уравнения реакции ионного обмена.", 30),
        ("Осуществите цепочку превращений органических веществ и напишите уравнения реакций.", 32),
        ("Установите молекулярную формулу органического вещества по массовым долям элементов.", 33),
    ]
    for question, expected in cases:
        entry, status = classifier.classify_item(
            {"question": question, "answer_type": "Развернутый ответ"},
            allowed, titles, "chemistry"
        )
        assert status == "auto_classified_chemistry_specification"
        assert entry["exam_number"] == expected


def test_history_extended_response_distinctive_task_forms():
    allowed = {n: [f"Официальная позиция {n}"] for n in range(1, 23)}
    titles = {n: f"Позиция {n}" for n in allowed}
    cases = [
        ("Приведите аргументы, подтверждающие особенности истории России в данный период.", 22),
        ("Сравните исторические события и процессы двух периодов.", 21),
        ("Раскройте смысл исторического понятия.", 20),
        ("Укажите причины и последствия исторического события.", 19),
    ]
    for question, expected in cases:
        entry, status = classifier.classify_item(
            {"question": question, "answer_type": "Развернутый ответ"},
            allowed, titles, "history"
        )
        assert status == "auto_classified_history_specification"
        assert entry["exam_number"] == expected


def test_geography_extended_response_distinctive_task_forms():
    allowed = {n: [f"Официальная позиция {n}"] for n in range(1, 30)}
    titles = {n: f"Позиция {n}" for n in allowed}
    cases = [
        ("Дайте определение географическому термину.", 22),
        ("Объясните значение географического явления для хозяйства.", 23),
        ("Сравните страны по статистическим показателям, используя таблицу.", 24),
        ("Сравните роль сельского хозяйства в экономиках двух стран.", 25),
        ("Объясните причины географического явления.", 26),
        ("Обоснуйте вывод по приведённым статистическим данным.", 27),
        ("Определите расстояние по карте с использованием масштаба.", 28),
        ("Приведите аргументы по географической проблеме природопользования.", 29),
    ]
    for question, expected in cases:
        entry, status = classifier.classify_item(
            {"question": question, "answer_type": "Развернутый ответ"},
            allowed, titles, "geography"
        )
        assert status == "auto_classified_geography_specification"
        assert entry["exam_number"] == expected


def test_social_studies_extended_response_distinctive_task_forms():
    allowed = {n: [f"Официальная позиция {n}"] for n in range(1, 26)}
    titles = {n: f"Позиция {n}" for n in allowed}
    cases = [
        ("Используя текст, найдите информацию о функциях государства.", 17),
        ("Раскройте смысл понятия и укажите его признаки и связь с другим понятием.", 18),
        ("Конкретизируйте признаки понятия примерами.", 19),
        ("Приведите аргументы в поддержку данного суждения.", 20),
        ("Проанализируйте график спроса и предложения.", 21),
        ("Решите ситуационную задачу и объясните ответ.", 22),
        ("Объясните положения Конституции РФ и законодательства.", 23),
        ("Составьте сложный план по теме.", 24),
        ("Обоснуйте позицию и приведите примеры.", 25),
    ]
    for question, expected in cases:
        entry, status = classifier.classify_item(
            {"question": question, "answer_type": "Развернутый ответ"},
            allowed, titles, "social-studies"
        )
        assert status == "auto_classified_social_studies_specification"
        assert entry["exam_number"] == expected


def test_informatics_generic_table_question_is_not_assigned_to_position_1():
    allowed = {n: [f"Официальная позиция {n}"] for n in range(1, 28)}
    entry, status = classifier.classify_item(
        {"question": "Используя таблицу, определите значение показателя.", "answer_type": "Краткий ответ"},
        allowed, {n: f"Позиция {n}" for n in allowed}, "informatics"
    )
    assert entry is None



def test_geography_generic_explanation_prompt_is_not_assigned_to_position_23():
    allowed = {n: [f"Официальная позиция {n}"] for n in range(1, 30)}
    entry, status = classifier.classify_item(
        {"question": "Объясните значение данного показателя.", "answer_type": "Развернутый ответ"},
        allowed, {n: f"Позиция {n}" for n in allowed}, "geography"
    )
    assert entry is None



def test_foreign_language_writing_tasks_are_classified_only_by_explicit_format():
    cases = [
        ("english", 38, "Write an essay and express your opinion on the statement.", "extended"),
        ("english", 37, "Write an email to your English-speaking friend.", "extended"),
        ("chinese", 28, "Напишите электронное сообщение другу.", "Развернутый ответ"),
        ("chinese", 29, "Напишите развернутое высказывание по предложенной теме.", "Развернутый ответ"),
    ]
    for subject, expected, question, answer_type in cases:
        allowed = {n: [f"Официальная позиция {n}"] for n in range(1, 39 if subject == "english" else 30)}
        titles = {n: f"Позиция {n}" for n in allowed}
        entry, status = classifier.classify_item(
            {"question": question, "answer_type": answer_type},
            allowed, titles, subject
        )
        assert status == "auto_classified_language_writing_specification"
        assert entry["exam_number"] == expected


def test_foreign_language_generic_prompt_is_not_assigned_a_writing_number():
    allowed = {n: [f"Официальная позиция {n}"] for n in range(1, 39)}
    entry, status = classifier.classify_item(
        {"question": "Answer the questions about the text.", "answer_type": "single_choice"},
        allowed, {n: f"Позиция {n}" for n in allowed}, "english"
    )
    assert entry is None



def test_russian_orthography_and_language_norms_positions_1_to_15():
    allowed = {n: [f"Официальная позиция {n}"] for n in range(1, 28)}
    titles = {n: f"Позиция {n}" for n in allowed}
    cases = [
        ("Определите логико-смысловые отношения между предложениями текста.", 1),
        ("Определите лексическое значение выделенного слова.", 2),
        ("Определите функциональный стиль текста.", 3),
        ("Поставьте ударение в указанных словах.", 4),
        ("Укажите пароним, который следует употребить в данном предложении.", 5),
        ("Найдите плеоназм и нарушение лексической сочетаемости.", 6),
        ("Найдите ошибку в образовании формы слова.", 7),
        ("Укажите нарушение синтаксической нормы.", 8),
        ("Определите правильное написание гласной в корне слова.", 9),
        ("Выберите правильное написание приставки и употребление ъ и ь.", 10),
        ("Определите правильное написание суффиксов.", 11),
        ("Определите правильное написание суффиксов и окончаний.", 12),
        ("Выберите правильное написание НЕ и НИ.", 13),
        ("Определите слитное, дефисное и раздельное написание слов.", 14),
        ("Выберите правильное написание Н и НН в словах.", 15),
    ]
    for question, expected in cases:
        entry, status = classifier.classify_item(
            {"question": question, "answer_type": "Краткий ответ"},
            allowed, titles, "russian"
        )
        assert status == "auto_classified_russian_specification"
        assert entry["exam_number"] == expected



def test_math_basic_inequality_and_proof_task_forms():
    allowed = {n: [f"Официальная позиция {n}"] for n in range(1, 22)}
    titles = {n: f"Позиция {n}" for n in allowed}
    cases = [
        ("Решите неравенство и укажите множество решений.", 18),
        ("Докажите, верно ли утверждение при заданных условиях.", 8),
    ]
    for question, expected in cases:
        entry, status = classifier.classify_item(
            {"question": question, "answer_type": "Краткий ответ"},
            allowed, titles, "math-basic"
        )
        assert status == "auto_classified_math_basic_specification"
        assert entry["exam_number"] == expected


def test_math_profile_extended_task_forms():
    allowed = {n: [f"Официальная позиция {n}"] for n in range(1, 20)}
    titles = {n: f"Позиция {n}" for n in allowed}
    cases = [
        ("При каких значениях параметра уравнение имеет два корня?", 18),
        ("Докажите утверждение о делимости натурального числа на 3.", 19),
        ("Рассчитайте размер ежемесячного платежа по кредиту.", 16),
        ("В правильной призме найдите угол между прямыми.", 14),
        ("В треугольнике найдите радиус описанной окружности.", 17),
    ]
    for question, expected in cases:
        entry, status = classifier.classify_item(
            {"question": question, "answer_type": "Развернутый ответ"},
            allowed, titles, "math-profile"
        )
        assert status == "auto_classified_math_profile_specification"
        assert entry["exam_number"] == expected



def test_task_form_rule_never_overrides_parser_detected_exam_number():
    allowed = {n: [f"Официальная позиция {n}"] for n in range(1, 29)}
    entry, status = classifier.classify_item(
        {
            "question": "Определите генотип потомства при моногибридном скрещивании гетерозигот.",
            "answer_type": "Краткий ответ",
            "parser_detected_exam_number": 5,
        },
        allowed, {n: f"Позиция {n}" for n in allowed}, "biology"
    )
    assert entry is None
    assert status == "missing_kes"


def test_unique_official_kes_position_takes_precedence_over_conflicting_task_form():
    allowed = {
        4: ["3.3 Моногибридное скрещивание"],
        6: ["3.4 Дигибридное скрещивание"],
    }
    entry, status = classifier.classify_item(
        {
            "question": "Определите генотип потомства при моногибридном скрещивании гетерозигот.",
            "answer_type": "Краткий ответ",
            "kes": ["3.4"],
        },
        allowed,
        {4: "Позиция 4", 6: "Позиция 6"},
        "biology",
    )
    assert status == "auto_classified"
    assert entry["exam_number"] == 6
    assert entry["classification_method"] == "unique_official_kes_code_position"
