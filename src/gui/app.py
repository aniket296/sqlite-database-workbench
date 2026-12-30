"""Main SQLite Database Visualizer & Query Workbench Tkinter Application Shell."""

from __future__ import annotations

from pathlib import Path
import sys
import tkinter as tk
from tkinter import ttk
from typing import Optional

from src.core.query_engine import QueryWorkbenchEngine
from src.core.schema_introspector import SchemaIntrospector
from src.core.sqlite_manager import SQLiteConnectionManager
from src.gui.components.kpi_strip import KpiStrip
from src.gui.components.toolbar import StudioToolbar
from src.gui.styles import COLORS, FONTS, apply_studio_theme
from src.utils.logger import get_logger

logger = get_logger("gui.app")


def resolve_asset_path(relative_path: str) -> Path:
    """Resolve bundled asset paths cleanly in both source and PyInstaller builds."""
    if hasattr(sys, "_MEIPASS"):
        base = Path(getattr(sys, "_MEIPASS"))
    else:
        base = Path(__file__).resolve().parent.parent.parent
    return base / relative_path


class SQLiteWorkbenchApp:
    """Top-level desktop window for SQLite Database Visualizer & Query Workbench."""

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

        # Top toolbar
        self.toolbar = StudioToolbar(self.root)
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

        # Main workspace container (populated by WorkbenchTabs in Sub-Phase 3.4)
        self.workspace_container = ttk.Frame(self.root, style="TFrame")
        self.workspace_container.pack(side=tk.TOP, fill=tk.BOTH, expand=True, padx=10, pady=(2, 6))

        # Status bar
        self.status_var = tk.StringVar(value="Ready — Open a SQLite database or click '✨ Seed Sample DB'.")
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

    def _apply_window_icon(self) -> None:
        icon_path = resolve_asset_path("assets/app_icon.ico")
        if icon_path.exists():
            try:
                self.root.iconbitmap(default=str(icon_path))
            except tk.TclError as exc:
                logger.debug("Could not set window icon: %s", exc)

    def set_status(self, message: str) -> None:
        self.status_var.set(message)

    def on_close(self) -> None:
        self.manager.close()
        self.root.destroy()
