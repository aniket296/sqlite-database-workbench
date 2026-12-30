"""Strongly-typed domain models for SQLite Database Visualizer & Query Workbench."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Optional


class PlanSeverity(Enum):
    """Classification severity for SQLite EXPLAIN QUERY PLAN steps."""

    INDEX_SEEK = "INDEX_SEEK"
    COVERING_INDEX = "COVERING_INDEX"
    TEMP_BTREE = "TEMP_BTREE"
    FULL_SCAN = "FULL_SCAN"
    INFO = "INFO"


@dataclass
class ColumnInfo:
    """Metadata describing a single column in a SQLite table."""

    cid: int
    name: str
    col_type: str
    not_null: bool = False
    default_value: Optional[str] = None
    is_pk: bool = False
    is_fk: bool = False
    is_unique: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "cid": self.cid,
            "name": self.name,
            "col_type": self.col_type,
            "not_null": self.not_null,
            "default_value": self.default_value,
            "is_pk": self.is_pk,
            "is_fk": self.is_fk,
            "is_unique": self.is_unique,
        }


@dataclass
class ForeignKeyInfo:
    """Metadata describing a Foreign Key relationship between two tables."""

    fk_id: int
    from_table: str
    from_column: str
    to_table: str
    to_column: str
    on_update: str = "NO ACTION"
    on_delete: str = "NO ACTION"

    def to_dict(self) -> dict[str, Any]:
        return {
            "fk_id": self.fk_id,
            "from_table": self.from_table,
            "from_column": self.from_column,
            "to_table": self.to_table,
            "to_column": self.to_column,
            "on_update": self.on_update,
            "on_delete": self.on_delete,
        }


@dataclass
class IndexInfo:
    """Metadata describing an index on a SQLite table."""

    name: str
    table_name: str
    unique: bool = False
    origin: str = "c"
    columns: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "table_name": self.table_name,
            "unique": self.unique,
            "origin": self.origin,
            "columns": list(self.columns),
        }


@dataclass
class TableSchema:
    """Complete schema and ER canvas layout metadata for a SQLite table."""

    name: str
    sql: str
    columns: list[ColumnInfo] = field(default_factory=list)
    foreign_keys: list[ForeignKeyInfo] = field(default_factory=list)
    indexes: list[IndexInfo] = field(default_factory=list)
    row_count: int = 0
    layout_x: float = 40.0
    layout_y: float = 40.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "sql": self.sql,
            "columns": [col.to_dict() for col in self.columns],
            "foreign_keys": [fk.to_dict() for fk in self.foreign_keys],
            "indexes": [idx.to_dict() for idx in self.indexes],
            "row_count": self.row_count,
            "layout_x": self.layout_x,
            "layout_y": self.layout_y,
        }


@dataclass
class ViewInfo:
    """Metadata describing a SQLite view."""

    name: str
    sql: str


@dataclass
class TriggerInfo:
    """Metadata describing a SQLite trigger."""

    name: str
    table_name: str
    sql: str


@dataclass
class DatabaseSchema:
    """Top-level introspected schema of a SQLite database."""

    db_path: str
    tables: list[TableSchema] = field(default_factory=list)
    views: list[ViewInfo] = field(default_factory=list)
    triggers: list[TriggerInfo] = field(default_factory=list)

    @property
    def table_count(self) -> int:
        return len(self.tables)

    @property
    def total_rows(self) -> int:
        return sum(table.row_count for table in self.tables)

    @property
    def total_indexes(self) -> int:
        return sum(len(table.indexes) for table in self.tables)

    @property
    def total_foreign_keys(self) -> int:
        return sum(len(table.foreign_keys) for table in self.tables)


@dataclass
class QueryPlanStep:
    """A single classified step from SQLite EXPLAIN QUERY PLAN."""

    step_id: int
    parent_id: int
    detail: str
    severity: PlanSeverity
    hint: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "step_id": self.step_id,
            "parent_id": self.parent_id,
            "detail": self.detail,
            "severity": self.severity.value,
            "hint": self.hint,
        }


@dataclass
class QueryResult:
    """Result payload from executing a SQL query or script."""

    sql: str
    columns: list[str] = field(default_factory=list)
    rows: list[tuple[Any, ...]] = field(default_factory=list)
    rows_affected: int = 0
    elapsed_ms: float = 0.0
    truncated: bool = False
    error_message: Optional[str] = None
    query_plan: list[QueryPlanStep] = field(default_factory=list)

    @property
    def is_success(self) -> bool:
        return self.error_message is None

    @property
    def row_count(self) -> int:
        return len(self.rows)

    @property
    def has_full_scan(self) -> bool:
        return any(step.severity == PlanSeverity.FULL_SCAN for step in self.query_plan)


@dataclass
class PragmaHealth:
    """PRAGMA diagnostics and storage health summary for a SQLite database."""

    db_path: str
    sqlite_version: str
    file_size_bytes: int
    journal_mode: str
    foreign_keys_enabled: bool
    page_size: int
    page_count: int
    freelist_count: int
    integrity_status: str

    @property
    def fragmentation_pct(self) -> float:
        if self.page_count <= 0:
            return 0.0
        return round((self.freelist_count / self.page_count) * 100.0, 2)


@dataclass
class ColumnDraft:
    """Visual Table Designer draft specification for a column."""

    name: str
    col_type: str = "TEXT"
    is_pk: bool = False
    auto_increment: bool = False
    not_null: bool = False
    unique: bool = False
    default_value: str = ""
    fk_ref_table: str = ""
    fk_ref_column: str = ""
    fk_on_delete: str = "NO ACTION"


@dataclass
class QueryHistoryEntry:
    """Persistent record of an executed SQL query."""

    timestamp: str
    sql: str
    elapsed_ms: float
    row_count: int
    success: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "timestamp": self.timestamp,
            "sql": self.sql,
            "elapsed_ms": self.elapsed_ms,
            "row_count": self.row_count,
            "success": self.success,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "QueryHistoryEntry":
        return cls(
            timestamp=str(data.get("timestamp", "")),
            sql=str(data.get("sql", "")),
            elapsed_ms=float(data.get("elapsed_ms", 0.0)),
            row_count=int(data.get("row_count", 0)),
            success=bool(data.get("success", False)),
        )
