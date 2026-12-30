"""Application entrypoint with Windows High-DPI awareness."""

from __future__ import annotations

import ctypes
import sys
import tkinter as tk

from src.gui.app import SQLiteWorkbenchApp
from src.utils.logger import get_logger, setup_logging


def enable_windows_high_dpi() -> None:
    """Enable Windows Per-Monitor / System DPI awareness for crisp Tkinter rendering."""
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def main() -> None:
    setup_logging()
    logger = get_logger("main")
    enable_windows_high_dpi()

    root = tk.Tk()
    app = SQLiteWorkbenchApp(root)
    logger.info("SQLite Database Visualizer & Query Workbench launched.")
    root.mainloop()
    _ = app


if __name__ == "__main__":
    main()
