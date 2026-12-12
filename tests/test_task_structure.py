import sqlite3

import tasks_routes


def test_exam_structure_groups_numbers_then_topics(tmp_path, monkeypatch):
    database = tmp_path / "structure.db"
    with sqlite3.connect(database) as connection:
        connection.execute(
            "CREATE TABLE subjects (subject_code TEXT, name TEXT, is_active INTEGER)"
        )
        connection.execute(
            """CREATE TABLE tasks (
                subject_code TEXT,
                topic TEXT,
                exam_number INTEGER,
                is_active INTEGER
            )"""
        )
        connection.execute(
            "INSERT INTO subjects VALUES ('russian', 'Русский язык', 1)"
        )
        connection.executemany(
            "INSERT INTO tasks VALUES (?, ?, ?, 1)",
            [
                ("russian", "Пунктуация: однородные члены", 16),
                ("russian", "Пунктуация: сложное предложение", 16),
                ("russian", "Обособленные члены", 17),
                ("russian", "Без проверенной классификации", None),
                ("russian", "Неактивная тема", 18),
            ],
        )
        connection.execute(
            "UPDATE tasks SET is_active = 0 WHERE topic = 'Неактивная тема'"
        )

    monkeypatch.setattr(tasks_routes, "DB_PATH", database)
    monkeypatch.setattr(
        tasks_routes, "EXAM_STRUCTURE_PATH", tmp_path / "no-official-catalog.json"
    )
    result = tasks_routes.get_exam_structure("russian")

    assert result["total_tasks"] == 4
    assert result["total_exam_numbers"] == 2
    assert [item["exam_number"] for item in result["exam_numbers"]] == [16, 17]
    assert result["exam_numbers"][0]["task_count"] == 2
    assert [item["topic"] for item in result["exam_numbers"][0]["topics"]] == [
        "Пунктуация: однородные члены",
        "Пунктуация: сложное предложение",
    ]
    assert result["unclassified_topics"] == [
        {"topic": "Без проверенной классификации", "task_count": 1}
    ]


def test_exam_structure_rejects_unknown_subject(tmp_path, monkeypatch):
    from fastapi import HTTPException
    import pytest

    database = tmp_path / "empty.db"
    with sqlite3.connect(database) as connection:
        connection.execute(
            "CREATE TABLE subjects (subject_code TEXT, name TEXT, is_active INTEGER)"
        )
        connection.execute(
            """CREATE TABLE tasks (
                subject_code TEXT,
                topic TEXT,
                exam_number INTEGER,
                is_active INTEGER
            )"""
        )
    monkeypatch.setattr(tasks_routes, "DB_PATH", database)

    with pytest.raises(HTTPException) as error:
        tasks_routes.get_exam_structure("unknown")
    assert error.value.status_code == 404


def test_task_list_can_filter_by_exam_number_and_unclassified_group(tmp_path, monkeypatch):
    database = tmp_path / "task-filter.db"
    with sqlite3.connect(database) as connection:
        connection.execute(
            """CREATE TABLE tasks (
                id INTEGER PRIMARY KEY,
                subject_code TEXT,
                topic TEXT,
                question TEXT,
                difficulty TEXT,
                task_type TEXT,
                options_json TEXT,
                media_json TEXT,
                source TEXT,
                exam_number INTEGER,
                variant_label TEXT,
                is_active INTEGER
            )"""
        )
        connection.executemany(
            """INSERT INTO tasks VALUES (
                ?, 'russian', ?, ?, 'medium', 'text', '[]', '[]',
                'https://fipi.ru/', ?, ?, 1
            )""",
            [
                (1, "Пунктуация", "Задание 16", 16, "ФИПИ 1"),
                (2, "Пунктуация", "Задание 17", 17, "ФИПИ 2"),
                (3, "Дополнительная практика", "Без номера", None, "ФИПИ 3"),
            ],
        )

    monkeypatch.setattr(tasks_routes, "DB_PATH", database)
    numbered = tasks_routes.get_tasks(
        subject_code="russian", topic="Пунктуация",
        exam_number=16, limit=20, offset=0,
    )
    unclassified = tasks_routes.get_tasks(
        subject_code="russian", include_unclassified=True,
        limit=20, offset=0,
    )

    assert [task["id"] for task in numbered] == [1]
    assert [task["id"] for task in unclassified] == [3]


def test_exam_structure_includes_official_empty_topics(tmp_path, monkeypatch):
    import json

    database = tmp_path / "empty-catalog.db"
    with sqlite3.connect(database) as connection:
        connection.execute(
            "CREATE TABLE subjects (subject_code TEXT, name TEXT, is_active INTEGER)"
        )
        connection.execute(
            """CREATE TABLE tasks (
                subject_code TEXT,
                topic TEXT,
                exam_number INTEGER,
                is_active INTEGER
            )"""
        )
        connection.execute(
            "INSERT INTO subjects VALUES ('russian', 'Русский язык', 1)"
        )

    structure_file = tmp_path / "exam-structure.json"
    structure_file.write_text(json.dumps({
        "subjects": {
            "russian": {
                "exam_numbers": [
                    {
                        "exam_number": 16,
                        "title": "Пунктуация: однородные члены и сложные предложения",
                        "topics": ["Однородные члены предложения", "Сложное предложение"],
                    },
                    {
                        "exam_number": 17,
                        "title": "Обособление",
                        "topics": ["Причастные обороты"],
                    },
                ]
            }
        }
    }), encoding="utf-8")

    monkeypatch.setattr(tasks_routes, "DB_PATH", database)
    monkeypatch.setattr(tasks_routes, "EXAM_STRUCTURE_PATH", structure_file)
    result = tasks_routes.get_exam_structure("russian")

    assert result["total_tasks"] == 0
    assert result["total_exam_numbers"] == 2
    assert result["exam_numbers"][0]["title"].startswith("Пунктуация")
    assert result["exam_numbers"][0]["topics"] == [
        {"topic": "Однородные члены предложения", "task_count": 0, "is_catalog_topic": True},
        {"topic": "Сложное предложение", "task_count": 0, "is_catalog_topic": True},
    ]
