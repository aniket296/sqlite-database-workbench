"""Database Object Explorer sidebar and 5-Tab SQLite Workbench Workspace."""

from __future__ import annotations

import math
import tkinter as tk
from tkinter import messagebox, simpledialog, ttk
from typing import Any, Callable, Optional

from src.core.ddl_builder import generate_create_index_sql, generate_create_table_sql, quote_ident
from src.core.query_engine import format_sql
from src.gui.components.schema_canvas import SchemaCanvas
from src.gui.styles import COLORS, FONTS
from src.models.db_models import (
    ColumnDraft,
    DatabaseSchema,
    PlanSeverity,
    PragmaHealth,
    QueryHistoryEntry,
    QueryResult,
)
from src.utils.config import format_bytes, get_browse_page_size


class WorkbenchTabs(ttk.Frame):
    """Horizontal PanedWindow with Object Explorer sidebar and 5-tab engineering workspace."""

    def __init__(
        self,
        parent: tk.Widget,
        on_execute_sql: Optional[Callable[[str], None]] = None,
        on_save_snippet: Optional[Callable[[str, str], None]] = None,
        on_fetch_table_page: Optional[
            Callable[[str, int, int, str, Optional[str], bool], tuple[list[str], list[tuple[Any, ...]], int]]
        ] = None,
        on_execute_ddl: Optional[Callable[[str], None]] = None,
        on_refresh_health: Optional[Callable[[], None]] = None,
        on_toggle_wal: Optional[Callable[[], None]] = None,
        on_run_vacuum: Optional[Callable[[], None]] = None,
        on_run_analyze: Optional[Callable[[], None]] = None,
    ) -> None:
        super().__init__(parent, style="TFrame")

        self._on_execute_sql = on_execute_sql
        self._on_save_snippet = on_save_snippet
        self._on_fetch_table_page = on_fetch_table_page
        self._on_execute_ddl = on_execute_ddl
        self._on_refresh_health = on_refresh_health
        self._on_toggle_wal = on_toggle_wal
        self._on_run_vacuum = on_run_vacuum
        self._on_run_analyze = on_run_analyze

        self._schema: Optional[DatabaseSchema] = None
        self._snippets_map: dict[str, str] = {}
        self._history_entries: list[QueryHistoryEntry] = []
        self._draft_columns: list[ColumnDraft] = []

        # Data Browser pagination state
        self._browse_page: int = 1
        self._browse_page_size: int = get_browse_page_size()
        self._browse_total_rows: int = 0

        # Horizontal PanedWindow: Left Explorer | Right 5-Tab Notebook
        self.paned = ttk.PanedWindow(self, orient=tk.HORIZONTAL)
        self.paned.pack(fill=tk.BOTH, expand=True)

        self._build_object_explorer()
        self._build_notebook()

    # ── Left Sidebar: Database Object Explorer ────────────────────────────────

    def _build_object_explorer(self) -> None:
        sidebar = ttk.Frame(self.paned, style="Surface.TFrame", padding=8)
        self.paned.add(sidebar, weight=1)

        header = ttk.Frame(sidebar, style="Surface.TFrame")
        header.pack(fill=tk.X, pady=(0, 6))
        ttk.Label(header, text="DATABASE OBJECT EXPLORER", style="Section.TLabel").pack(side=tk.LEFT)

        tree_wrap = ttk.Frame(sidebar, style="Surface.TFrame")
        tree_wrap.pack(fill=tk.BOTH, expand=True)
        tree_wrap.rowconfigure(0, weight=1)
        tree_wrap.columnconfigure(0, weight=1)

        self.explorer_tree = ttk.Treeview(tree_wrap, show="tree", selectmode="browse")
        yscroll = ttk.Scrollbar(tree_wrap, orient=tk.VERTICAL, command=self.explorer_tree.yview)
        self.explorer_tree.configure(yscrollcommand=yscroll.set)
        self.explorer_tree.grid(row=0, column=0, sticky="nsew")
        yscroll.grid(row=0, column=1, sticky="ns")

        self.explorer_tree.bind("<Double-1>", self._on_explorer_double_click)
        self.explorer_tree.bind("<Button-3>", self._on_explorer_right_click)

        # Quick action buttons at bottom of sidebar
        btn_bar = ttk.Frame(sidebar, style="Surface.TFrame")
        btn_bar.pack(fill=tk.X, pady=(6, 0))
        ttk.Button(
            btn_bar,
            text="📑 Browse Data",
            command=self._explorer_browse_selected,
        ).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 4))
        ttk.Button(
            btn_bar,
            text="⚡ SELECT *",
            command=self._explorer_copy_select,
        ).pack(side=tk.LEFT, fill=tk.X, expand=True)

        # Context menu
        self._explorer_menu = tk.Menu(
            self,
            tearoff=0,
            bg=COLORS["bg_surface"],
            fg=COLORS["text_primary"],
            activebackground=COLORS["cyan_dark"],
            activeforeground=COLORS["text_primary"],
        )
        self._explorer_menu.add_command(label="Open in Table Data Browser", command=self._explorer_browse_selected)
        self._explorer_menu.add_command(label="Load SELECT * into SQL Editor", command=self._explorer_copy_select)

    def _get_selected_explorer_table(self) -> Optional[str]:
        sel = self.explorer_tree.selection()
        if not sel:
            return None
        item_id = sel[0]
        tags = self.explorer_tree.item(item_id, "tags")
        for tag in tags:
            if tag.startswith("table::"):
                return tag[len("table::") :]
            if tag.startswith("view::"):
                return tag[len("view::") :]
        return None

    def _on_explorer_double_click(self, _event: tk.Event) -> None:
        self._explorer_browse_selected()

    def _on_explorer_right_click(self, event: tk.Event) -> None:
        row_id = self.explorer_tree.identify_row(event.y)
        if row_id:
            self.explorer_tree.selection_set(row_id)
            if self._get_selected_explorer_table():
                self._explorer_menu.tk_popup(event.x_root, event.y_root)

    def _explorer_browse_selected(self) -> None:
        name = self._get_selected_explorer_table()
        if name:
            self.open_table_in_browser(name)

    def _explorer_copy_select(self) -> None:
        name = self._get_selected_explorer_table()
        if name:
            sql = f"SELECT *\nFROM {quote_ident(name)}\nLIMIT 200;"
            self.set_sql_editor_text(sql)
            self.notebook.select(self.tab_sql)

    # ── Right Pane: 5-Tab Notebook ────────────────────────────────────────────

    def _build_notebook(self) -> None:
        self.notebook = ttk.Notebook(self.paned)
        self.paned.add(self.notebook, weight=4)

        self.tab_er = ttk.Frame(self.notebook, style="TFrame")
        self.tab_sql = ttk.Frame(self.notebook, style="TFrame")
        self.tab_browser = ttk.Frame(self.notebook, style="TFrame")
        self.tab_designer = ttk.Frame(self.notebook, style="TFrame")
        self.tab_pragma = ttk.Frame(self.notebook, style="TFrame")

        self.notebook.add(self.tab_er, text="🗺️ ER Schema Visualizer")
        self.notebook.add(self.tab_sql, text="⚡ SQL Query & EXPLAIN Plan")
        self.notebook.add(self.tab_browser, text="📑 Table Data Browser")
        self.notebook.add(self.tab_designer, text="🛠️ Visual Table & Index Designer")
        self.notebook.add(self.tab_pragma, text="🩺 PRAGMA Health & Maintenance")

        self._build_tab_er()
        self._build_tab_sql()
        self._build_tab_browser()
        self._build_tab_designer()
        self._build_tab_pragma()

    # ── Tab 1: Interactive ER Schema Visualizer ───────────────────────────────

    def _build_tab_er(self) -> None:
        self.schema_canvas = SchemaCanvas(
            self.tab_er,
            on_table_click=self.open_table_in_browser,
        )
        self.schema_canvas.pack(fill=tk.BOTH, expand=True)

    # ── Tab 2: SQL Query & EXPLAIN QUERY PLAN ─────────────────────────────────

    def _build_tab_sql(self) -> None:
        # Action bar
        bar = ttk.Frame(self.tab_sql, style="Surface.TFrame", padding=(8, 6))
        bar.pack(side=tk.TOP, fill=tk.X)

        ttk.Button(
            bar,
            text="▶ Execute (Ctrl+Enter)",
            style="Primary.TButton",
            command=self._trigger_execute_sql,
        ).pack(side=tk.LEFT, padx=(0, 6))

        ttk.Button(
            bar,
            text="✨ Format SQL",
            command=self._format_current_sql,
        ).pack(side=tk.LEFT, padx=(0, 6))

        ttk.Button(
            bar,
            text="📌 Save Snippet",
            command=self._prompt_save_snippet,
        ).pack(side=tk.LEFT, padx=(0, 12))

        ttk.Label(bar, text="Snippets / History:", style="SurfaceMuted.TLabel").pack(side=tk.LEFT, padx=(0, 6))
        self.snippet_var = tk.StringVar()
        self.snippet_combo = ttk.Combobox(
            bar,
            textvariable=self.snippet_var,
            state="readonly",
            width=42,
        )
        self.snippet_combo.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.snippet_combo.bind("<<ComboboxSelected>>", self._on_snippet_or_history_selected)

        # Vertical PanedWindow: Editor | Results | EXPLAIN Plan
        vpaned = ttk.PanedWindow(self.tab_sql, orient=tk.VERTICAL)
        vpaned.pack(side=tk.TOP, fill=tk.BOTH, expand=True, pady=(4, 0))

        # Top: SQL Editor
        editor_frame = ttk.Frame(vpaned, style="Surface.TFrame", padding=4)
        vpaned.add(editor_frame, weight=2)
        editor_frame.rowconfigure(0, weight=1)
        editor_frame.columnconfigure(0, weight=1)

        self.sql_editor = tk.Text(
            editor_frame,
            bg=COLORS["bg_input"],
            fg=COLORS["text_primary"],
            insertbackground=COLORS["cyan"],
            selectbackground=COLORS["cyan_dark"],
            font=FONTS["mono"],
            relief="flat",
            undo=True,
            wrap=tk.NONE,
            height=7,
            padx=8,
            pady=6,
        )
        ed_y = ttk.Scrollbar(editor_frame, orient=tk.VERTICAL, command=self.sql_editor.yview)
        ed_x = ttk.Scrollbar(editor_frame, orient=tk.HORIZONTAL, command=self.sql_editor.xview)
        self.sql_editor.configure(yscrollcommand=ed_y.set, xscrollcommand=ed_x.set)
        self.sql_editor.grid(row=0, column=0, sticky="nsew")
        ed_y.grid(row=0, column=1, sticky="ns")
        ed_x.grid(row=1, column=0, sticky="ew")

        self.sql_editor.bind("<Control-Return>", self._on_ctrl_enter)

        # Middle: Query Results Treeview + Footer
        res_frame = ttk.Frame(vpaned, style="Surface.TFrame", padding=4)
        vpaned.add(res_frame, weight=3)
        res_frame.rowconfigure(0, weight=1)
        res_frame.columnconfigure(0, weight=1)

        self.result_tree = ttk.Treeview(res_frame, show="headings")
        res_y = ttk.Scrollbar(res_frame, orient=tk.VERTICAL, command=self.result_tree.yview)
        res_x = ttk.Scrollbar(res_frame, orient=tk.HORIZONTAL, command=self.result_tree.xview)
        self.result_tree.configure(yscrollcommand=res_y.set, xscrollcommand=res_x.set)
        self.result_tree.grid(row=0, column=0, sticky="nsew")
        res_y.grid(row=0, column=1, sticky="ns")
        res_x.grid(row=1, column=0, sticky="ew")

        self.result_footer_var = tk.StringVar(value="No query executed yet.")
        ttk.Label(
            res_frame,
            textvariable=self.result_footer_var,
            style="SurfaceMuted.TLabel",
        ).grid(row=2, column=0, columnspan=2, sticky="w", pady=(4, 0))

        # Bottom: EXPLAIN QUERY PLAN Diagnostics Treeview
        plan_frame = ttk.Frame(vpaned, style="Surface.TFrame", padding=4)
        vpaned.add(plan_frame, weight=2)
        plan_frame.rowconfigure(1, weight=1)
        plan_frame.columnconfigure(0, weight=1)

        ttk.Label(
            plan_frame,
            text="EXPLAIN QUERY PLAN DIAGNOSTICS",
            style="Section.TLabel",
        ).grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 4))

        plan_cols = ("step", "severity", "detail", "hint")
        self.plan_tree = ttk.Treeview(plan_frame, columns=plan_cols, show="headings", height=5)
        self.plan_tree.heading("step", text="Step")
        self.plan_tree.heading("severity", text="Severity")
        self.plan_tree.heading("detail", text="Plan Detail")
        self.plan_tree.heading("hint", text="Optimization Hint")
        self.plan_tree.column("step", width=60, anchor="center", stretch=False)
        self.plan_tree.column("severity", width=135, anchor="center", stretch=False)
        self.plan_tree.column("detail", width=360, anchor="w")
        self.plan_tree.column("hint", width=420, anchor="w")

        self.plan_tree.tag_configure("FULL_SCAN", foreground=COLORS["coral"])
        self.plan_tree.tag_configure("INDEX_SEEK", foreground=COLORS["emerald"])
        self.plan_tree.tag_configure("COVERING_INDEX", foreground=COLORS["emerald"])
        self.plan_tree.tag_configure("TEMP_BTREE", foreground=COLORS["amber"])
        self.plan_tree.tag_configure("INFO", foreground=COLORS["text_muted"])

        plan_y = ttk.Scrollbar(plan_frame, orient=tk.VERTICAL, command=self.plan_tree.yview)
        self.plan_tree.configure(yscrollcommand=plan_y.set)
        self.plan_tree.grid(row=1, column=0, sticky="nsew")
        plan_y.grid(row=1, column=1, sticky="ns")

    def _on_ctrl_enter(self, _event: tk.Event) -> str:
        self._trigger_execute_sql()
        return "break"

    def _trigger_execute_sql(self) -> None:
        if self._on_execute_sql is not None:
            self._on_execute_sql(self.get_sql_editor_text())

    def _format_current_sql(self) -> None:
        current = self.get_sql_editor_text()
        if current.strip():
            self.set_sql_editor_text(format_sql(current))

    def _prompt_save_snippet(self) -> None:
        sql = self.get_sql_editor_text().strip()
        if not sql:
            messagebox.showinfo("Save Snippet", "Enter a SQL query in the editor before saving a snippet.")
            return
        name = simpledialog.askstring("Save SQL Snippet", "Snippet name:", parent=self)
        if name and name.strip() and self._on_save_snippet is not None:
            self._on_save_snippet(name.strip(), sql)

    def _on_snippet_or_history_selected(self, _event: tk.Event) -> None:
        choice = self.snippet_var.get()
        if choice.startswith("[Snippet] "):
            key = choice[len("[Snippet] ") :]
            if key in self._snippets_map:
                self.set_sql_editor_text(self._snippets_map[key])
        elif choice.startswith("[History #"):
            try:
                idx_str = choice.split("#", 1)[1].split("]", 1)[0]
                idx = int(idx_str) - 1
                if 0 <= idx < len(self._history_entries):
                    self.set_sql_editor_text(self._history_entries[idx].sql)
            except (ValueError, IndexError):
                pass

    def get_sql_editor_text(self) -> str:
        return self.sql_editor.get("1.0", tk.END).strip()

    def set_sql_editor_text(self, sql: str) -> None:
        self.sql_editor.delete("1.0", tk.END)
        self.sql_editor.insert("1.0", sql)

    def update_snippets_and_history(
        self,
        snippets: dict[str, str],
        history: list[QueryHistoryEntry],
    ) -> None:
        self._snippets_map = dict(snippets)
        self._history_entries = list(history)
        items: list[str] = [f"[Snippet] {name}" for name in sorted(snippets.keys())]
        for i, entry in enumerate(history[:25], start=1):
            preview = " ".join(entry.sql.split())
            if len(preview) > 52:
                preview = preview[:49] + "..."
            status_icon = "✓" if entry.success else "✗"
            items.append(f"[History #{i}] {status_icon} {preview}")
        self.snippet_combo["values"] = items

    def display_query_result(self, result: QueryResult) -> None:
        """Render query rows and EXPLAIN QUERY PLAN diagnostics."""
        # Clear result tree
        self.result_tree.delete(*self.result_tree.get_children())
        self.plan_tree.delete(*self.plan_tree.get_children())

        if not result.is_success:
            self.result_tree["columns"] = ("error",)
            self.result_tree.heading("error", text="SQL Error")
            self.result_tree.column("error", width=700, anchor="w")
            self.result_tree.insert("", tk.END, values=(result.error_message or "Unknown error",))
            self.result_footer_var.set(f"Error in {result.elapsed_ms:.2f} ms — {result.error_message}")
            return

        if result.columns:
            self.result_tree["columns"] = result.columns
            for col in result.columns:
                self.result_tree.heading(col, text=col)
                col_w = max(95, min(260, len(col) * 11 + 28))
                self.result_tree.column(col, width=col_w, anchor="w")
            for row in result.rows:
                display_row = [self._format_cell(v) for v in row]
                self.result_tree.insert("", tk.END, values=display_row)

            trunc_note = " (truncated to limit)" if result.truncated else ""
            self.result_footer_var.set(
                f"{result.row_count:,} rows returned{trunc_note} in {result.elapsed_ms:.2f} ms"
            )
        else:
            self.result_tree["columns"] = ("status",)
            self.result_tree.heading("status", text="Execution Summary")
            self.result_tree.column("status", width=650, anchor="w")
            msg = f"Statement executed successfully. Rows affected: {result.rows_affected:,}"
            self.result_tree.insert("", tk.END, values=(msg,))
            self.result_footer_var.set(f"{msg} ({result.elapsed_ms:.2f} ms)")

        # Populate EXPLAIN QUERY PLAN tree
        for step in result.query_plan:
            tag = step.severity.value
            self.plan_tree.insert(
                "",
                tk.END,
                values=(step.step_id, step.severity.value, step.detail, step.hint),
                tags=(tag,),
            )

    @staticmethod
    def _format_cell(value: Any) -> str:
        if value is None:
            return "NULL"
        if isinstance(value, (bytes, bytearray, memoryview)):
            raw = bytes(value)
            return f"<BLOB {len(raw)}B: 0x{raw[:12].hex()}>"
        text = str(value)
        return text if len(text) <= 200 else text[:197] + "..."

    # ── Tab 3: Paginated Table Data Browser ───────────────────────────────────

    def _build_tab_browser(self) -> None:
        controls = ttk.Frame(self.tab_browser, style="Surface.TFrame", padding=(8, 6))
        controls.pack(side=tk.TOP, fill=tk.X)

        ttk.Label(controls, text="Table / View:", style="SurfaceMuted.TLabel").pack(side=tk.LEFT, padx=(0, 4))
        self.browse_table_var = tk.StringVar()
        self.browse_table_combo = ttk.Combobox(
            controls,
            textvariable=self.browse_table_var,
            state="readonly",
            width=22,
        )
        self.browse_table_combo.pack(side=tk.LEFT, padx=(0, 10))
        self.browse_table_combo.bind("<<ComboboxSelected>>", self._on_browse_table_changed)

        ttk.Label(controls, text="Search:", style="SurfaceMuted.TLabel").pack(side=tk.LEFT, padx=(0, 4))
        self.browse_search_var = tk.StringVar()
        search_entry = ttk.Entry(controls, textvariable=self.browse_search_var, width=22)
        search_entry.pack(side=tk.LEFT, padx=(0, 6))
        search_entry.bind("<Return>", lambda _e: self.refresh_data_browser(reset_page=True))

        ttk.Label(controls, text="Sort:", style="SurfaceMuted.TLabel").pack(side=tk.LEFT, padx=(6, 4))
        self.browse_sort_col_var = tk.StringVar()
        self.browse_sort_combo = ttk.Combobox(
            controls,
            textvariable=self.browse_sort_col_var,
            state="readonly",
            width=16,
        )
        self.browse_sort_combo.pack(side=tk.LEFT, padx=(0, 4))

        self.browse_sort_dir_var = tk.StringVar(value="ASC")
        dir_combo = ttk.Combobox(
            controls,
            textvariable=self.browse_sort_dir_var,
            values=["ASC", "DESC"],
            state="readonly",
            width=6,
        )
        dir_combo.pack(side=tk.LEFT, padx=(0, 8))

        ttk.Button(
            controls,
            text="🔍 Apply",
            style="Primary.TButton",
            command=lambda: self.refresh_data_browser(reset_page=True),
        ).pack(side=tk.LEFT, padx=(0, 10))

        # Pagination controls on right
        self.btn_next_page = ttk.Button(controls, text="Next ▶", command=self._browse_next_page)
        self.btn_next_page.pack(side=tk.RIGHT)
        self.browse_page_label = ttk.Label(controls, text="Page 1 of 1", style="Surface.TLabel")
        self.browse_page_label.pack(side=tk.RIGHT, padx=8)
        self.btn_prev_page = ttk.Button(controls, text="◀ Prev", command=self._browse_prev_page)
        self.btn_prev_page.pack(side=tk.RIGHT)

        # Data grid
        grid_wrap = ttk.Frame(self.tab_browser, style="Surface.TFrame", padding=4)
        grid_wrap.pack(side=tk.TOP, fill=tk.BOTH, expand=True, pady=(4, 0))
        grid_wrap.rowconfigure(0, weight=1)
        grid_wrap.columnconfigure(0, weight=1)

        self.browse_tree = ttk.Treeview(grid_wrap, show="headings")
        by = ttk.Scrollbar(grid_wrap, orient=tk.VERTICAL, command=self.browse_tree.yview)
        bx = ttk.Scrollbar(grid_wrap, orient=tk.HORIZONTAL, command=self.browse_tree.xview)
        self.browse_tree.configure(yscrollcommand=by.set, xscrollcommand=bx.set)
        self.browse_tree.grid(row=0, column=0, sticky="nsew")
        by.grid(row=0, column=1, sticky="ns")
        bx.grid(row=1, column=0, sticky="ew")

        self.browse_status_var = tk.StringVar(value="Select a table to browse rows.")
        ttk.Label(
            grid_wrap,
            textvariable=self.browse_status_var,
            style="SurfaceMuted.TLabel",
        ).grid(row=2, column=0, columnspan=2, sticky="w", pady=(4, 0))

    def open_table_in_browser(self, table_name: str) -> None:
        self.browse_table_var.set(table_name)
        self.browse_sort_col_var.set("")
        self.browse_search_var.set("")
        self.notebook.select(self.tab_browser)
        self.refresh_data_browser(reset_page=True)

    def _on_browse_table_changed(self, _event: tk.Event) -> None:
        self.browse_sort_col_var.set("")
        self.refresh_data_browser(reset_page=True)

    def _browse_prev_page(self) -> None:
        if self._browse_page > 1:
            self._browse_page -= 1
            self.refresh_data_browser(reset_page=False)

    def _browse_next_page(self) -> None:
        total_pages = max(1, math.ceil(self._browse_total_rows / self._browse_page_size))
        if self._browse_page < total_pages:
            self._browse_page += 1
            self.refresh_data_browser(reset_page=False)

    def refresh_data_browser(self, reset_page: bool = False) -> None:
        if reset_page:
            self._browse_page = 1
        table_name = self.browse_table_var.get().strip()
        self.browse_tree.delete(*self.browse_tree.get_children())
        if not table_name or self._on_fetch_table_page is None:
            self.browse_page_label.configure(text="Page 1 of 1")
            self.browse_status_var.set("No table selected.")
            return

        sort_col = self.browse_sort_col_var.get().strip() or None
        sort_desc = self.browse_sort_dir_var.get().strip().upper() == "DESC"
        search = self.browse_search_var.get().strip()

        try:
            columns, rows, total = self._on_fetch_table_page(
                table_name,
                self._browse_page,
                self._browse_page_size,
                search,
                sort_col,
                sort_desc,
            )
        except Exception as exc:
            self.browse_status_var.set(f"Error loading '{table_name}': {exc}")
            return

        self._browse_total_rows = total
        self.browse_sort_combo["values"] = [""] + columns
        self.browse_tree["columns"] = columns
        for col in columns:
            self.browse_tree.heading(col, text=col)
            self.browse_tree.column(col, width=max(95, min(240, len(col) * 11 + 28)), anchor="w")

        for row in rows:
            self.browse_tree.insert("", tk.END, values=[self._format_cell(v) for v in row])

        total_pages = max(1, math.ceil(total / self._browse_page_size))
        self.browse_page_label.configure(text=f"Page {self._browse_page} of {total_pages}")
        self.browse_status_var.set(
            f"Showing {len(rows):,} of {total:,} matching rows in '{table_name}'"
        )

    # ── Tab 4: Visual Table & Index Designer ──────────────────────────────────

    def _build_tab_designer(self) -> None:
        container = ttk.Frame(self.tab_designer, style="TFrame", padding=6)
        container.pack(fill=tk.BOTH, expand=True)

        # Top section: Visual Create Table
        tbl_card = ttk.Frame(container, style="Surface.TFrame", padding=10)
        tbl_card.pack(side=tk.TOP, fill=tk.BOTH, expand=True, pady=(0, 8))

        hdr = ttk.Frame(tbl_card, style="Surface.TFrame")
        hdr.pack(fill=tk.X, pady=(0, 6))
        ttk.Label(hdr, text="VISUAL CREATE TABLE DESIGNER", style="Section.TLabel").pack(side=tk.LEFT)

        ttk.Label(hdr, text="Table Name:", style="SurfaceMuted.TLabel").pack(side=tk.LEFT, padx=(18, 4))
        self.ddl_table_name_var = tk.StringVar(value="new_table")
        ttk.Entry(hdr, textvariable=self.ddl_table_name_var, width=24).pack(side=tk.LEFT, padx=(0, 10))

        ttk.Button(hdr, text="Preview DDL", command=self._preview_create_table_ddl).pack(side=tk.RIGHT, padx=(6, 0))
        ttk.Button(
            hdr,
            text="⚡ Execute Create Table",
            style="Primary.TButton",
            command=self._execute_create_table_ddl,
        ).pack(side=tk.RIGHT)

        # Add Column input row
        form = ttk.Frame(tbl_card, style="Surface.TFrame")
        form.pack(fill=tk.X, pady=(0, 6))

        ttk.Label(form, text="Col:", style="SurfaceMuted.TLabel").pack(side=tk.LEFT, padx=(0, 3))
        self.col_name_var = tk.StringVar()
        ttk.Entry(form, textvariable=self.col_name_var, width=14).pack(side=tk.LEFT, padx=(0, 6))

        self.col_type_var = tk.StringVar(value="INTEGER")
        ttk.Combobox(
            form,
            textvariable=self.col_type_var,
            values=["INTEGER", "TEXT", "REAL", "BLOB", "NUMERIC"],
            state="readonly",
            width=9,
        ).pack(side=tk.LEFT, padx=(0, 6))

        self.col_pk_var = tk.BooleanVar(value=False)
        self.col_ai_var = tk.BooleanVar(value=False)
        self.col_nn_var = tk.BooleanVar(value=False)
        self.col_uq_var = tk.BooleanVar(value=False)

        ttk.Checkbutton(form, text="PK", variable=self.col_pk_var).pack(side=tk.LEFT, padx=2)
        ttk.Checkbutton(form, text="AI", variable=self.col_ai_var).pack(side=tk.LEFT, padx=2)
        ttk.Checkbutton(form, text="NN", variable=self.col_nn_var).pack(side=tk.LEFT, padx=2)
        ttk.Checkbutton(form, text="UQ", variable=self.col_uq_var).pack(side=tk.LEFT, padx=(2, 6))

        ttk.Label(form, text="Default:", style="SurfaceMuted.TLabel").pack(side=tk.LEFT, padx=(0, 3))
        self.col_default_var = tk.StringVar()
        ttk.Entry(form, textvariable=self.col_default_var, width=10).pack(side=tk.LEFT, padx=(0, 6))

        ttk.Label(form, text="FK Table:", style="SurfaceMuted.TLabel").pack(side=tk.LEFT, padx=(0, 3))
        self.col_fk_tbl_var = tk.StringVar()
        self.col_fk_tbl_combo = ttk.Combobox(form, textvariable=self.col_fk_tbl_var, width=13)
        self.col_fk_tbl_combo.pack(side=tk.LEFT, padx=(0, 4))

        ttk.Label(form, text="FK Col:", style="SurfaceMuted.TLabel").pack(side=tk.LEFT, padx=(0, 3))
        self.col_fk_col_var = tk.StringVar()
        ttk.Entry(form, textvariable=self.col_fk_col_var, width=11).pack(side=tk.LEFT, padx=(0, 6))

        ttk.Button(form, text="+ Add Column", command=self._add_draft_column).pack(side=tk.LEFT, padx=(0, 4))
        ttk.Button(form, text="Remove", command=self._remove_selected_draft_column).pack(side=tk.LEFT)

        # Draft columns table
        draft_cols = ("name", "type", "flags", "default", "fk")
        self.draft_tree = ttk.Treeview(tbl_card, columns=draft_cols, show="headings", height=5)
        self.draft_tree.heading("name", text="Column Name")
        self.draft_tree.heading("type", text="Type")
        self.draft_tree.heading("flags", text="Constraints")
        self.draft_tree.heading("default", text="Default")
        self.draft_tree.heading("fk", text="Foreign Key Reference")
        self.draft_tree.column("name", width=160)
        self.draft_tree.column("type", width=95, anchor="center")
        self.draft_tree.column("flags", width=140, anchor="center")
        self.draft_tree.column("default", width=110)
        self.draft_tree.column("fk", width=220)
        self.draft_tree.pack(fill=tk.BOTH, expand=True)

        # Bottom section: Visual Create Index + Live SQL DDL Preview
        bottom_card = ttk.Frame(container, style="Surface.TFrame", padding=10)
        bottom_card.pack(side=tk.TOP, fill=tk.BOTH, expand=True)

        idx_bar = ttk.Frame(bottom_card, style="Surface.TFrame")
        idx_bar.pack(fill=tk.X, pady=(0, 8))
        ttk.Label(idx_bar, text="VISUAL CREATE INDEX:", style="Section.TLabel").pack(side=tk.LEFT, padx=(0, 10))

        ttk.Label(idx_bar, text="Index:", style="SurfaceMuted.TLabel").pack(side=tk.LEFT, padx=(0, 3))
        self.idx_name_var = tk.StringVar(value="idx_audit_logs_action")
        ttk.Entry(idx_bar, textvariable=self.idx_name_var, width=22).pack(side=tk.LEFT, padx=(0, 8))

        ttk.Label(idx_bar, text="Table:", style="SurfaceMuted.TLabel").pack(side=tk.LEFT, padx=(0, 3))
        self.idx_table_var = tk.StringVar()
        self.idx_table_combo = ttk.Combobox(idx_bar, textvariable=self.idx_table_var, width=16)
        self.idx_table_combo.pack(side=tk.LEFT, padx=(0, 8))

        ttk.Label(idx_bar, text="Columns (csv):", style="SurfaceMuted.TLabel").pack(side=tk.LEFT, padx=(0, 3))
        self.idx_cols_var = tk.StringVar(value="action")
        ttk.Entry(idx_bar, textvariable=self.idx_cols_var, width=18).pack(side=tk.LEFT, padx=(0, 6))

        self.idx_unique_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(idx_bar, text="Unique", variable=self.idx_unique_var).pack(side=tk.LEFT, padx=(0, 8))

        ttk.Button(
            idx_bar,
            text="⚡ Execute Create Index",
            style="Primary.TButton",
            command=self._execute_create_index_ddl,
        ).pack(side=tk.RIGHT)

        ttk.Label(bottom_card, text="LIVE SQL DDL PREVIEW", style="Section.TLabel").pack(anchor="w", pady=(0, 4))
        self.ddl_preview = tk.Text(
            bottom_card,
            bg=COLORS["bg_input"],
            fg=COLORS["cyan"],
            font=FONTS["mono"],
            height=6,
            relief="flat",
            padx=8,
            pady=6,
        )
        self.ddl_preview.pack(fill=tk.BOTH, expand=True)

    def _add_draft_column(self) -> None:
        name = self.col_name_var.get().strip()
        if not name:
            messagebox.showwarning("Column Name Required", "Please enter a column name.")
            return
        draft = ColumnDraft(
            name=name,
            col_type=self.col_type_var.get(),
            is_pk=self.col_pk_var.get(),
            auto_increment=self.col_ai_var.get(),
            not_null=self.col_nn_var.get(),
            unique=self.col_uq_var.get(),
            default_value=self.col_default_var.get().strip(),
            fk_ref_table=self.col_fk_tbl_var.get().strip(),
            fk_ref_column=self.col_fk_col_var.get().strip(),
        )
        self._draft_columns.append(draft)
        self._refresh_draft_tree()
        self._preview_create_table_ddl()

        # Reset single-column inputs
        self.col_name_var.set("")
        self.col_pk_var.set(False)
        self.col_ai_var.set(False)
        self.col_nn_var.set(False)
        self.col_uq_var.set(False)
        self.col_default_var.set("")

    def _remove_selected_draft_column(self) -> None:
        sel = self.draft_tree.selection()
        if not sel:
            return
        idx = self.draft_tree.index(sel[0])
        if 0 <= idx < len(self._draft_columns):
            self._draft_columns.pop(idx)
            self._refresh_draft_tree()
            if self._draft_columns:
                self._preview_create_table_ddl()
            else:
                self.ddl_preview.delete("1.0", tk.END)

    def _refresh_draft_tree(self) -> None:
        self.draft_tree.delete(*self.draft_tree.get_children())
        for col in self._draft_columns:
            flags: list[str] = []
            if col.is_pk:
                flags.append("PK")
            if col.auto_increment:
                flags.append("AI")
            if col.not_null:
                flags.append("NN")
            if col.unique:
                flags.append("UQ")
            fk_str = f"{col.fk_ref_table}({col.fk_ref_column})" if (col.fk_ref_table and col.fk_ref_column) else ""
            self.draft_tree.insert(
                "",
                tk.END,
                values=(col.name, col.col_type, ", ".join(flags), col.default_value, fk_str),
            )

    def _preview_create_table_ddl(self) -> Optional[str]:
        try:
            ddl = generate_create_table_sql(self.ddl_table_name_var.get(), self._draft_columns)
        except ValueError as exc:
            self.ddl_preview.delete("1.0", tk.END)
            self.ddl_preview.insert("1.0", f"-- {exc}")
            return None
        self.ddl_preview.delete("1.0", tk.END)
        self.ddl_preview.insert("1.0", ddl)
        return ddl

    def _execute_create_table_ddl(self) -> None:
        ddl = self._preview_create_table_ddl()
        if ddl and self._on_execute_ddl is not None:
            self._on_execute_ddl(ddl)

    def _execute_create_index_ddl(self) -> None:
        cols = [c.strip() for c in self.idx_cols_var.get().split(",") if c.strip()]
        try:
            ddl = generate_create_index_sql(
                self.idx_name_var.get(),
                self.idx_table_var.get(),
                cols,
                unique=self.idx_unique_var.get(),
            )
        except ValueError as exc:
            messagebox.showwarning("Invalid Index Specification", str(exc))
            return
        self.ddl_preview.delete("1.0", tk.END)
        self.ddl_preview.insert("1.0", ddl)
        if self._on_execute_ddl is not None:
            self._on_execute_ddl(ddl)

    # ── Tab 5: PRAGMA Health & Maintenance ────────────────────────────────────

    def _build_tab_pragma(self) -> None:
        wrap = ttk.Frame(self.tab_pragma, style="TFrame", padding=12)
        wrap.pack(fill=tk.BOTH, expand=True)

        actions = ttk.Frame(wrap, style="Surface.TFrame", padding=10)
        actions.pack(side=tk.TOP, fill=tk.X, pady=(0, 10))
        ttk.Label(actions, text="PRAGMA HEALTH & MAINTENANCE ENGINE", style="Section.TLabel").pack(
            side=tk.LEFT, padx=(0, 16)
        )

        ttk.Button(actions, text="🔄 Refresh Health", command=self._on_refresh_health).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(
            actions,
            text="⚡ Toggle WAL / DELETE",
            style="Primary.TButton",
            command=self._on_toggle_wal,
        ).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(actions, text="🧹 Run VACUUM", command=self._on_run_vacuum).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(actions, text="📊 Run ANALYZE", command=self._on_run_analyze).pack(side=tk.LEFT)

        card = ttk.Frame(wrap, style="Surface.TFrame", padding=14)
        card.pack(side=tk.TOP, fill=tk.BOTH, expand=True)
        card.columnconfigure(1, weight=1)

        self._pragma_vars: dict[str, tuple[tk.StringVar, tk.Label]] = {}
        rows_spec = [
            ("db_path", "Database File Path"),
            ("sqlite_version", "SQLite Engine Version"),
            ("file_size", "File Size on Disk"),
            ("journal_mode", "Journal Mode"),
            ("foreign_keys", "Foreign Keys Enforced"),
            ("pages", "Page Size / Page Count"),
            ("freelist", "Freelist / Fragmentation %"),
            ("integrity", "Integrity Check"),
        ]

        for r_idx, (key, label_text) in enumerate(rows_spec):
            tk.Label(
                card,
                text=f"{label_text}:",
                bg=COLORS["bg_surface"],
                fg=COLORS["text_muted"],
                font=FONTS["ui_bold"],
                anchor="w",
                width=26,
            ).grid(row=r_idx, column=0, sticky="w", pady=6, padx=(0, 12))

            var = tk.StringVar(value="—")
            val_lbl = tk.Label(
                card,
                textvariable=var,
                bg=COLORS["bg_surface"],
                fg=COLORS["text_primary"],
                font=FONTS["mono"],
                anchor="w",
            )
            val_lbl.grid(row=r_idx, column=1, sticky="w", pady=6)
            self._pragma_vars[key] = (var, val_lbl)

    def update_pragma_health(self, health: Optional[PragmaHealth]) -> None:
        """Populate Tab 5 PRAGMA diagnostics labels."""
        if health is None:
            for var, lbl in self._pragma_vars.values():
                var.set("—")
                lbl.configure(fg=COLORS["text_muted"])
            return

        self._set_pragma_row("db_path", health.db_path or "—", COLORS["text_primary"])
        self._set_pragma_row("sqlite_version", f"SQLite {health.sqlite_version}", COLORS["cyan"])
        self._set_pragma_row("file_size", format_bytes(health.file_size_bytes), COLORS["text_primary"])
        j_color = COLORS["amber"] if health.journal_mode.upper() == "WAL" else COLORS["emerald"]
        self._set_pragma_row("journal_mode", health.journal_mode.upper(), j_color)
        fk_str = "ON (Enforced)" if health.foreign_keys_enabled else "OFF"
        self._set_pragma_row("foreign_keys", fk_str, COLORS["emerald"] if health.foreign_keys_enabled else COLORS["coral"])
        self._set_pragma_row("pages", f"{health.page_size:,} B  /  {health.page_count:,} pages", COLORS["text_primary"])
        frag_color = COLORS["amber"] if health.fragmentation_pct > 15.0 else COLORS["emerald"]
        self._set_pragma_row(
            "freelist",
            f"{health.freelist_count:,} free pages ({health.fragmentation_pct:.2f}%)",
            frag_color,
        )
        ok_color = COLORS["emerald"] if health.integrity_status == "ok" else COLORS["coral"]
        self._set_pragma_row("integrity", health.integrity_status, ok_color)

    def _set_pragma_row(self, key: str, text: str, color: str) -> None:
        var, lbl = self._pragma_vars[key]
        var.set(text)
        lbl.configure(fg=color)

    # ── Schema Synchronization Across Sidebar + All Tabs ──────────────────────

    def update_schema(self, schema: Optional[DatabaseSchema]) -> None:
        """Refresh Object Explorer, ER Canvas, Data Browser dropdowns, and DDL Designer pickers."""
        self._schema = schema
        self.schema_canvas.set_schema(schema)

        # Rebuild Explorer Tree
        self.explorer_tree.delete(*self.explorer_tree.get_children())
        if schema is None:
            self.browse_table_combo["values"] = []
            self.col_fk_tbl_combo["values"] = []
            self.idx_table_combo["values"] = []
            return

        tables_node = self.explorer_tree.insert("", tk.END, text=f"Tables ({schema.table_count})", open=True)
        for tbl in schema.tables:
            t_node = self.explorer_tree.insert(
                tables_node,
                tk.END,
                text=f"📋 {tbl.name} ({tbl.row_count:,})",
                tags=(f"table::{tbl.name}",),
                open=False,
            )
            for col in tbl.columns:
                badges = []
                if col.is_pk:
                    badges.append("PK")
                if col.is_fk:
                    badges.append("FK")
                badge_txt = f" [{'/'.join(badges)}]" if badges else ""
                self.explorer_tree.insert(
                    t_node,
                    tk.END,
                    text=f"• {col.name}: {col.col_type}{badge_txt}",
                    tags=(f"table::{tbl.name}",),
                )

        views_node = self.explorer_tree.insert("", tk.END, text=f"Views ({len(schema.views)})", open=True)
        for view in schema.views:
            self.explorer_tree.insert(
                views_node,
                tk.END,
                text=f"👁 {view.name}",
                tags=(f"view::{view.name}",),
            )

        indexes_node = self.explorer_tree.insert(
            "", tk.END, text=f"Indexes ({schema.total_indexes})", open=False
        )
        for tbl in schema.tables:
            for idx in tbl.indexes:
                uq = " [UNIQUE]" if idx.unique else ""
                cols_txt = ", ".join(idx.columns)
                self.explorer_tree.insert(
                    indexes_node,
                    tk.END,
                    text=f"⚡ {idx.name} on {tbl.name}({cols_txt}){uq}",
                )

        triggers_node = self.explorer_tree.insert(
            "", tk.END, text=f"Triggers ({len(schema.triggers)})", open=False
        )
        for trg in schema.triggers:
            self.explorer_tree.insert(
                triggers_node,
                tk.END,
                text=f"⚙ {trg.name} ({trg.table_name})",
            )

        # Update table pickers
        table_names = [t.name for t in schema.tables]
        view_names = [v.name for v in schema.views]
        self.browse_table_combo["values"] = table_names + view_names
        self.col_fk_tbl_combo["values"] = [""] + table_names
        self.idx_table_combo["values"] = table_names

        if table_names and self.browse_table_var.get() not in (table_names + view_names):
            self.browse_table_var.set(table_names[0])
        if table_names and self.idx_table_var.get() not in table_names:
            self.idx_table_var.set("audit_logs" if "audit_logs" in table_names else table_names[0])
