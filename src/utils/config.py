"""Configuration loader and local workbench vault path management."""

from __future__ import annotations

import os
from pathlib import Path
import tempfile
from dotenv import load_dotenv


def _load_env() -> None:
    """Load .env from the project root if present without overriding OS env vars."""
    project_root = Path(__file__).resolve().parent.parent.parent
    env_path = project_root / ".env"
    if env_path.exists():
        load_dotenv(dotenv_path=env_path, override=False)


_load_env()


def get_workbench_dir() -> Path:
    """Return and ensure the local studio vault directory (~/.sqlite_workbench/)."""
    custom_home = os.getenv("SQLITE_WORKBENCH_HOME")
    candidates = [Path(custom_home)] if custom_home else []
    candidates.append(Path.home() / ".sqlite_workbench")
    candidates.append(Path(tempfile.gettempdir()) / ".sqlite_workbench")

    for candidate in candidates:
        try:
            candidate.mkdir(parents=True, exist_ok=True)
            return candidate
        except OSError:
            continue

    return candidates[-1]


def get_demo_db_dir() -> Path:
    """Return and ensure the demo database directory (~/.sqlite_workbench/demo_db/)."""
    demo_dir = get_workbench_dir() / "demo_db"
    demo_dir.mkdir(parents=True, exist_ok=True)
    return demo_dir


def get_history_path() -> Path:
    """Return the path to ~/.sqlite_workbench/query_history.json."""
    return get_workbench_dir() / "query_history.json"


def get_snippets_path() -> Path:
    """Return the path to ~/.sqlite_workbench/saved_snippets.json."""
    return get_workbench_dir() / "saved_snippets.json"


def get_log_path() -> Path:
    """Return the path to ~/.sqlite_workbench/app.log."""
    return get_workbench_dir() / "app.log"


def _get_int_env(key: str, default: int, minimum: int = 1) -> int:
    raw = os.getenv(key)
    if raw is None:
        return default
    try:
        value = int(raw.strip())
        return max(minimum, value)
    except ValueError:
        return default


def get_app_log_level() -> str:
    """Return configured log level string (default: INFO)."""
    return os.getenv("APP_LOG_LEVEL", "INFO").strip().upper() or "INFO"


def get_browse_page_size() -> int:
    """Return default pagination size for the Table Data Browser."""
    return _get_int_env("BROWSE_PAGE_SIZE", default=200, minimum=10)


def get_query_max_rows() -> int:
    """Return maximum rows fetched per SQL query execution."""
    return _get_int_env("QUERY_MAX_ROWS", default=5000, minimum=50)


def get_history_max_items() -> int:
    """Return maximum number of persisted query history entries."""
    return _get_int_env("HISTORY_MAX_ITEMS", default=100, minimum=10)


def format_bytes(size_bytes: int) -> str:
    """Format a byte count into a human-readable string (B, KB, MB, GB)."""
    if size_bytes < 0:
        return "0 B"
    if size_bytes < 1024:
        return f"{size_bytes} B"
    value = float(size_bytes)
    for unit in ("KB", "MB", "GB", "TB"):
        value /= 1024.0
        if value < 1024.0 or unit == "TB":
            return f"{value:.1f} {unit}" if value < 100 else f"{value:.0f} {unit}"
    return f"{size_bytes} B"
