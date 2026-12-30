"""Automated Tkinter/TTK component tests for Toolbar, KPI Strip, ER SchemaCanvas, and 5-Tab Workbench."""

from __future__ import annotations

from pathlib import Path
import tkinter as tk
from types import SimpleNamespace
from typing import Any

from src.core.demo_seeder import seed_sample_ecommerce_db
from src.core.schema_introspector import SchemaIntrospector
from src.core.sqlite_manager import SQLiteConnectionManager
from src.gui.components.kpi_strip import KpiStrip
from src.gui.components.schema_canvas import SchemaCanvas
from src.gui.components.toolbar import StudioToolbar
from src.gui.components.workbench_tabs import WorkbenchTabs
from src.gui.styles import apply_studio_theme
from src.models.db_models import (
    ColumnInfo,
    DatabaseSchema,
    ForeignKeyInfo,
    PlanSeverity,
    PragmaHealth,
    QueryHistoryEntry,
    QueryPlanStep,
    QueryResult,
    TableSchema,
    TriggerInfo,
    ViewInfo,
)


def test_toolbar_callbacks_and_transaction_badge_states(tk_window: tk.Toplevel) -> None:
    root = tk_window
    fired: list[str] = []
    toolbar = StudioToolbar(
        root,
        on_open_db=lambda: fired.append("open"),
        on_new_db=lambda: fired.append("new"),
        on_seed_demo=lambda: fired.append("seed"),
        on_import_csv=lambda: fired.append("import"),
        on_begin_txn=lambda: fired.append("begin"),
        on_commit_txn=lambda: fired.append("commit"),
        on_rollback_txn=lambda: fired.append("rollback"),
        on_export_csv=lambda: fired.append("csv"),
        on_export_json=lambda: fired.append("json"),
        on_export_sql=lambda: fired.append("sql"),
    )
    toolbar.pack(fill=tk.X)
    root.update_idletasks()

    # Verify disconnected -> autocommit -> transaction open states
    toolbar.set_transaction_state(in_transaction=False, connected=False)
    assert toolbar.txn_badge.cget("text") == "NO DB OPEN"

    toolbar.set_transaction_state(in_transaction=False, connected=True)
    assert toolbar.txn_badge.cget("text") == "AUTOCOMMIT"
    assert str(toolbar.btn_begin.cget("state")) == "normal"
    assert str(toolbar.btn_commit.cget("state")) == "disabled"
    toolbar.btn_begin.invoke()

    toolbar.set_transaction_state(in_transaction=True, connected=True)
    assert toolbar.txn_badge.cget("text") == "TXN OPEN (UNCOMMITTED)"
    assert str(toolbar.btn_begin.cget("state")) == "disabled"
    assert str(toolbar.btn_commit.cget("state")) == "normal"
    assert str(toolbar.btn_rollback.cget("state")) == "normal"
    toolbar.btn_commit.invoke()
    toolbar.btn_rollback.invoke()

    # Invoke every other toolbar button
    for group in toolbar.winfo_children():
        for child in group.winfo_children():
            if child.winfo_class() == "TButton" and child not in (
                toolbar.btn_begin,
                toolbar.btn_commit,
                toolbar.btn_rollback,
            ):
                child.invoke()

    assert set(fired) == {"open", "new", "seed", "import", "begin", "commit", "rollback", "csv", "json", "sql"}


def test_kpi_strip_updates_across_empty_populated_scan_and_indexed_states(
    tk_window: tk.Toplevel,
    tmp_path: Path,
) -> None:
    root = tk_window
    kpi = KpiStrip(root)
    kpi.pack(fill=tk.X)
    root.update_idletasks()

    # Empty DB
    kpi.update_database_metrics(None, None)
    kpi.update_query_metric(None)
    assert kpi._cards["tables"][0].cget("text") == "0 / 0"

    # Seeded 6-table DB
    db_file = tmp_path / "kpi_demo.db"
    seed_sample_ecommerce_db(str(db_file))
    mgr = SQLiteConnectionManager()
    mgr.open_database(str(db_file))
    try:
        schema = SchemaIntrospector().introspect(mgr)
        health = mgr.get_pragma_health()
    finally:
        mgr.close()

    kpi.update_database_metrics(schema, health)
    assert "6 tbl / 1 vw" in kpi._cards["tables"][0].cget("text")
    assert "FK" in kpi._cards["indexes"][0].cget("text")

    # SCAN warning query result
    scan_res = QueryResult(
        sql="SELECT * FROM audit_logs",
        columns=["log_id"],
        rows=[(1,), (2,)],
        elapsed_ms=3.5,
        query_plan=[QueryPlanStep(2, 0, "SCAN audit_logs", PlanSeverity.FULL_SCAN)],
    )
    kpi.update_query_metric(scan_res)
    assert "SCAN" in kpi._cards["query"][0].cget("text")

    # INDEXED query result
    idx_res = QueryResult(
        sql="SELECT * FROM users WHERE user_id = 1",
        columns=["user_id"],
        rows=[(1,)],
        elapsed_ms=0.4,
        query_plan=[QueryPlanStep(2, 0, "SEARCH users USING INTEGER PRIMARY KEY", PlanSeverity.INDEX_SEEK)],
    )
    kpi.update_query_metric(idx_res)
    assert "INDEXED" in kpi._cards["query"][0].cget("text")

    # Error query result
    err_res = QueryResult(sql="BAD SQL", elapsed_ms=0.1, error_message="syntax error")
    kpi.update_query_metric(err_res)
    assert "ERROR" in kpi._cards["query"][1].cget("text")
    root.update_idletasks()


def test_schema_canvas_rendering_zoom_resize_and_card_drag(
    tk_window: tk.Toplevel,
    tmp_path: Path,
) -> None:
    root = tk_window
    clicked_tables: list[str] = []
    sc = SchemaCanvas(root, on_table_click=lambda name: clicked_tables.append(name))
    sc.pack(fill=tk.BOTH, expand=True)
    root.update_idletasks()

    # 1. Empty schema + extreme Configure resizes
    sc.set_schema(DatabaseSchema("empty.db"))
    sc._on_configure(SimpleNamespace(width=1, height=1))
    sc._on_configure(SimpleNamespace(width=1000, height=600))
    root.update_idletasks()

    # 2. 6-table relational schema
    db_file = tmp_path / "er_demo.db"
    seed_sample_ecommerce_db(str(db_file))
    mgr = SQLiteConnectionManager()
    mgr.open_database(str(db_file))
    try:
        schema = SchemaIntrospector().introspect(mgr)
    finally:
        mgr.close()

    sc.set_schema(schema)
    root.update_idletasks()
    assert len(sc._card_bounds) == 6
    assert len(sc.canvas.find_withtag("fk_line")) > 0

    # 3. Zoom clamping & Auto-Layout
    for _ in range(10):
        sc.zoom_in()
    assert sc.zoom == SchemaCanvas.MAX_ZOOM
    for _ in range(15):
        sc.zoom_out()
    assert sc.zoom == SchemaCanvas.MIN_ZOOM
    sc.zoom_reset()
    assert sc.zoom == 1.0
    sc.auto_layout()

    # 4. Simulated mouse drag on first table card
    first_tbl = schema.tables[0].name
    orig_x, orig_y = sc._positions[first_tbl]
    x1, y1, x2, y2 = sc._card_bounds[first_tbl]
    start_x = int((x1 + x2) / 2)
    start_y = int(y1 + 12)

    sc._on_press(SimpleNamespace(x=start_x, y=start_y))
    assert sc._drag_table == first_tbl
    sc._on_drag(SimpleNamespace(x=start_x + 80, y=start_y + 45))
    sc._on_release(SimpleNamespace(x=start_x + 80, y=start_y + 45))

    new_x, new_y = sc._positions[first_tbl]
    assert new_x > orig_x and new_y > orig_y
    assert len(sc.canvas.find_withtag("fk_line")) > 0
    # Drag should NOT fire click-to-browse
    assert clicked_tables == []

    # Simulated click without drag fires on_table_click
    x1b, y1b, x2b, _ = sc._card_bounds[first_tbl]
    cx = int((x1b + x2b) / 2)
    cy = int(y1b + 12)
    sc._on_press(SimpleNamespace(x=cx, y=cy))
    sc._on_release(SimpleNamespace(x=cx, y=cy))
    assert clicked_tables == [first_tbl]

    # 5. Self-referencing FK table
    self_tbl = TableSchema(
        name="employees",
        sql="",
        columns=[
            ColumnInfo(0, "emp_id", "INTEGER", is_pk=True),
            ColumnInfo(1, "manager_id", "INTEGER", is_fk=True),
        ],
        foreign_keys=[ForeignKeyInfo(0, "employees", "manager_id", "employees", "emp_id")],
        row_count=12,
    )
    sc.set_schema(DatabaseSchema("self.db", [self_tbl]))
    root.update_idletasks()
    assert len(sc.canvas.find_withtag("fk_line")) > 0


def test_workbench_tabs_explorer_and_all_5_tabs(tk_window: tk.Toplevel) -> None:
    root = tk_window
    events: dict[str, list[Any]] = {
        "sql": [],
        "snippet": [],
        "ddl": [],
        "browse": [],
        "pragma": [],
    }

    def fake_fetch_page(
        table_name: str,
        page: int,
        page_size: int,
        search: str,
        sort_col: Any,
        sort_desc: bool,
    ):
        events["browse"].append((table_name, page, search, sort_col, sort_desc))
        return ["id", "name"], [(page, f"Row-{page}"), (page + 1, None)], 1000

    wb = WorkbenchTabs(
        root,
        on_execute_sql=lambda sql: events["sql"].append(sql),
        on_save_snippet=lambda name, sql: events["snippet"].append((name, sql)),
        on_fetch_table_page=fake_fetch_page,
        on_execute_ddl=lambda ddl: events["ddl"].append(ddl),
        on_refresh_health=lambda: events["pragma"].append("refresh"),
        on_toggle_wal=lambda: events["pragma"].append("wal"),
        on_run_vacuum=lambda: events["pragma"].append("vacuum"),
        on_run_analyze=lambda: events["pragma"].append("analyze"),
    )
    wb.pack(fill=tk.BOTH, expand=True)
    root.update_idletasks()

    # Populate Object Explorer with Tables, Views, Indexes, Triggers
    schema = DatabaseSchema(
        db_path="demo.db",
        tables=[
            TableSchema(
                name="users",
                sql="CREATE TABLE users(id INTEGER PRIMARY KEY, email TEXT)",
                columns=[
                    ColumnInfo(0, "id", "INTEGER", is_pk=True),
                    ColumnInfo(1, "email", "TEXT", is_unique=True),
                ],
                row_count=25,
            )
        ],
        views=[ViewInfo("v_users", "CREATE VIEW v_users AS SELECT * FROM users")],
        triggers=[TriggerInfo("trg_users", "users", "CREATE TRIGGER trg_users ...")],
    )
    wb.update_schema(schema)
    root.update_idletasks()

    # Object Explorer: verify 4 top-level groups & double-click table -> Tab 3
    top_nodes = wb.explorer_tree.get_children()
    assert len(top_nodes) == 4
    table_children = wb.explorer_tree.get_children(top_nodes[0])
    assert len(table_children) == 1
    wb.explorer_tree.selection_set(table_children[0])
    wb._on_explorer_double_click(SimpleNamespace())
    assert events["browse"][-1][0] == "users"

    # Tab 2: SQL Editor, Format SQL, Execute, Results + EXPLAIN diagnostics
    wb.set_sql_editor_text("select id, email from users where id = 1")
    wb._format_current_sql()
    assert "SELECT" in wb.get_sql_editor_text()
    wb._trigger_execute_sql()
    assert len(events["sql"]) == 1

    wb.update_snippets_and_history(
        {"All Users": "SELECT * FROM users;"},
        [QueryHistoryEntry("2026-01-01", "SELECT 1;", 0.5, 1, True)],
    )
    wb.display_query_result(
        QueryResult(
            sql="SELECT id, email FROM users",
            columns=["id", "email"],
            rows=[(1, "a@b.com"), (2, None)],
            elapsed_ms=2.1,
            query_plan=[
                QueryPlanStep(2, 0, "SCAN users", PlanSeverity.FULL_SCAN, "Add index"),
                QueryPlanStep(3, 0, "USE TEMP B-TREE FOR ORDER BY", PlanSeverity.TEMP_BTREE, "Index sort"),
            ],
        )
    )
    assert len(wb.result_tree.get_children()) == 2
    assert len(wb.plan_tree.get_children()) == 2

    # Tab 3: Table Data Browser pagination (Page 1 of 5 -> Next -> Prev)
    wb._browse_page_size = 200
    wb.open_table_in_browser("users")
    assert wb.browse_page_label.cget("text") == "Page 1 of 5"
    wb._browse_next_page()
    assert wb.browse_page_label.cget("text") == "Page 2 of 5"
    wb._browse_prev_page()
    assert wb.browse_page_label.cget("text") == "Page 1 of 5"

    # Tab 4: Visual Table & Index Designer (3 column drafts + Create Table + Create Index)
    wb.ddl_table_name_var.set("invoices")
    wb.col_name_var.set("invoice_id")
    wb.col_type_var.set("INTEGER")
    wb.col_pk_var.set(True)
    wb.col_ai_var.set(True)
    wb._add_draft_column()

    wb.col_name_var.set("user_id")
    wb.col_type_var.set("INTEGER")
    wb.col_nn_var.set(True)
    wb.col_fk_tbl_var.set("users")
    wb.col_fk_col_var.set("id")
    wb._add_draft_column()

    wb.col_name_var.set("amount")
    wb.col_type_var.set("REAL")
    wb.col_nn_var.set(True)
    wb.col_fk_tbl_var.set("")
    wb.col_fk_col_var.set("")
    wb._add_draft_column()

    assert len(wb.draft_tree.get_children()) == 3
    wb._execute_create_table_ddl()
    assert any('CREATE TABLE "invoices"' in d for d in events["ddl"])

    wb.idx_name_var.set("idx_invoices_user")
    wb.idx_table_var.set("invoices")
    wb.idx_cols_var.set("user_id")
    wb._execute_create_index_ddl()
    assert any('CREATE INDEX "idx_invoices_user"' in d for d in events["ddl"])

    # Tab 5: PRAGMA Health & Maintenance
    wb.update_pragma_health(
        PragmaHealth("demo.db", "3.45.2", 81920, "WAL", True, 4096, 20, 2, "ok")
    )
    assert wb._pragma_vars["journal_mode"][0].get() == "WAL"
    assert wb._pragma_vars["integrity"][0].get() == "ok"
    assert "10.00%" in wb._pragma_vars["freelist"][0].get()

    # Trigger all 4 PRAGMA action callbacks
    wb._on_refresh_health()
    wb._on_toggle_wal()
    wb._on_run_vacuum()
    wb._on_run_analyze()
    assert events["pragma"] == ["refresh", "wal", "vacuum", "analyze"]
    root.update_idletasks()
