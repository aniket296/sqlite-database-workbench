"""Full-stack End-to-End (E2E) GUI-to-SQLite workflow tests for SQLiteWorkbenchApp."""

from __future__ import annotations

import csv
import json
import os
from pathlib import Path
import sqlite3
import tkinter as tk

import pytest

from src.gui import app as app_module
from src.gui.app import SQLiteWorkbenchApp
from src.models.db_models import PlanSeverity


def _make_app(tk_window: tk.Toplevel, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> SQLiteWorkbenchApp:
    """Boot SQLiteWorkbenchApp pointed at an isolated temporary workbench home."""
    monkeypatch.setenv("SQLITE_WORKBENCH_HOME", str(tmp_path / "workbench_home"))
    return SQLiteWorkbenchApp(tk_window)  # type: ignore[arg-type]


def test_e2e_app_boot_and_clean_windows_sqlite_lock_release(
    tk_window: tk.Toplevel,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _make_app(tk_window, tmp_path, monkeypatch)
    tk_window.update_idletasks()

    assert app.toolbar is not None
    assert app.kpi_strip is not None
    assert app.workbench is not None
    assert app.workbench.schema_canvas is not None

    # Open a DB, enable WAL, write a row, then close via on_close()
    db_file = tmp_path / "lock_check.db"
    app.open_database_path(str(db_file))
    app.execute_sql_query("CREATE TABLE ping (id INTEGER PRIMARY KEY, msg TEXT); INSERT INTO ping VALUES (1, 'ok');")
    app.toggle_journal_mode()  # WAL
    tk_window.update_idletasks()

    # Invoking WM_DELETE_WINDOW handler must close SQLite and release all Windows file locks
    app.on_close()
    assert not app.manager.is_connected
    os.remove(db_file)
    assert not db_file.exists()


def test_e2e_seed_sample_db_syncs_kpi_explorer_and_er_canvas(
    tk_window: tk.Toplevel,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _make_app(tk_window, tmp_path, monkeypatch)
    try:
        app.seed_and_open_demo_db()
        tk_window.update()

        # KPI Strip assertions
        assert "6 tbl / 1 vw" in app.kpi_strip._cards["tables"][0].cget("text")
        rows_txt = app.kpi_strip._cards["rows"][0].cget("text").replace(",", "")
        assert int(rows_txt) > 150
        assert "B" in app.kpi_strip._cards["storage"][0].cget("text")

        # Object Explorer assertions: 6 tables + v_order_totals
        top_nodes = app.workbench.explorer_tree.get_children()
        table_texts = [app.workbench.explorer_tree.item(n, "text") for n in app.workbench.explorer_tree.get_children(top_nodes[0])]
        view_texts = [app.workbench.explorer_tree.item(n, "text") for n in app.workbench.explorer_tree.get_children(top_nodes[1])]
        for expected in ("users", "categories", "products", "orders", "order_items", "audit_logs"):
            assert any(expected in t for t in table_texts), f"Missing table {expected} in explorer"
        assert any("v_order_totals" in v for v in view_texts)

        # ER SchemaCanvas assertions: 6 entity cards & FK connectors
        sc = app.workbench.schema_canvas
        assert len(sc._card_bounds) == 6
        assert len(sc.canvas.find_withtag("fk_line")) > 0
    finally:
        app.manager.close()


def test_e2e_full_scan_detection_and_visual_index_creation_fix(
    tk_window: tk.Toplevel,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(app_module.messagebox, "showinfo", lambda *args, **kwargs: None)
    app = _make_app(tk_window, tmp_path, monkeypatch)
    try:
        app.seed_and_open_demo_db()

        # Step 1: Execute unindexed query via Tab 2
        target_sql = "SELECT * FROM audit_logs WHERE action = 'LOGIN';"
        app.workbench.set_sql_editor_text(target_sql)
        app.workbench._trigger_execute_sql()
        tk_window.update_idletasks()

        assert app._last_result is not None
        assert app._last_result.has_full_scan is True
        assert "SCAN" in app.kpi_strip._cards["query"][0].cget("text")

        # Step 2: Create idx_audit_logs_action via Tab 4 (Visual Table & Index Designer)
        app.workbench.idx_name_var.set("idx_audit_logs_action")
        app.workbench.idx_table_var.set("audit_logs")
        app.workbench.idx_cols_var.set("action")
        app.workbench.idx_unique_var.set(False)
        app.workbench._execute_create_index_ddl()
        tk_window.update_idletasks()

        # Step 3: Re-run identical query -> upgraded to INDEX_SEEK / COVERING_INDEX
        app.workbench.set_sql_editor_text(target_sql)
        app.workbench._trigger_execute_sql()
        tk_window.update_idletasks()

        assert app._last_result.has_full_scan is False
        assert any(
            step.severity in (PlanSeverity.INDEX_SEEK, PlanSeverity.COVERING_INDEX)
            for step in app._last_result.query_plan
        )
        assert "INDEXED" in app.kpi_strip._cards["query"][0].cget("text")
    finally:
        app.manager.close()


def test_e2e_safe_transaction_begin_delete_rollback(
    tk_window: tk.Toplevel,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _make_app(tk_window, tmp_path, monkeypatch)
    try:
        app.seed_and_open_demo_db()
        app.execute_sql_query("SELECT COUNT(*) FROM audit_logs;")
        orig_count = int(app._last_result.rows[0][0])
        assert orig_count == 80

        # Click BEGIN Txn -> Coral warning banner becomes active
        app.toolbar.btn_begin.invoke()
        tk_window.update_idletasks()
        assert app.manager.in_transaction is True
        assert app.txn_banner.winfo_manager() == "pack"

        # Execute DELETE FROM audit_logs -> 0 rows visible inside transaction
        app.workbench.set_sql_editor_text("DELETE FROM audit_logs;")
        app.workbench._trigger_execute_sql()
        app.execute_sql_query("SELECT COUNT(*) FROM audit_logs;")
        assert app._last_result.rows[0][0] == 0

        # Click ROLLBACK -> banner hides and original 80 rows are restored
        app.toolbar.btn_rollback.invoke()
        tk_window.update_idletasks()
        assert app.manager.in_transaction is False
        assert app.txn_banner.winfo_manager() == ""

        app.execute_sql_query("SELECT COUNT(*) FROM audit_logs;")
        assert app._last_result.rows[0][0] == orig_count
    finally:
        app.manager.close()


def test_e2e_csv_import_and_csv_json_sql_dump_exports(
    tk_window: tk.Toplevel,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _make_app(tk_window, tmp_path, monkeypatch)
    try:
        app.seed_and_open_demo_db()

        # 1. Import 5-row CSV into `imported_metrics`
        csv_src = tmp_path / "metrics_import.csv"
        csv_src.write_text(
            "metric_id,service,latency_ms\n"
            "1,auth,12.4\n"
            "2,orders,18.9\n"
            "3,payments,25.1\n"
            "4,search,7.3\n"
            "5,export,31.0\n",
            encoding="utf-8",
        )
        monkeypatch.setattr(app_module.filedialog, "askopenfilename", lambda **kwargs: str(csv_src))
        monkeypatch.setattr(app_module.simpledialog, "askstring", lambda *args, **kwargs: "imported_metrics")

        app.import_csv_dialog()
        tk_window.update_idletasks()

        # Verify `imported_metrics` appears in Object Explorer and Data Browser
        top_nodes = app.workbench.explorer_tree.get_children()
        table_texts = [app.workbench.explorer_tree.item(n, "text") for n in app.workbench.explorer_tree.get_children(top_nodes[0])]
        assert any("imported_metrics" in t for t in table_texts)
        assert app.workbench.browse_table_var.get() == "imported_metrics"
        assert len(app.workbench.browse_tree.get_children()) == 5

        # 2. Run SELECT on imported_metrics and export to CSV & JSON
        app.execute_sql_query("SELECT * FROM imported_metrics ORDER BY metric_id;")
        assert app._last_result is not None and app._last_result.row_count == 5

        out_csv = tmp_path / "out.csv"
        monkeypatch.setattr(app_module.filedialog, "asksaveasfilename", lambda **kwargs: str(out_csv))
        app.export_results_csv()
        with out_csv.open("r", encoding="utf-8-sig", newline="") as fh:
            csv_rows = list(csv.reader(fh))
        assert len(csv_rows) == 6  # header + 5 rows

        out_json = tmp_path / "out.json"
        monkeypatch.setattr(app_module.filedialog, "asksaveasfilename", lambda **kwargs: str(out_json))
        app.export_results_json()
        json_rows = json.loads(out_json.read_text(encoding="utf-8"))
        assert len(json_rows) == 5
        assert json_rows[0]["service"] == "auth"

        # 3. Export full DB to dump.sql and replay into sqlite3.connect(":memory:")
        out_sql = tmp_path / "dump.sql"
        monkeypatch.setattr(app_module.filedialog, "asksaveasfilename", lambda **kwargs: str(out_sql))
        app.export_database_sql_dump()

        mem = sqlite3.connect(":memory:")
        try:
            mem.executescript(out_sql.read_text(encoding="utf-8"))
            assert mem.execute("SELECT COUNT(*) FROM imported_metrics;").fetchone()[0] == 5
            assert mem.execute("SELECT COUNT(*) FROM users;").fetchone()[0] == 18
            assert mem.execute("SELECT COUNT(*) FROM orders;").fetchone()[0] == 40
        finally:
            mem.close()
    finally:
        app.manager.close()
