"""Top studio toolbar with Database, Safe Transaction Sandbox, and Export controls."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from typing import Callable, Optional

from src.gui.styles import COLORS, FONTS


class StudioToolbar(ttk.Frame):
    """Grouped top action bar for database lifecycle, transactions, and exports."""

    def __init__(
        self,
        parent: tk.Widget,
        on_open_db: Optional[Callable[[], None]] = None,
        on_new_db: Optional[Callable[[], None]] = None,
        on_seed_demo: Optional[Callable[[], None]] = None,
        on_import_csv: Optional[Callable[[], None]] = None,
        on_begin_txn: Optional[Callable[[], None]] = None,
        on_commit_txn: Optional[Callable[[], None]] = None,
        on_rollback_txn: Optional[Callable[[], None]] = None,
        on_export_csv: Optional[Callable[[], None]] = None,
        on_export_json: Optional[Callable[[], None]] = None,
        on_export_sql: Optional[Callable[[], None]] = None,
    ) -> None:
        super().__init__(parent, style="Surface.TFrame", padding=(10, 8))

        # Group 1: Database actions
        db_group = ttk.Frame(self, style="Surface.TFrame")
        db_group.pack(side=tk.LEFT, padx=(0, 12))

        ttk.Button(
            db_group,
            text="📂 Open SQLite DB...",
            style="Primary.TButton",
            command=on_open_db,
        ).pack(side=tk.LEFT, padx=(0, 6))

        ttk.Button(
            db_group,
            text="🆕 New DB...",
            command=on_new_db,
        ).pack(side=tk.LEFT, padx=(0, 6))

        ttk.Button(
            db_group,
            text="✨ Seed Sample DB",
            command=on_seed_demo,
        ).pack(side=tk.LEFT, padx=(0, 6))

        ttk.Button(
            db_group,
            text="📥 Import CSV -> Table...",
            command=on_import_csv,
        ).pack(side=tk.LEFT)

        ttk.Separator(self, orient=tk.VERTICAL).pack(side=tk.LEFT, fill=tk.Y, padx=8)

        # Group 2: Safe Transaction Sandbox
        txn_group = ttk.Frame(self, style="Surface.TFrame")
        txn_group.pack(side=tk.LEFT, padx=(0, 12))

        self.btn_begin = ttk.Button(
            txn_group,
            text="🛡️ BEGIN Txn",
            command=on_begin_txn,
        )
        self.btn_begin.pack(side=tk.LEFT, padx=(0, 4))

        self.btn_commit = ttk.Button(
            txn_group,
            text="✅ COMMIT",
            style="Success.TButton",
            command=on_commit_txn,
            state=tk.DISABLED,
        )
        self.btn_commit.pack(side=tk.LEFT, padx=(0, 4))

        self.btn_rollback = ttk.Button(
            txn_group,
            text="↩ ROLLBACK",
            style="Danger.TButton",
            command=on_rollback_txn,
            state=tk.DISABLED,
        )
        self.btn_rollback.pack(side=tk.LEFT, padx=(0, 8))

        self.txn_badge = tk.Label(
            txn_group,
            text="AUTOCOMMIT",
            bg=COLORS["emerald_dark"],
            fg=COLORS["emerald"],
            font=FONTS["ui_sm_bold"],
            padx=8,
            pady=4,
            relief="flat",
        )
        self.txn_badge.pack(side=tk.LEFT)

        ttk.Separator(self, orient=tk.VERTICAL).pack(side=tk.LEFT, fill=tk.Y, padx=8)

        # Group 3: Exporters
        export_group = ttk.Frame(self, style="Surface.TFrame")
        export_group.pack(side=tk.RIGHT)

        ttk.Button(
            export_group,
            text="📄 Results CSV",
            command=on_export_csv,
        ).pack(side=tk.LEFT, padx=(0, 5))

        ttk.Button(
            export_group,
            text="🧾 Results JSON",
            command=on_export_json,
        ).pack(side=tk.LEFT, padx=(0, 5))

        ttk.Button(
            export_group,
            text="💾 Full .SQL Dump",
            command=on_export_sql,
        ).pack(side=tk.LEFT)

    def set_transaction_state(self, in_transaction: bool, connected: bool = True) -> None:
        """Update transaction button states and status badge."""
        if not connected:
            self.btn_begin.configure(state=tk.DISABLED)
            self.btn_commit.configure(state=tk.DISABLED)
            self.btn_rollback.configure(state=tk.DISABLED)
            self.txn_badge.configure(
                text="NO DB OPEN",
                bg=COLORS["bg_surface_alt"],
                fg=COLORS["text_muted"],
            )
            return

        if in_transaction:
            self.btn_begin.configure(state=tk.DISABLED)
            self.btn_commit.configure(state=tk.NORMAL)
            self.btn_rollback.configure(state=tk.NORMAL)
            self.txn_badge.configure(
                text="TXN OPEN (UNCOMMITTED)",
                bg=COLORS["coral_dark"],
                fg=COLORS["coral"],
            )
        else:
            self.btn_begin.configure(state=tk.NORMAL)
            self.btn_commit.configure(state=tk.DISABLED)
            self.btn_rollback.configure(state=tk.DISABLED)
            self.txn_badge.configure(
                text="AUTOCOMMIT",
                bg=COLORS["emerald_dark"],
                fg=COLORS["emerald"],
            )
