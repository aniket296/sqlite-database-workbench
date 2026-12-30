"""Deep Carbon-Graphite & Electric Cyan-Coral theme configuration for Tkinter/TTK."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk


COLORS = {
    "bg_canvas": "#0F1117",        # Deep Carbon-Graphite Canvas
    "bg_surface": "#171B24",       # Elevated Panel / Card Surface
    "bg_surface_alt": "#1E2430",   # Hover / Selected Surface
    "bg_input": "#12161F",         # Text Editor / Entry Background
    "border": "#283040",           # Structural Border / Divider
    "cyan": "#06B6D4",             # Primary Brand Accent (Electric Cyan)
    "cyan_hover": "#22D3EE",       # Brighter Cyan hover
    "cyan_dark": "#0E7490",        # Deep Cyan pressed / badge bg
    "coral": "#FF6B6B",            # Secondary Accent (Warm Coral)
    "coral_dark": "#7F1D1D",       # Coral warning banner fill
    "emerald": "#10B981",          # Success Accent (Emerald)
    "emerald_dark": "#064E3B",     # Emerald badge fill
    "amber": "#F59E0B",            # Metadata Accent (Amber)
    "amber_dark": "#78350F",       # Amber badge fill
    "text_primary": "#F8FAFC",     # Primary Text
    "text_muted": "#94A3B8",       # Muted Text
    "text_dark": "#0B0E14",        # High-contrast text on bright badges
}

FONTS = {
    "ui": ("Segoe UI", 9),
    "ui_bold": ("Segoe UI", 9, "bold"),
    "ui_sm": ("Segoe UI", 8),
    "ui_sm_bold": ("Segoe UI", 8, "bold"),
    "ui_lg": ("Segoe UI", 11, "bold"),
    "kpi_val": ("Segoe UI", 14, "bold"),
    "kpi_title": ("Segoe UI", 8, "bold"),
    "mono": ("Consolas", 10),
    "mono_sm": ("Consolas", 9),
    "mono_bold": ("Consolas", 9, "bold"),
}


def apply_studio_theme(root: tk.Tk) -> ttk.Style:
    """Apply the Deep Carbon-Graphite & Electric Cyan-Coral theme to the root Tk window."""
    root.configure(bg=COLORS["bg_canvas"])
    style = ttk.Style(root)
    style.theme_use("clam")

    # Base widget defaults
    style.configure(
        ".",
        background=COLORS["bg_canvas"],
        foreground=COLORS["text_primary"],
        font=FONTS["ui"],
        bordercolor=COLORS["border"],
        darkcolor=COLORS["bg_canvas"],
        lightcolor=COLORS["bg_surface"],
        troughcolor=COLORS["bg_canvas"],
        focuscolor=COLORS["cyan"],
    )

    # Frames & PanedWindows
    style.configure("TFrame", background=COLORS["bg_canvas"])
    style.configure("Surface.TFrame", background=COLORS["bg_surface"])
    style.configure(
        "Card.TFrame",
        background=COLORS["bg_surface"],
        relief="solid",
        borderwidth=1,
    )
    style.configure("TPanedwindow", background=COLORS["border"])
    style.configure("Sash", sashthickness=5, gripcount=0)

    # Labels
    style.configure("TLabel", background=COLORS["bg_canvas"], foreground=COLORS["text_primary"])
    style.configure("Surface.TLabel", background=COLORS["bg_surface"], foreground=COLORS["text_primary"])
    style.configure("Muted.TLabel", background=COLORS["bg_canvas"], foreground=COLORS["text_muted"], font=FONTS["ui_sm"])
    style.configure("SurfaceMuted.TLabel", background=COLORS["bg_surface"], foreground=COLORS["text_muted"], font=FONTS["ui_sm"])
    style.configure("Section.TLabel", background=COLORS["bg_surface"], foreground=COLORS["cyan"], font=FONTS["ui_bold"])
    style.configure("KpiTitle.TLabel", background=COLORS["bg_surface"], foreground=COLORS["text_muted"], font=FONTS["kpi_title"])
    style.configure("KpiValue.TLabel", background=COLORS["bg_surface"], foreground=COLORS["text_primary"], font=FONTS["kpi_val"])
    style.configure("KpiCyan.TLabel", background=COLORS["bg_surface"], foreground=COLORS["cyan"], font=FONTS["kpi_val"])
    style.configure("KpiSub.TLabel", background=COLORS["bg_surface"], foreground=COLORS["text_muted"], font=FONTS["ui_sm"])

    # Buttons
    style.configure(
        "TButton",
        background=COLORS["bg_surface_alt"],
        foreground=COLORS["text_primary"],
        bordercolor=COLORS["border"],
        borderwidth=1,
        padding=(10, 5),
        font=FONTS["ui"],
    )
    style.map(
        "TButton",
        background=[("active", COLORS["border"]), ("pressed", COLORS["cyan_dark"]), ("disabled", COLORS["bg_surface"])],
        foreground=[("disabled", COLORS["text_muted"])],
    )

    style.configure(
        "Primary.TButton",
        background=COLORS["cyan"],
        foreground=COLORS["text_dark"],
        bordercolor=COLORS["cyan"],
        borderwidth=1,
        padding=(10, 5),
        font=FONTS["ui_bold"],
    )
    style.map(
        "Primary.TButton",
        background=[("active", COLORS["cyan_hover"]), ("pressed", COLORS["cyan_dark"]), ("disabled", COLORS["border"])],
        foreground=[("disabled", COLORS["text_muted"])],
    )

    style.configure(
        "Danger.TButton",
        background=COLORS["coral"],
        foreground=COLORS["text_dark"],
        bordercolor=COLORS["coral"],
        borderwidth=1,
        padding=(10, 5),
        font=FONTS["ui_bold"],
    )
    style.map(
        "Danger.TButton",
        background=[("active", "#FF8787"), ("pressed", COLORS["coral_dark"]), ("disabled", COLORS["border"])],
        foreground=[("disabled", COLORS["text_muted"])],
    )

    style.configure(
        "Success.TButton",
        background=COLORS["emerald"],
        foreground=COLORS["text_dark"],
        bordercolor=COLORS["emerald"],
        borderwidth=1,
        padding=(10, 5),
        font=FONTS["ui_bold"],
    )
    style.map(
        "Success.TButton",
        background=[("active", "#34D399"), ("pressed", COLORS["emerald_dark"]), ("disabled", COLORS["border"])],
        foreground=[("disabled", COLORS["text_muted"])],
    )

    # Entries, Comboboxes, Checkbuttons
    style.configure(
        "TEntry",
        fieldbackground=COLORS["bg_input"],
        foreground=COLORS["text_primary"],
        insertcolor=COLORS["cyan"],
        bordercolor=COLORS["border"],
        padding=(6, 4),
    )
    style.configure(
        "TCombobox",
        fieldbackground=COLORS["bg_input"],
        background=COLORS["bg_surface_alt"],
        foreground=COLORS["text_primary"],
        arrowcolor=COLORS["cyan"],
        bordercolor=COLORS["border"],
        padding=(6, 4),
    )
    style.map(
        "TCombobox",
        fieldbackground=[("readonly", COLORS["bg_input"])],
        foreground=[("readonly", COLORS["text_primary"])],
    )
    style.configure(
        "TCheckbutton",
        background=COLORS["bg_surface"],
        foreground=COLORS["text_primary"],
    )
    style.map("TCheckbutton", background=[("active", COLORS["bg_surface"])])

    # Notebook
    style.configure(
        "TNotebook",
        background=COLORS["bg_canvas"],
        bordercolor=COLORS["border"],
        tabmargins=(2, 4, 2, 0),
    )
    style.configure(
        "TNotebook.Tab",
        background=COLORS["bg_surface"],
        foreground=COLORS["text_muted"],
        padding=(14, 7),
        font=FONTS["ui_bold"],
        bordercolor=COLORS["border"],
    )
    style.map(
        "TNotebook.Tab",
        background=[("selected", COLORS["bg_surface_alt"]), ("active", COLORS["border"])],
        foreground=[("selected", COLORS["cyan"]), ("active", COLORS["text_primary"])],
    )

    # Treeview
    style.configure(
        "Treeview",
        background=COLORS["bg_input"],
        fieldbackground=COLORS["bg_input"],
        foreground=COLORS["text_primary"],
        bordercolor=COLORS["border"],
        rowheight=24,
        font=FONTS["mono_sm"],
    )
    style.configure(
        "Treeview.Heading",
        background=COLORS["bg_surface"],
        foreground=COLORS["cyan"],
        bordercolor=COLORS["border"],
        font=FONTS["ui_bold"],
        padding=(6, 5),
    )
    style.map(
        "Treeview",
        background=[("selected", COLORS["cyan_dark"])],
        foreground=[("selected", COLORS["text_primary"])],
    )
    style.map(
        "Treeview.Heading",
        background=[("active", COLORS["bg_surface_alt"])],
    )

    # Scrollbars
    style.configure(
        "Vertical.TScrollbar",
        background=COLORS["bg_surface_alt"],
        troughcolor=COLORS["bg_canvas"],
        bordercolor=COLORS["border"],
        arrowcolor=COLORS["text_muted"],
    )
    style.configure(
        "Horizontal.TScrollbar",
        background=COLORS["bg_surface_alt"],
        troughcolor=COLORS["bg_canvas"],
        bordercolor=COLORS["border"],
        arrowcolor=COLORS["text_muted"],
    )

    return style
