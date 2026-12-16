"""Safely back up and empty every application table in the SQLite database.

The schema is preserved. No database is modified unless --confirm-reset is passed.
"""
from __future__ import annotations

import argparse
import sqlite3
from datetime import datetime, timezone
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB = PROJECT_ROOT / "users.db"


def _quote_identifier(value: str) -> str:
    return '"' + value.replace('"', '""') + '"'


def list_application_tables(conn: sqlite3.Connection) -> list[str]:
    rows = conn.execute(
        """
        SELECT name, sql
        FROM sqlite_master
        WHERE type = 'table' AND name NOT LIKE 'sqlite_%'
        ORDER BY name
        """
    ).fetchall()
    virtual = [name for name, sql in rows if sql and "CREATE VIRTUAL TABLE" in sql.upper()]
    if virtual:
        raise RuntimeError(
            "Очистка остановлена: найдены виртуальные таблицы, "
            f"для которых нужна отдельная процедура: {', '.join(virtual)}"
        )
    return [name for name, _ in rows]


def get_row_counts(db_path: str | Path) -> dict[str, int]:
    path = Path(db_path)
    if not path.is_file():
        raise FileNotFoundError(f"Файл базы данных не найден: {path}")
    with sqlite3.connect(path) as conn:
        tables = list_application_tables(conn)
        return {
            table: int(conn.execute(
                f"SELECT COUNT(*) FROM {_quote_identifier(table)}"
            ).fetchone()[0])
            for table in tables
        }


def create_backup(db_path: str | Path) -> Path:
    source_path = Path(db_path).resolve()
    if not source_path.is_file():
        raise FileNotFoundError(f"Файл базы данных не найден: {source_path}")

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    backup_path = source_path.with_name(
        f"{source_path.stem}.backup-{stamp}{source_path.suffix or '.db'}"
    )
    source = sqlite3.connect(source_path, timeout=30)
    destination = sqlite3.connect(backup_path)
    try:
        source.backup(destination)
        result = destination.execute("PRAGMA integrity_check").fetchone()[0]
        if result != "ok":
            raise RuntimeError(f"Резервная копия не прошла integrity_check: {result}")
    except Exception:
        destination.close()
        source.close()
        backup_path.unlink(missing_ok=True)
        raise
    else:
        destination.close()
        source.close()
    return backup_path


def clear_database(db_path: str | Path, *, confirm: bool = False) -> tuple[Path, dict[str, int]]:
    """Back up first, then delete all application rows while retaining schema."""
    if not confirm:
        raise PermissionError(
            "Очистка запрещена без явного подтверждения (confirm=True / --confirm-reset)."
        )

    path = Path(db_path).resolve()
    before = get_row_counts(path)
    backup_path = create_backup(path)

    conn = sqlite3.connect(path, timeout=30)
    try:
        conn.execute("PRAGMA foreign_keys = OFF")
        conn.execute("BEGIN IMMEDIATE")
        tables = list_application_tables(conn)
        for table in tables:
            conn.execute(f"DELETE FROM {_quote_identifier(table)}")
        has_sequence = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='sqlite_sequence'"
        ).fetchone()
        if has_sequence:
            conn.execute("DELETE FROM sqlite_sequence")
        conn.commit()

        conn.execute("PRAGMA foreign_keys = ON")
        violations = conn.execute("PRAGMA foreign_key_check").fetchall()
        integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
        if violations or integrity != "ok":
            raise RuntimeError(
                f"Проверка очищенной БД не пройдена: "
                f"foreign_key_violations={len(violations)}, integrity={integrity}"
            )
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    after = get_row_counts(path)
    remaining = {name: count for name, count in after.items() if count}
    if remaining:
        raise RuntimeError(f"После очистки остались записи: {remaining}")
    return backup_path, before


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Создать резервную копию и полностью очистить SQLite, сохранив схему."
    )
    parser.add_argument("--db", default=str(DEFAULT_DB), help="Путь к SQLite (по умолчанию users.db).")
    parser.add_argument(
        "--confirm-reset",
        action="store_true",
        help="Обязательное явное подтверждение необратимой очистки рабочей БД.",
    )
    args = parser.parse_args()

    counts = get_row_counts(args.db)
    print("Текущее содержимое БД:")
    for table, count in counts.items():
        print(f"  {table}: {count}")
    print(f"Всего таблиц: {len(counts)}; всего записей: {sum(counts.values())}")

    if not args.confirm_reset:
        print("\nРежим просмотра: БД не изменена. Для очистки добавь --confirm-reset.")
        return

    backup, before = clear_database(args.db, confirm=True)
    print(f"\nРезервная копия создана: {backup}")
    print(f"Удалено записей: {sum(before.values())}")
    print("Проверка пройдена: все таблицы пусты, структура БД сохранена.")


if __name__ == "__main__":
    main()
