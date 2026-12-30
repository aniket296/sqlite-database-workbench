"""Unit tests for SQLiteConnectionManager and SchemaIntrospector."""

from __future__ import annotations

from pathlib import Path
import pytest

from src.core.schema_introspector import SchemaIntrospector
from src.core.sqlite_manager import SQLiteConnectionManager


def test_open_create_and_foreign_keys_enabled(db_manager: SQLiteConnectionManager, temp_db_path: Path) -> None:
    assert db_manager.is_connected
    assert Path(db_manager.db_path or "") == temp_db_path.resolve()
    assert not db_manager.in_transaction

    health = db_manager.get_pragma_health()
    assert health.foreign_keys_enabled is True
    assert health.integrity_status == "ok"
    assert health.sqlite_version != ""
    assert health.page_size > 0


def test_safe_transaction_begin_rollback_and_commit(db_manager: SQLiteConnectionManager) -> None:
    db_manager.connection.execute(
        "CREATE TABLE accounts (id INTEGER PRIMARY KEY, owner TEXT NOT NULL, balance REAL);"
    )

    # Begin -> Insert -> Rollback leaves 0 rows
    db_manager.begin_transaction()
    assert db_manager.in_transaction is True
    db_manager.connection.execute("INSERT INTO accounts VALUES (1, 'Alice', 500.0);")
    db_manager.rollback_transaction()
    assert db_manager.in_transaction is False

    _, rows, total = db_manager.fetch_table_page("accounts")
    assert total == 0
    assert rows == []

    # Begin -> Insert -> Commit persists row
    db_manager.begin_transaction()
    db_manager.connection.execute("INSERT INTO accounts VALUES (1, 'Alice', 500.0);")
    db_manager.commit_transaction()
    assert db_manager.in_transaction is False

    _, rows, total = db_manager.fetch_table_page("accounts")
    assert total == 1
    assert rows[0] == (1, "Alice", 500.0)


def test_wal_toggle_vacuum_and_analyze(db_manager: SQLiteConnectionManager) -> None:
    db_manager.connection.execute("CREATE TABLE logs (id INTEGER PRIMARY KEY, msg TEXT);")
    db_manager.connection.executemany(
        "INSERT INTO logs (msg) VALUES (?);",
        [(f"entry-{i}",) for i in range(50)],
    )

    assert db_manager.set_journal_mode("WAL") == "WAL"
    assert db_manager.get_pragma_health().journal_mode == "WAL"
    assert db_manager.set_journal_mode("DELETE") == "DELETE"
    assert db_manager.get_pragma_health().journal_mode == "DELETE"

    # Reject WAL/VACUUM when a transaction is active
    db_manager.begin_transaction()
    with pytest.raises(RuntimeError):
        db_manager.set_journal_mode("WAL")
    with pytest.raises(RuntimeError):
        db_manager.run_vacuum()
    db_manager.rollback_transaction()

    db_manager.run_analyze()
    db_manager.run_vacuum()
    assert db_manager.get_pragma_health().integrity_status == "ok"


def test_paginated_table_browser_search_and_sort(db_manager: SQLiteConnectionManager) -> None:
    db_manager.connection.execute(
        "CREATE TABLE items (item_id INTEGER PRIMARY KEY, name TEXT, category TEXT);"
    )
    db_manager.connection.executemany(
        "INSERT INTO items (name, category) VALUES (?, ?);",
        [(f"Widget-{i:02d}", "Hardware" if i % 2 == 0 else "Software") for i in range(1, 26)],
    )

    cols, page1, total = db_manager.fetch_table_page("items", page=1, page_size=10, sort_col="item_id", sort_desc=True)
    assert cols == ["item_id", "name", "category"]
    assert total == 25
    assert len(page1) == 10
    assert page1[0][0] == 25

    _, filtered, total_filtered = db_manager.fetch_table_page("items", search="Hardware", page=1, page_size=50)
    assert total_filtered == 12
    assert all(row[2] == "Hardware" for row in filtered)


def test_schema_introspection_tables_fks_indexes_views_triggers(
    db_manager: SQLiteConnectionManager,
    introspector: SchemaIntrospector,
) -> None:
    db_manager.connection.executescript(
        """
        CREATE TABLE teams (
            team_id INTEGER PRIMARY KEY,
            slug TEXT NOT NULL UNIQUE
        );
        CREATE TABLE members (
            member_id INTEGER PRIMARY KEY,
            team_id INTEGER NOT NULL,
            email TEXT NOT NULL UNIQUE,
            FOREIGN KEY (team_id) REFERENCES teams(team_id) ON DELETE CASCADE
        );
        CREATE INDEX idx_members_team ON members(team_id);
        CREATE VIEW v_team_counts AS
            SELECT t.slug, COUNT(m.member_id) AS cnt
            FROM teams t LEFT JOIN members m ON m.team_id = t.team_id
            GROUP BY t.team_id;
        CREATE TRIGGER trg_teams_noop AFTER INSERT ON teams BEGIN SELECT 1; END;
        INSERT INTO teams VALUES (1, 'core');
        INSERT INTO members VALUES (10, 1, 'dev@example.com');
        """
    )

    schema = introspector.introspect(db_manager)
    assert schema.table_count == 2
    assert schema.total_rows == 2
    assert schema.total_foreign_keys == 1
    assert schema.total_indexes >= 3
    assert len(schema.views) == 1
    assert len(schema.triggers) == 1

    members_tbl = next(t for t in schema.tables if t.name == "members")
    team_id_col = next(c for c in members_tbl.columns if c.name == "team_id")
    email_col = next(c for c in members_tbl.columns if c.name == "email")
    assert team_id_col.is_fk is True
    assert email_col.is_unique is True
    assert members_tbl.foreign_keys[0].to_table == "teams"
    assert members_tbl.foreign_keys[0].on_delete == "CASCADE"
