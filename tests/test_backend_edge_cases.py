"""Deep-coverage backend edge-case tests for SQLite manager, introspector, query engine, DDL builder, and exporters."""

from __future__ import annotations

import csv
import json
from pathlib import Path
import sqlite3
import pytest

from src.core.ddl_builder import (
    generate_create_index_sql,
    generate_create_table_sql,
    import_csv_to_table,
    infer_sqlite_column_types,
)
from src.core.demo_seeder import seed_sample_ecommerce_db
from src.core.query_engine import QueryWorkbenchEngine, format_sql
from src.core.report_exporter import export_result_csv, export_result_json, export_sql_dump
from src.core.schema_introspector import SchemaIntrospector
from src.core.sqlite_manager import SQLiteConnectionManager
from src.models.db_models import ColumnDraft, PlanSeverity


# ── 1.1 Connection Manager, Safe Transaction Sandbox & Hostile Identifiers ────


def test_safe_transaction_delete_and_update_rollback(
    tmp_path: Path,
    query_engine: QueryWorkbenchEngine,
) -> None:
    db_file = tmp_path / "txn_demo.db"
    seed_sample_ecommerce_db(str(db_file))

    manager = SQLiteConnectionManager()
    manager.open_database(str(db_file))
    try:
        orig_users = manager.connection.execute(
            "SELECT user_id, full_name FROM users ORDER BY user_id;"
        ).fetchall()
        orig_audit_count = manager.connection.execute("SELECT COUNT(*) FROM audit_logs;").fetchone()[0]

        manager.begin_transaction()
        assert manager.in_transaction is True

        del_res = query_engine.execute_sql(manager, "DELETE FROM audit_logs;")
        upd_res = query_engine.execute_sql(manager, "UPDATE users SET full_name = 'REDACTED';")
        assert del_res.is_success and upd_res.is_success
        assert manager.in_transaction is True
        assert manager.connection.execute("SELECT COUNT(*) FROM audit_logs;").fetchone()[0] == 0

        # Active transaction must reject VACUUM and WAL switch cleanly
        with pytest.raises((RuntimeError, ValueError)):
            manager.run_vacuum()
        with pytest.raises((RuntimeError, ValueError)):
            manager.set_journal_mode("WAL")
        # Transaction must remain intact after rejected maintenance calls
        assert manager.in_transaction is True

        manager.rollback_transaction()
        assert manager.in_transaction is False

        restored_users = manager.connection.execute(
            "SELECT user_id, full_name FROM users ORDER BY user_id;"
        ).fetchall()
        restored_audit_count = manager.connection.execute("SELECT COUNT(*) FROM audit_logs;").fetchone()[0]
        assert restored_users == orig_users
        assert restored_audit_count == orig_audit_count

        # Outside transaction, WAL -> DELETE, ANALYZE, VACUUM succeed
        assert manager.set_journal_mode("WAL") == "WAL"
        assert manager.set_journal_mode("DELETE") == "DELETE"
        manager.run_analyze()
        manager.run_vacuum()
        assert manager.get_pragma_health().integrity_status == "ok"
    finally:
        manager.close()


def test_hostile_identifiers_self_fk_and_blob(
    db_manager: SQLiteConnectionManager,
    introspector: SchemaIntrospector,
) -> None:
    conn = db_manager.connection
    conn.executescript(
        """
        CREATE TABLE "order details" (
            "order id" INTEGER PRIMARY KEY,
            "unit price" REAL NOT NULL,
            "raw blob" BLOB
        );
        CREATE TABLE "select" (
            "from" INTEGER PRIMARY KEY,
            "where" TEXT NOT NULL UNIQUE
        );
        CREATE TABLE "user""notes" (
            id INTEGER PRIMARY KEY,
            "note""text" TEXT NOT NULL
        );
        CREATE TABLE employees (
            emp_id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            manager_id INTEGER,
            FOREIGN KEY (manager_id) REFERENCES employees(emp_id) ON DELETE SET NULL
        );
        """
    )
    conn.execute(
        'INSERT INTO "order details" ("order id", "unit price", "raw blob") VALUES (?, ?, ?);',
        (1, 19.99, b"\xde\xad\xbe\xef"),
    )
    conn.execute('INSERT INTO "select" ("from", "where") VALUES (10, \'alpha\');')
    conn.execute('INSERT INTO "user""notes" (id, "note""text") VALUES (1, \'quoted "value"\');')
    conn.execute("INSERT INTO employees VALUES (1, 'CEO', NULL);")
    conn.execute("INSERT INTO employees VALUES (2, 'VP', 1);")

    schema = introspector.introspect(db_manager)
    assert schema.table_count == 4
    by_name = {t.name: t for t in schema.tables}
    assert {"order details", "select", 'user"notes', "employees"} == set(by_name.keys())

    # Verify PK / FK / UNIQUE flags
    select_tbl = by_name["select"]
    assert next(c for c in select_tbl.columns if c.name == "from").is_pk is True
    assert next(c for c in select_tbl.columns if c.name == "where").is_unique is True

    emp_tbl = by_name["employees"]
    assert next(c for c in emp_tbl.columns if c.name == "manager_id").is_fk is True
    assert emp_tbl.foreign_keys[0].to_table == "employees"
    assert emp_tbl.foreign_keys[0].to_column == "emp_id"

    # Verify non-overlapping layout coordinates
    coords = [(t.layout_x, t.layout_y) for t in schema.tables]
    assert len(set(coords)) == len(coords)

    # Verify fetch_table_page with search & sort on hostile table/column names
    cols, rows, total = db_manager.fetch_table_page(
        "order details", search="19.99", sort_col="order id", sort_desc=True
    )
    assert cols == ["order id", "unit price", "raw blob"]
    assert total == 1
    assert rows[0][2] == b"\xde\xad\xbe\xef"

    cols2, rows2, total2 = db_manager.fetch_table_page(
        'user"notes', search="quoted", sort_col='note"text', sort_desc=False
    )
    assert cols2 == ["id", 'note"text']
    assert total2 == 1
    assert rows2[0][1] == 'quoted "value"'


def test_empty_database_resilience(
    db_manager: SQLiteConnectionManager,
    introspector: SchemaIntrospector,
) -> None:
    schema = introspector.introspect(db_manager)
    assert schema.table_count == 0
    assert schema.total_rows == 0
    assert schema.total_indexes == 0
    assert schema.total_foreign_keys == 0

    health = db_manager.get_pragma_health()
    assert health.fragmentation_pct == 0.0
    assert health.integrity_status == "ok"


# ── 1.2 Query Engine, EXPLAIN QUERY PLAN & Formatter Edge Cases ───────────────


def test_explain_full_scan_to_index_seek_and_temp_btree(
    tmp_path: Path,
    query_engine: QueryWorkbenchEngine,
) -> None:
    db_file = tmp_path / "explain_demo.db"
    seed_sample_ecommerce_db(str(db_file))

    manager = SQLiteConnectionManager()
    manager.open_database(str(db_file))
    try:
        # Unindexed filter -> FULL_SCAN with hint
        res_scan = query_engine.execute_sql(
            manager,
            "SELECT * FROM audit_logs WHERE action = 'LOGIN';",
        )
        assert res_scan.is_success
        assert res_scan.has_full_scan is True
        scan_steps = [s for s in res_scan.query_plan if s.severity == PlanSeverity.FULL_SCAN]
        assert scan_steps and "index" in scan_steps[0].hint.lower()

        # ORDER BY on unindexed column -> TEMP_BTREE
        res_sort = query_engine.execute_sql(
            manager,
            "SELECT * FROM audit_logs ORDER BY ip_address DESC;",
        )
        assert res_sort.is_success
        assert any(s.severity == PlanSeverity.TEMP_BTREE for s in res_sort.query_plan)

        # Add index on audit_logs(action) -> INDEX_SEEK / COVERING_INDEX
        idx_sql = generate_create_index_sql("idx_audit_action", "audit_logs", ["action"])
        assert query_engine.execute_sql(manager, idx_sql).is_success

        res_seek = query_engine.execute_sql(
            manager,
            "SELECT * FROM audit_logs WHERE action = 'LOGIN';",
        )
        assert res_seek.is_success
        assert res_seek.has_full_scan is False
        assert any(
            s.severity in (PlanSeverity.INDEX_SEEK, PlanSeverity.COVERING_INDEX)
            for s in res_seek.query_plan
        )
    finally:
        manager.close()


def test_multi_statement_txn_rollback_row_cap_and_error_handling(
    db_manager: SQLiteConnectionManager,
    query_engine: QueryWorkbenchEngine,
) -> None:
    # Multi-statement DDL + DML inside Safe Transaction -> ROLLBACK removes table & rows
    db_manager.begin_transaction()
    script = (
        "CREATE TABLE temp_batch (id INTEGER PRIMARY KEY, val TEXT);"
        "INSERT INTO temp_batch VALUES (1, 'a');"
        "INSERT INTO temp_batch VALUES (2, 'b');"
    )
    res = query_engine.execute_sql(db_manager, script)
    assert res.is_success
    assert res.rows_affected == 2
    assert db_manager.in_transaction is True
    db_manager.rollback_transaction()

    tbl_exists = db_manager.connection.execute(
        "SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name='temp_batch';"
    ).fetchone()[0]
    assert tbl_exists == 0

    # Row cap test: max_rows=50 on 200-row table
    db_manager.connection.execute("CREATE TABLE big_nums (n INTEGER PRIMARY KEY);")
    db_manager.connection.executemany("INSERT INTO big_nums VALUES (?);", [(i,) for i in range(200)])
    capped = query_engine.execute_sql(db_manager, "SELECT * FROM big_nums;", max_rows=50)
    assert capped.is_success
    assert len(capped.rows) == 50
    assert capped.truncated is True

    # Invalid SQL & empty whitespace return clean error_message (no uncaught exception)
    bad = query_engine.execute_sql(db_manager, "SELEC * FORM nowhere")
    assert not bad.is_success and bad.error_message is not None

    empty = query_engine.execute_sql(db_manager, "    \n\t  ")
    assert not empty.is_success and empty.error_message is not None

    # String literal with SQL keywords preserved by format_sql and execute_sql
    literal_sql = "select 'from where select' as msg"
    formatted = format_sql(literal_sql)
    assert "'from where select'" in formatted
    assert formatted.startswith("SELECT")
    lit_res = query_engine.execute_sql(db_manager, formatted)
    assert lit_res.is_success and lit_res.rows == [("from where select",)]


def test_corrupted_history_vault_recovery(tmp_path: Path) -> None:
    bad_history = tmp_path / "query_history.json"
    bad_history.write_text("{not valid json [[[", encoding="utf-8")
    bad_snippets = tmp_path / "saved_snippets.json"
    bad_snippets.write_text("CORRUPT", encoding="utf-8")

    engine = QueryWorkbenchEngine(history_path=bad_history, snippets_path=bad_snippets)
    assert engine.load_history() == []
    assert len(engine.load_snippets()) >= 1


# ── 1.3 Visual DDL Builder, CSV Importer & Multi-Format Exporters ─────────────


def test_ddl_builder_constraints_round_trip_and_validation(
    db_manager: SQLiteConnectionManager,
    introspector: SchemaIntrospector,
) -> None:
    with pytest.raises(ValueError):
        generate_create_table_sql("", [ColumnDraft("id", "INTEGER")])
    with pytest.raises(ValueError):
        generate_create_table_sql("valid_name", [])

    parent_ddl = generate_create_table_sql(
        "orgs",
        [
            ColumnDraft("org_id", "INTEGER", is_pk=True, auto_increment=True),
            ColumnDraft("code", "TEXT", not_null=True, unique=True),
        ],
    )
    child_ddl = generate_create_table_sql(
        "projects",
        [
            ColumnDraft("proj_id", "INTEGER", is_pk=True, auto_increment=True),
            ColumnDraft(
                "org_id",
                "INTEGER",
                not_null=True,
                fk_ref_table="orgs",
                fk_ref_column="org_id",
                fk_on_delete="CASCADE",
            ),
            ColumnDraft("title", "TEXT", not_null=True, unique=True),
            ColumnDraft("budget", "REAL", default_value="1000.0"),
        ],
    )
    db_manager.connection.execute(parent_ddl)
    db_manager.connection.execute(child_ddl)

    schema = introspector.introspect(db_manager)
    proj = next(t for t in schema.tables if t.name == "projects")
    cols_by_name = {c.name: c for c in proj.columns}
    assert cols_by_name["proj_id"].is_pk is True
    assert cols_by_name["org_id"].is_fk is True and cols_by_name["org_id"].not_null is True
    assert cols_by_name["title"].is_unique is True and cols_by_name["title"].not_null is True
    assert cols_by_name["budget"].default_value == "1000.0"
    assert proj.foreign_keys[0].on_delete == "CASCADE"


def test_csv_importer_semicolon_cp1252_and_replace_if_exists(
    db_manager: SQLiteConnectionManager,
    tmp_path: Path,
) -> None:
    csv_path = tmp_path / "euro_metrics.csv"
    content = "id;price;city;note\n1;12.5;München;ok\n2;99.0;Zürich;\n"
    csv_path.write_bytes(content.encode("cp1252"))

    res1 = import_csv_to_table(db_manager, str(csv_path), "euro_metrics", replace_if_exists=False)
    assert res1["rows_imported"] == 2
    assert res1["columns"] == [
        ("id", "INTEGER"),
        ("price", "REAL"),
        ("city", "TEXT"),
        ("note", "TEXT"),
    ]

    # Replace existing table cleanly with new data
    csv_path2 = tmp_path / "euro_metrics_v2.csv"
    csv_path2.write_bytes("id;price;city;note\n10;5.25;Wien;updated\n".encode("cp1252"))
    res2 = import_csv_to_table(db_manager, str(csv_path2), "euro_metrics", replace_if_exists=True)
    assert res2["rows_imported"] == 1
    _, rows, total = db_manager.fetch_table_page("euro_metrics")
    assert total == 1
    assert rows[0] == (10, 5.25, "Wien", "updated")


def test_export_null_blob_and_full_6_table_sql_dump_round_trip(
    tmp_path: Path,
    introspector: SchemaIntrospector,
) -> None:
    # NULL + BLOB result exports
    cols = ["id", "label", "raw"]
    rows = [(1, None, b"\xde\xad\xbe\xef"), (2, "ok", b"")]

    csv_file = tmp_path / "null_blob.csv"
    json_file = tmp_path / "null_blob.json"
    assert export_result_csv(cols, rows, str(csv_file)) == 2
    assert export_result_json(cols, rows, str(json_file)) == 2

    with csv_file.open("r", encoding="utf-8-sig", newline="") as fh:
        parsed_csv = list(csv.reader(fh))
    assert parsed_csv[1] == ["1", "", "0xdeadbeef"]

    parsed_json = json.loads(json_file.read_text(encoding="utf-8"))
    assert parsed_json[0]["label"] is None
    assert parsed_json[0]["raw"]["hex_preview"] == "deadbeef"

    # Full 6-table DB SQL dump round-trip
    src_db = tmp_path / "src_6.db"
    seed_sample_ecommerce_db(str(src_db))
    manager = SQLiteConnectionManager()
    manager.open_database(str(src_db))
    try:
        orig_schema = introspector.introspect(manager)
        dump_file = tmp_path / "full_dump.sql"
        lines = export_sql_dump(manager, str(dump_file))
        assert lines > 30
    finally:
        manager.close()

    dst_db = tmp_path / "dst_6.db"
    conn = sqlite3.connect(str(dst_db))
    try:
        conn.executescript(dump_file.read_text(encoding="utf-8"))
    finally:
        conn.close()

    dst_mgr = SQLiteConnectionManager()
    dst_mgr.open_database(str(dst_db))
    try:
        restored_schema = introspector.introspect(dst_mgr)
        assert restored_schema.table_count == orig_schema.table_count
        assert restored_schema.total_rows == orig_schema.total_rows
    finally:
        dst_mgr.close()
