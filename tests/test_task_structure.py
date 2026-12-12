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
