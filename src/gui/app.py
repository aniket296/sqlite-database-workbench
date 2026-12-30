"""Main SQLite Database Visualizer & Query Workbench Tkinter Application Coordinator."""

from __future__ import annotations

from pathlib import Path
import queue
import sys
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk
from typing import Optional

from src.core.ddl_builder import import_csv_to_table
from src.core.demo_seeder import seed_sample_ecommerce_db
from src.core.query_engine import QueryWorkbenchEngine
from src.core.report_exporter import export_result_csv, export_result_json, export_sql_dump
from src.core.schema_introspector import SchemaIntrospector
from src.core.sqlite_manager import SQLiteConnectionManager
from src.gui.components.kpi_strip import KpiStrip
from src.gui.components.toolbar import StudioToolbar
from src.gui.components.workbench_tabs import WorkbenchTabs
from src.gui.styles import COLORS, FONTS, apply_studio_theme
from src.models.db_models import DatabaseSchema, PragmaHealth, QueryResult
from src.utils.config import get_demo_db_dir, get_query_max_rows
from src.utils.logger import get_logger, get_status_queue

logger = get_logger("gui.app")

SAMPLE_JOIN_QUERY = """SELECT
    u.full_name AS customer,
    u.country,
    COUNT(o.order_id) AS orders,
    ROUND(SUM(o.total_amount), 2) AS total_spend
FROM users u
JOIN orders o ON o.user_id = u.user_id
GROUP BY u.user_id
ORDER BY total_spend DESC
LIMIT 15;"""


def resolve_asset_path(relative_path: str) -> Path:
    """Resolve bundled asset paths cleanly in both source and PyInstaller builds."""
    if hasattr(sys, "_MEIPASS"):
        base = Path(getattr(sys, "_MEIPASS"))
    else:
        base = Path(__file__).resolve().parent.parent.parent
    return base / relative_path


class SQLiteWorkbenchApp:
    """Top-level desktop window and coordinator for SQLite Database Visualizer & Query Workbench."""

    APP_TITLE = "SQLite Database Visualizer & Query Workbench"

    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title(self.APP_TITLE)
        self.root.geometry("1420x880")
        self.root.minsize(1120, 700)

        apply_studio_theme(self.root)
        self._apply_window_icon()

        # Core engines
        self.manager = SQLiteConnectionManager()
        self.introspector = SchemaIntrospector()
        self.query_engine = QueryWorkbenchEngine()

        # Active state
        self._current_schema: Optional[DatabaseSchema] = None
        self._current_health: Optional[PragmaHealth] = None
        self._last_result: Optional[QueryResult] = None
        self._status_poll_after_id: Optional[str] = None

        # Top toolbar
        self.toolbar = StudioToolbar(
            self.root,
            on_open_db=self.open_database_dialog,
            on_new_db=self.new_database_dialog,
            on_seed_demo=self.seed_and_open_demo_db,
            on_import_csv=self.import_csv_dialog,
            on_begin_txn=self.begin_transaction,
            on_commit_txn=self.commit_transaction,
            on_rollback_txn=self.rollback_transaction,
            on_export_csv=self.export_results_csv,
            on_export_json=self.export_results_json,
            on_export_sql=self.export_database_sql_dump,
        )
        self.toolbar.pack(side=tk.TOP, fill=tk.X)
        self.toolbar.set_transaction_state(in_transaction=False, connected=False)

        # Uncommitted Transaction Warning Banner (hidden by default)
        self.txn_banner = tk.Frame(
            self.root,
            bg=COLORS["coral_dark"],
            padx=12,
            pady=5,
        )
        self.txn_banner_label = tk.Label(
            self.txn_banner,
            text="⚠️  SAFE TRANSACTION ACTIVE — Uncommitted changes are isolated until you click COMMIT or ROLLBACK.",
            bg=COLORS["coral_dark"],
            fg=COLORS["coral"],
            font=FONTS["ui_bold"],
            anchor="w",
        )
        self.txn_banner_label.pack(fill=tk.X)

        # 5-Card KPI Telemetry Strip
        self.kpi_strip = KpiStrip(self.root)
        self.kpi_strip.pack(side=tk.TOP, fill=tk.X)

        # Main workspace container with Object Explorer + 5-Tab Notebook
        self.workspace_container = ttk.Frame(self.root, style="TFrame")
        self.workspace_container.pack(side=tk.TOP, fill=tk.BOTH, expand=True, padx=10, pady=(2, 6))

        self.workbench = WorkbenchTabs(
            self.workspace_container,
            on_execute_sql=self.execute_sql_query,
            on_save_snippet=self.save_sql_snippet,
            on_fetch_table_page=self.fetch_table_page,
            on_execute_ddl=self.execute_ddl_statement,
            on_refresh_health=self.refresh_pragma_health,
            on_toggle_wal=self.toggle_journal_mode,
            on_run_vacuum=self.run_vacuum,
            on_run_analyze=self.run_analyze,
        )
        self.workbench.pack(fill=tk.BOTH, expand=True)
        self.workbench.update_snippets_and_history(
            self.query_engine.load_snippets(),
            self.query_engine.load_history(),
        )

        # Status bar
        self.status_var = tk.StringVar(
            value="Ready — Open a SQLite database or click '✨ Seed Sample DB' to explore."
        )
        status_bar = tk.Frame(self.root, bg=COLORS["bg_surface"], height=26)
        status_bar.pack(side=tk.BOTTOM, fill=tk.X)
        tk.Label(
            status_bar,
            textvariable=self.status_var,
            bg=COLORS["bg_surface"],
            fg=COLORS["text_muted"],
            font=FONTS["ui_sm"],
            anchor="w",
            padx=10,
            pady=4,
        ).pack(side=tk.LEFT, fill=tk.X, expand=True)

        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        self._schedule_status_queue_poll()

    def _apply_window_icon(self) -> None:
        icon_path = resolve_asset_path("assets/app_icon.ico")
        if icon_path.exists():
            try:
                self.root.iconbitmap(default=str(icon_path))
            except tk.TclError as exc:
                logger.debug("Could not set window icon: %s", exc)

    def set_status(self, message: str) -> None:
        self.status_var.set(message)

    def _schedule_status_queue_poll(self) -> None:
        q = get_status_queue()
        latest: Optional[str] = None
        while True:
            try:
                latest = q.get_nowait()
            except queue.Empty:
                break
        if latest:
            self.status_var.set(latest)
        self._status_poll_after_id = self.root.after(400, self._schedule_status_queue_poll)

    # ── Database Lifecycle ────────────────────────────────────────────────────

    def _confirm_discard_transaction(self) -> bool:
        if not self.manager.in_transaction:
            return True
        return messagebox.askyesno(
            "Uncommitted Transaction",
            "A Safe Transaction is currently open with uncommitted changes.\n\n"
            "Do you want to ROLLBACK those changes and proceed?",
            parent=self.root,
        )

    def open_database_path(self, db_path: str) -> None:
        """Open a SQLite database by path and refresh all studio views."""
        if not self._confirm_discard_transaction():
            return
        try:
            self.manager.open_database(db_path)
            self._last_result = None
            self.kpi_strip.update_query_metric(None)
            self.root.title(f"{self.APP_TITLE} — {Path(db_path).name}")
            self.refresh_all()
            self.set_status(f"Connected to {db_path}")
        except Exception as exc:
            messagebox.showerror("Open Database Failed", str(exc), parent=self.root)

    def open_database_dialog(self) -> None:
        path = filedialog.askopenfilename(
            parent=self.root,
            title="Open SQLite Database",
            filetypes=[
                ("SQLite Databases", "*.db *.sqlite *.sqlite3"),
                ("All Files", "*.*"),
            ],
        )
        if path:
            self.open_database_path(path)

    def new_database_dialog(self) -> None:
        path = filedialog.asksaveasfilename(
            parent=self.root,
            title="Create New SQLite Database",
            defaultextension=".db",
            filetypes=[
                ("SQLite Database", "*.db"),
                ("SQLite3 Database", "*.sqlite3"),
                ("All Files", "*.*"),
            ],
        )
        if path:
            self.open_database_path(path)

    def seed_and_open_demo_db(self) -> None:
        if not self._confirm_discard_transaction():
            return
        try:
            demo_path = get_demo_db_dir() / "ecommerce_sample.db"
            # Close if currently pointing to the same file so Windows releases file handle
            if self.manager.is_connected and self.manager.db_path and Path(self.manager.db_path) == demo_path.resolve():
                self.manager.close()
            summary = seed_sample_ecommerce_db(str(demo_path))
            self.open_database_path(summary["db_path"])
            self.workbench.set_sql_editor_text(SAMPLE_JOIN_QUERY)
            self.set_status(
                f"Seeded 6-table Sample E-Commerce DB ({summary['total_rows']:,} rows) -> {demo_path.name}"
            )
        except Exception as exc:
            messagebox.showerror("Seed Sample DB Failed", str(exc), parent=self.root)

    def import_csv_dialog(self) -> None:
        if not self._require_connection():
            return
        csv_path = filedialog.askopenfilename(
            parent=self.root,
            title="Select CSV File to Import",
            filetypes=[("CSV Files", "*.csv"), ("All Files", "*.*")],
        )
        if not csv_path:
            return
        default_tbl = Path(csv_path).stem.replace(" ", "_").replace("-", "_")
        table_name = simpledialog.askstring(
            "Target SQLite Table",
            "Enter target table name for CSV import:",
            initialvalue=default_tbl,
            parent=self.root,
        )
        if not table_name or not table_name.strip():
            return
        try:
            summary = import_csv_to_table(
                self.manager,
                csv_path,
                table_name.strip(),
                replace_if_exists=False,
            )
            self.refresh_all()
            self.workbench.open_table_in_browser(summary["table_name"])
            self.set_status(
                f"Imported {summary['rows_imported']:,} rows into table '{summary['table_name']}'"
            )
        except Exception as exc:
            messagebox.showerror("CSV Import Failed", str(exc), parent=self.root)

    # ── Safe Transaction Sandbox ──────────────────────────────────────────────

    def _sync_transaction_ui(self) -> None:
        connected = self.manager.is_connected
        in_txn = self.manager.in_transaction
        self.toolbar.set_transaction_state(in_transaction=in_txn, connected=connected)
        if in_txn:
            if self.txn_banner.winfo_manager() != "pack":
                self.txn_banner.pack(side=tk.TOP, fill=tk.X, before=self.kpi_strip)
        else:
            if self.txn_banner.winfo_manager() == "pack":
                self.txn_banner.pack_forget()

    def begin_transaction(self) -> None:
        if not self._require_connection():
            return
        try:
            self.manager.begin_transaction()
            self._sync_transaction_ui()
            self.set_status("Safe Transaction started (BEGIN). Test DML safely before COMMIT or ROLLBACK.")
        except Exception as exc:
            messagebox.showerror("BEGIN Failed", str(exc), parent=self.root)

    def commit_transaction(self) -> None:
        if not self._require_connection():
            return
        try:
            self.manager.commit_transaction()
            self.refresh_all()
            self.set_status("Transaction committed (COMMIT).")
        except Exception as exc:
            messagebox.showerror("COMMIT Failed", str(exc), parent=self.root)

    def rollback_transaction(self) -> None:
        if not self._require_connection():
            return
        try:
            self.manager.rollback_transaction()
            self.refresh_all()
            self.set_status("Transaction rolled back (ROLLBACK). Uncommitted changes discarded.")
        except Exception as exc:
            messagebox.showerror("ROLLBACK Failed", str(exc), parent=self.root)

    # ── Query, DDL & Data Browser Handlers ────────────────────────────────────

    def execute_sql_query(self, sql: str) -> None:
        if not self._require_connection():
            return
        result = self.query_engine.execute_sql(
            self.manager,
            sql,
            max_rows=get_query_max_rows(),
            auto_explain=True,
            record_history=True,
        )
        self._last_result = result
        self.workbench.display_query_result(result)
        self.kpi_strip.update_query_metric(result)
        self.workbench.update_snippets_and_history(
            self.query_engine.load_snippets(),
            self.query_engine.load_history(),
        )

        # Refresh schema/counts if DDL or DML modified the database
        if result.is_success and not result.columns:
            self.refresh_all()
        else:
            self._sync_transaction_ui()

        if result.is_success:
            self.set_status(
                f"Query completed in {result.elapsed_ms:.2f} ms "
                f"({result.row_count:,} rows)" if result.columns else f"Executed in {result.elapsed_ms:.2f} ms ({result.rows_affected:,} rows affected)"
            )
        else:
            self.set_status(f"SQL Error: {result.error_message}")

    def execute_ddl_statement(self, ddl_sql: str) -> None:
        if not self._require_connection():
            return
        result = self.query_engine.execute_sql(
            self.manager,
            ddl_sql,
            auto_explain=False,
            record_history=True,
        )
        if result.is_success:
            self.refresh_all()
            self.set_status(f"DDL executed successfully in {result.elapsed_ms:.2f} ms.")
            messagebox.showinfo("DDL Executed", "Schema object created successfully!", parent=self.root)
        else:
            messagebox.showerror("DDL Execution Failed", result.error_message or "Unknown error", parent=self.root)

    def save_sql_snippet(self, name: str, sql: str) -> None:
        try:
            snippets = self.query_engine.save_snippet(name, sql)
            self.workbench.update_snippets_and_history(snippets, self.query_engine.load_history())
            self.set_status(f"Saved SQL snippet '{name}'.")
        except Exception as exc:
            messagebox.showerror("Save Snippet Failed", str(exc), parent=self.root)

    def fetch_table_page(
        self,
        table_name: str,
        page: int,
        page_size: int,
        search: str,
        sort_col: Optional[str],
        sort_desc: bool,
    ):
        if not self.manager.is_connected:
            return [], [], 0
        return self.manager.fetch_table_page(
            table_name=table_name,
            page=page,
            page_size=page_size,
            search=search,
            sort_col=sort_col,
            sort_desc=sort_desc,
        )

    # ── PRAGMA Maintenance ────────────────────────────────────────────────────

    def refresh_pragma_health(self) -> None:
        if not self.manager.is_connected:
            self._current_health = None
            self.workbench.update_pragma_health(None)
            return
        try:
            self._current_health = self.manager.get_pragma_health()
            self.workbench.update_pragma_health(self._current_health)
            self.kpi_strip.update_database_metrics(self._current_schema, self._current_health)
        except Exception as exc:
            messagebox.showerror("PRAGMA Health Error", str(exc), parent=self.root)

    def toggle_journal_mode(self) -> None:
        if not self._require_connection():
            return
        try:
            current = self._current_health.journal_mode.upper() if self._current_health else "DELETE"
            target = "DELETE" if current == "WAL" else "WAL"
            actual = self.manager.set_journal_mode(target)
            self.refresh_pragma_health()
            self.set_status(f"Switched SQLite journal_mode to {actual}.")
        except Exception as exc:
            messagebox.showerror("Journal Mode Switch Failed", str(exc), parent=self.root)

    def run_vacuum(self) -> None:
        if not self._require_connection():
            return
        try:
            self.manager.run_vacuum()
            self.refresh_pragma_health()
            self.set_status("VACUUM completed — database pages compacted.")
        except Exception as exc:
            messagebox.showerror("VACUUM Failed", str(exc), parent=self.root)

    def run_analyze(self) -> None:
        if not self._require_connection():
            return
        try:
            self.manager.run_analyze()
            self.refresh_pragma_health()
            self.set_status("ANALYZE completed — query planner statistics updated.")
        except Exception as exc:
            messagebox.showerror("ANALYZE Failed", str(exc), parent=self.root)

    # ── Multi-Format Exporters ────────────────────────────────────────────────

    def export_results_csv(self) -> None:
        if self._last_result is None or not self._last_result.columns:
            messagebox.showinfo(
                "No Query Results",
                "Run a SELECT query first before exporting results to CSV.",
                parent=self.root,
            )
            return
        path = filedialog.asksaveasfilename(
            parent=self.root,
            title="Export Query Results to CSV",
            defaultextension=".csv",
            filetypes=[("CSV Files", "*.csv")],
        )
        if not path:
            return
        try:
            count = export_result_csv(self._last_result.columns, self._last_result.rows, path)
            self.set_status(f"Exported {count:,} rows to CSV: {Path(path).name}")
        except Exception as exc:
            messagebox.showerror("CSV Export Failed", str(exc), parent=self.root)

    def export_results_json(self) -> None:
        if self._last_result is None or not self._last_result.columns:
            messagebox.showinfo(
                "No Query Results",
                "Run a SELECT query first before exporting results to JSON.",
                parent=self.root,
            )
            return
        path = filedialog.asksaveasfilename(
            parent=self.root,
            title="Export Query Results to JSON",
            defaultextension=".json",
            filetypes=[("JSON Files", "*.json")],
        )
        if not path:
            return
        try:
            count = export_result_json(self._last_result.columns, self._last_result.rows, path)
            self.set_status(f"Exported {count:,} rows to JSON: {Path(path).name}")
        except Exception as exc:
            messagebox.showerror("JSON Export Failed", str(exc), parent=self.root)

    def export_database_sql_dump(self) -> None:
        if not self._require_connection():
            return
        path = filedialog.asksaveasfilename(
            parent=self.root,
            title="Export Full SQLite .SQL Dump",
            defaultextension=".sql",
            filetypes=[("SQL Dump Files", "*.sql")],
        )
        if not path:
            return
        try:
            lines = export_sql_dump(self.manager, path)
            self.set_status(f"Exported full SQL dump ({lines:,} lines) to {Path(path).name}")
        except Exception as exc:
            messagebox.showerror("SQL Dump Export Failed", str(exc), parent=self.root)

    # ── Global Refresh & Shutdown ─────────────────────────────────────────────

    def refresh_all(self) -> None:
        """Re-introspect schema, PRAGMA health, KPI cards, Explorer, ER Canvas, and Data Browser."""
        if not self.manager.is_connected:
            self._current_schema = None
            self._current_health = None
            self.workbench.update_schema(None)
            self.workbench.update_pragma_health(None)
            self.kpi_strip.update_database_metrics(None, None)
            self._sync_transaction_ui()
            return

        self._current_schema = self.introspector.introspect(self.manager)
        self._current_health = self.manager.get_pragma_health()
        self.workbench.update_schema(self._current_schema)
        self.workbench.update_pragma_health(self._current_health)
        self.kpi_strip.update_database_metrics(self._current_schema, self._current_health)
        self.workbench.refresh_data_browser(reset_page=False)
        self._sync_transaction_ui()

    def _require_connection(self) -> bool:
        if not self.manager.is_connected:
            messagebox.showinfo(
                "No Database Open",
                "Open a SQLite database or click '✨ Seed Sample DB' first.",
                parent=self.root,
            )
            return False
        return True

    def on_close(self) -> None:
        if not self._confirm_discard_transaction():
            return
        if self._status_poll_after_id is not None:
            try:
                self.root.after_cancel(self._status_poll_after_id)
            except tk.TclError:
                pass
        self.manager.close()
        self.root.destroy()
