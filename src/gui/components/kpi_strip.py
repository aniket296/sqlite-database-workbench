"""5-Card Database Telemetry KPI Strip for SQLite Database Workbench."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from typing import Optional

from src.gui.styles import COLORS, FONTS
from src.models.db_models import DatabaseSchema, PragmaHealth, QueryResult
from src.utils.config import format_bytes


class KpiStrip(ttk.Frame):
    """Displays 5 elevated database telemetry KPI cards."""

    def __init__(self, parent: tk.Widget) -> None:
        super().__init__(parent, style="TFrame", padding=(10, 6))
        self.columnconfigure((0, 1, 2, 3, 4), weight=1, uniform="kpi")

        self._cards: dict[str, tuple[tk.Label, tk.Label]] = {}

        specs = [
            ("tables", "TABLES & VIEWS", "0 / 0", "No database loaded", COLORS["cyan"]),
            ("rows", "TOTAL ROWS", "0", "Across user tables", COLORS["text_primary"]),
            ("indexes", "INDEXES & FOREIGN KEYS", "0 idx / 0 FK", "Schema relations", COLORS["amber"]),
            ("storage", "FILE SIZE & JOURNAL", "0 B • —", "PRAGMA status", COLORS["emerald"]),
            ("query", "LAST QUERY SPEED", "—", "Run a query to profile", COLORS["text_primary"]),
        ]

        for col_idx, (key, title, initial_val, initial_sub, accent) in enumerate(specs):
            card = tk.Frame(
                self,
                bg=COLORS["bg_surface"],
                highlightbackground=COLORS["border"],
                highlightthickness=1,
                padx=12,
                pady=8,
            )
            card.grid(row=0, column=col_idx, sticky="nsew", padx=(0 if col_idx == 0 else 6, 0))

            tk.Label(
                card,
                text=title,
                bg=COLORS["bg_surface"],
                fg=COLORS["text_muted"],
                font=FONTS["kpi_title"],
                anchor="w",
            ).pack(fill=tk.X)

            val_lbl = tk.Label(
                card,
                text=initial_val,
                bg=COLORS["bg_surface"],
                fg=accent,
                font=FONTS["kpi_val"],
                anchor="w",
            )
            val_lbl.pack(fill=tk.X, pady=(2, 0))

            sub_lbl = tk.Label(
                card,
                text=initial_sub,
                bg=COLORS["bg_surface"],
                fg=COLORS["text_muted"],
                font=FONTS["ui_sm"],
                anchor="w",
            )
            sub_lbl.pack(fill=tk.X)

            self._cards[key] = (val_lbl, sub_lbl)

    def update_database_metrics(
        self,
        schema: Optional[DatabaseSchema],
        health: Optional[PragmaHealth],
    ) -> None:
        """Refresh the first 4 KPI cards from introspected schema and PRAGMA health."""
        if schema is None:
            self._set_card("tables", "0 / 0", "No database loaded", COLORS["cyan"])
            self._set_card("rows", "0", "Across user tables", COLORS["text_primary"])
            self._set_card("indexes", "0 idx / 0 FK", "Schema relations", COLORS["amber"])
        else:
            self._set_card(
                "tables",
                f"{schema.table_count} tbl / {len(schema.views)} vw",
                f"{len(schema.triggers)} triggers",
                COLORS["cyan"],
            )
            self._set_card(
                "rows",
                f"{schema.total_rows:,}",
                f"Across {schema.table_count} user tables",
                COLORS["text_primary"],
            )
            self._set_card(
                "indexes",
                f"{schema.total_indexes} idx / {schema.total_foreign_keys} FK",
                "Foreign keys enforced" if (health and health.foreign_keys_enabled) else "FK check pending",
                COLORS["amber"],
            )

        if health is None:
            self._set_card("storage", "0 B • —", "PRAGMA status", COLORS["text_muted"])
        else:
            size_str = format_bytes(health.file_size_bytes)
            j_mode = health.journal_mode.upper()
            accent = COLORS["amber"] if j_mode == "WAL" else COLORS["emerald"]
            integrity_note = (
                f"Integrity: ok • {health.fragmentation_pct:.1f}% free"
                if health.integrity_status == "ok"
                else f"Integrity: {health.integrity_status}"
            )
            self._set_card("storage", f"{size_str} • {j_mode}", integrity_note, accent)

    def update_query_metric(self, result: Optional[QueryResult]) -> None:
        """Refresh the 5th KPI card with last query latency and EXPLAIN scan badge."""
        if result is None:
            self._set_card("query", "—", "Run a query to profile", COLORS["text_primary"])
            return

        if not result.is_success:
            self._set_card("query", f"{result.elapsed_ms:.2f} ms", "ERROR ❌", COLORS["coral"])
            return

        if result.query_plan:
            if result.has_full_scan:
                badge = "SCAN ⚠️"
                color = COLORS["coral"]
            else:
                badge = "INDEXED ✅"
                color = COLORS["emerald"]
            self._set_card(
                "query",
                f"{result.elapsed_ms:.2f} ms  {badge}",
                f"{result.row_count:,} rows returned",
                color,
            )
        else:
            self._set_card(
                "query",
                f"{result.elapsed_ms:.2f} ms",
                f"{result.rows_affected:,} rows affected" if not result.columns else f"{result.row_count:,} rows",
                COLORS["cyan"],
            )

    def _set_card(self, key: str, value: str, subtitle: str, color: str) -> None:
        val_lbl, sub_lbl = self._cards[key]
        val_lbl.configure(text=value, fg=color)
        sub_lbl.configure(text=subtitle)
