"""Unit tests for QueryWorkbenchEngine, EXPLAIN QUERY PLAN analyzer, DDL Builder, and CSV importer."""

from __future__ import annotations

from pathlib import Path
import pytest

from src.core.ddl_builder import (
    generate_create_index_sql,
    generate_create_table_sql,
    import_csv_to_table,
    infer_sqlite_column_types,
    quote_ident,
)
from src.core.query_engine import QueryWorkbenchEngine, classify_plan_step, format_sql
from src.core.sqlite_manager import SQLiteConnectionManager
from src.models.db_models import ColumnDraft, PlanSeverity


def test_format_sql_uppercases_keywords_and_preserves_literals() -> None:
    raw = "select id, 'from where order by' as note from orders where total > 100 order by id desc limit 10"
    formatted = format_sql(raw)
    assert "SELECT" in formatted
    assert "'from where order by'" in formatted
    assert "\nFROM" in formatted
    assert "\nWHERE" in formatted
    assert "\nORDER BY" in formatted
    assert "\nLIMIT" in formatted


def test_classify_plan_step_variants() -> None:
    sev1, _ = classify_plan_step("SEARCH users USING COVERING INDEX idx_users_email (email=?)")
    assert sev1 == PlanSeverity.COVERING_INDEX

    sev2, _ = classify_plan_step("SEARCH orders USING INDEX idx_orders_user (user_id=?)")
    assert sev2 == PlanSeverity.INDEX_SEEK

    sev3, _ = classify_plan_step("USE TEMP B-TREE FOR ORDER BY")
    assert sev3 == PlanSeverity.TEMP_BTREE

    sev4, _ = classify_plan_step("SCAN audit_logs")
    assert sev4 == PlanSeverity.FULL_SCAN


def test_query_execution_explain_plan_and_history(
    db_manager: SQLiteConnectionManager,
    query_engine: QueryWorkbenchEngine,
) -> None:
    setup = query_engine.execute_sql(
        db_manager,
        """
        CREATE TABLE events (id INTEGER PRIMARY KEY, kind TEXT NOT NULL, score REAL);
        INSERT INTO events (kind, score) VALUES ('click', 1.5);
        INSERT INTO events (kind, score) VALUES ('purchase', 9.0);
        """,
    )
    assert setup.is_success
    assert setup.rows_affected == 2

    # Unindexed filter -> FULL_SCAN
    scan_res = query_engine.execute_sql(db_manager, "SELECT * FROM events WHERE kind = 'click';")
    assert scan_res.is_success
    assert scan_res.row_count == 1
    assert scan_res.has_full_scan is True

    # Add index -> INDEX_SEEK / COVERING_INDEX
    idx_sql = generate_create_index_sql("idx_events_kind", "events", ["kind"])
    assert query_engine.execute_sql(db_manager, idx_sql).is_success

    seek_res = query_engine.execute_sql(db_manager, "SELECT * FROM events WHERE kind = 'click';")
    assert seek_res.is_success
    assert seek_res.has_full_scan is False
    assert any(
        step.severity in (PlanSeverity.INDEX_SEEK, PlanSeverity.COVERING_INDEX)
        for step in seek_res.query_plan
    )

    cover_res = query_engine.execute_sql(db_manager, "SELECT kind FROM events WHERE kind = 'click';")
    assert cover_res.is_success
    assert any(step.severity == PlanSeverity.COVERING_INDEX for step in cover_res.query_plan)

    # History persisted
    history = query_engine.load_history()
    assert len(history) >= 4
    assert history[0].success is True

    # Snippets save & load
    snippets = query_engine.save_snippet("My Events", "SELECT * FROM events;")
    assert "My Events" in snippets
    assert query_engine.load_snippets()["My Events"] == "SELECT * FROM events;"


def test_ddl_builder_create_table_and_index(db_manager: SQLiteConnectionManager) -> None:
    assert quote_ident('my"table') == '"my""table"'

    parent_sql = generate_create_table_sql(
        "departments",
        [
            ColumnDraft(name="dept_id", col_type="INTEGER", is_pk=True, auto_increment=True),
            ColumnDraft(name="name", col_type="TEXT", not_null=True, unique=True),
        ],
    )
    child_sql = generate_create_table_sql(
        "employees",
        [
            ColumnDraft(name="emp_id", col_type="TEXT", is_pk=True, auto_increment=True),
            ColumnDraft(
                name="dept_id",
                col_type="INTEGER",
                not_null=True,
                fk_ref_table="departments",
                fk_ref_column="dept_id",
                fk_on_delete="CASCADE",
            ),
            ColumnDraft(name="salary", col_type="REAL", default_value="50000.0"),
        ],
    )
    assert "INTEGER PRIMARY KEY AUTOINCREMENT" in child_sql
    assert 'FOREIGN KEY ("dept_id") REFERENCES "departments"("dept_id") ON DELETE CASCADE' in child_sql

    db_manager.connection.execute(parent_sql)
    db_manager.connection.execute(child_sql)

    idx_sql = generate_create_index_sql("idx_emp_dept", "employees", ["dept_id", "salary"], unique=False)
    db_manager.connection.execute(idx_sql)

    with pytest.raises(ValueError):
        generate_create_table_sql("", [ColumnDraft(name="id")])


def test_csv_import_and_type_inference(db_manager: SQLiteConnectionManager, tmp_path: Path) -> None:
    inferred = infer_sqlite_column_types(
        [["10", "3.14", "hello"], ["20", "2.71", "world"], ["", "1.0", ""]],
        3,
    )
    assert inferred == ["INTEGER", "REAL", "TEXT"]

    csv_file = tmp_path / "metrics.csv"
    csv_file.write_text(
        "Metric ID,Metric Name,Latency MS\n"
        "1,auth_login,14.2\n"
        "2,db_query,8.75\n"
        "3,render_ui,\n",
        encoding="utf-8-sig",
    )

    summary = import_csv_to_table(db_manager, str(csv_file), "imported_metrics")
    assert summary["table_name"] == "imported_metrics"
    assert summary["rows_imported"] == 3
    assert summary["columns"] == [
        ("Metric_ID", "INTEGER"),
        ("Metric_Name", "TEXT"),
        ("Latency_MS", "REAL"),
    ]

    _, rows, total = db_manager.fetch_table_page("imported_metrics", sort_col="Metric_ID")
    assert total == 3
    assert rows[0] == (1, "auth_login", 14.2)
    assert rows[2] == (3, "render_ui", None)
