import sqlite3

import pytest

from scripts.reset_database import clear_database, get_row_counts


def make_database(path):
    with sqlite3.connect(path) as conn:
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("CREATE TABLE auth_users (id INTEGER PRIMARY KEY, username TEXT)")
        conn.execute(
            "CREATE TABLE auth_sessions (id INTEGER PRIMARY KEY, user_id INTEGER "
            "REFERENCES auth_users(id) ON DELETE CASCADE)"
        )
        conn.execute("CREATE TABLE tasks (id INTEGER PRIMARY KEY, question TEXT)")
        conn.execute("INSERT INTO auth_users VALUES (1, 'admin')")
        conn.execute("INSERT INTO auth_sessions VALUES (1, 1)")
        conn.execute("INSERT INTO tasks VALUES (1, 'sample')")


def test_reset_requires_explicit_confirmation(tmp_path):
    db = tmp_path / "users.db"
    make_database(db)

    with pytest.raises(PermissionError):
        clear_database(db)

    assert sum(get_row_counts(db).values()) == 3


def test_reset_backs_up_and_clears_all_rows_but_preserves_schema(tmp_path):
    db = tmp_path / "users.db"
    make_database(db)

    backup, before = clear_database(db, confirm=True)

    assert backup.is_file()
    assert sum(before.values()) == 3
    assert sum(get_row_counts(db).values()) == 0

    with sqlite3.connect(db) as conn:
        names = {
            row[0] for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
            )
        }
        assert names == {"auth_users", "auth_sessions", "tasks"}
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"

    with sqlite3.connect(backup) as conn:
        assert conn.execute("SELECT COUNT(*) FROM auth_users").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM auth_sessions").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM tasks").fetchone()[0] == 1
