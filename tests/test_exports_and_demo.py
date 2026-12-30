"""Unit tests for 6-table Demo Seeder and CSV/JSON/SQL Dump Exporters."""

from __future__ import annotations

import csv
import json
from pathlib import Path
import sqlite3

from src.core.demo_seeder import seed_sample_ecommerce_db
from src.core.query_engine import QueryWorkbenchEngine
from src.core.report_exporter import export_result_csv, export_result_json, export_sql_dump
from src.core.schema_introspector import SchemaIntrospector
from src.core.sqlite_manager import SQLiteConnectionManager


def test_seed_sample_ecommerce_db_structure_and_full_scan_demo(
    tmp_path: Path,
    introspector: SchemaIntrospector,
    query_engine: QueryWorkbenchEngine,
) -> None:
    db_file = tmp_path / "ecommerce.db"
    summary = seed_sample_ecommerce_db(str(db_file))
    assert summary["tables_created"] == 6
    assert summary["total_rows"] > 150

    manager = SQLiteConnectionManager()
    manager.open_database(str(db_file))
    try:
        schema = introspector.introspect(manager)
        table_names = {t.name for t in schema.tables}
        assert table_names == {
            "users",
            "categories",
            "products",
            "orders",
            "order_items",
            "audit_logs",
        }
        assert any(v.name == "v_order_totals" for v in schema.views)
        assert schema.total_foreign_keys >= 5

        # audit_logs.action is intentionally unindexed to demonstrate FULL_SCAN detection
        res = query_engine.execute_sql(
            manager,
            "SELECT * FROM audit_logs WHERE action = 'CHECKOUT_COMPLETED';",
        )
        assert res.is_success
        assert res.has_full_scan is True
    finally:
        manager.close()


def test_export_csv_and_json_handles_null_and_blob(tmp_path: Path) -> None:
    columns = ["id", "label", "notes", "payload"]
    rows = [
        (1, "Alpha", None, b"\x01\x02\x03\xff"),
        (2, "Beta", "Ready", b"binary"),
    ]

    csv_path = tmp_path / "results.csv"
    exported_csv = export_result_csv(columns, rows, str(csv_path))
    assert exported_csv == 2

    with csv_path.open("r", encoding="utf-8-sig", newline="") as fh:
        parsed_csv = list(csv.reader(fh))
    assert parsed_csv[0] == columns
    assert parsed_csv[1][2] == ""
    assert parsed_csv[1][3] == "0x010203ff"

    json_path = tmp_path / "results.json"
    exported_json = export_result_json(columns, rows, str(json_path))
    assert exported_json == 2

    parsed_json = json.loads(json_path.read_text(encoding="utf-8"))
    assert len(parsed_json) == 2
    assert parsed_json[0]["notes"] is None
    assert parsed_json[0]["payload"]["__blob__"] is True
    assert parsed_json[0]["payload"]["hex_preview"] == "010203ff"


def test_export_sql_dump_round_trip(tmp_path: Path) -> None:
    source_db = tmp_path / "source.db"
    seed_sample_ecommerce_db(str(source_db))

    manager = SQLiteConnectionManager()
    manager.open_database(str(source_db))
    dump_path = tmp_path / "backup.sql"
    try:
        line_count = export_sql_dump(manager, str(dump_path))
        assert line_count > 30
    finally:
        manager.close()

    # Reconstruct database from dump and verify data integrity
    restored_db = tmp_path / "restored.db"
    conn = sqlite3.connect(str(restored_db))
    try:
        conn.executescript(dump_path.read_text(encoding="utf-8"))
        user_count = conn.execute("SELECT COUNT(*) FROM users;").fetchone()[0]
        order_count = conn.execute("SELECT COUNT(*) FROM orders;").fetchone()[0]
        view_count = conn.execute("SELECT COUNT(*) FROM v_order_totals;").fetchone()[0]
        assert user_count == 18
        assert order_count == 40
        assert view_count == 40
    finally:
        conn.close()
