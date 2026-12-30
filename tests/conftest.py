"""Shared pytest fixtures for SQLite Database Workbench unit tests."""

from __future__ import annotations

from pathlib import Path
from typing import Iterator

import pytest

from src.core.query_engine import QueryWorkbenchEngine
from src.core.schema_introspector import SchemaIntrospector
from src.core.sqlite_manager import SQLiteConnectionManager


@pytest.fixture()
def temp_db_path(tmp_path: Path) -> Path:
    """Return an isolated temporary SQLite database path."""
    return tmp_path / "test.db"


@pytest.fixture()
def db_manager(temp_db_path: Path) -> Iterator[SQLiteConnectionManager]:
    """Provide an open SQLiteConnectionManager bound to an isolated temporary DB."""
    manager = SQLiteConnectionManager()
    manager.open_database(str(temp_db_path))
    yield manager
    manager.close()


@pytest.fixture()
def introspector() -> SchemaIntrospector:
    """Provide a fresh SchemaIntrospector instance."""
    return SchemaIntrospector()


@pytest.fixture()
def query_engine(tmp_path: Path) -> QueryWorkbenchEngine:
    """Provide a QueryWorkbenchEngine pointed at isolated temporary history/snippets files."""
    return QueryWorkbenchEngine(
        history_path=tmp_path / "query_history.json",
        snippets_path=tmp_path / "saved_snippets.json",
        max_history=50,
    )
