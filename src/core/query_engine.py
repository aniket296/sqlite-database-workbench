"""SQL Query Workbench engine, EXPLAIN QUERY PLAN analyzer, SQL formatter, and history/snippets store."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import sqlite3
import time
from typing import Any, Optional

from src.core.sqlite_manager import SQLiteConnectionManager
from src.models.db_models import PlanSeverity, QueryHistoryEntry, QueryPlanStep, QueryResult
from src.utils.config import get_history_max_items, get_history_path, get_snippets_path
from src.utils.logger import get_logger

logger = get_logger("query_engine")

# Regex to split SQL into quoted literals/identifiers vs unquoted code segments
_TOKEN_SPLIT_RE = re.compile(r"('(?:''|[^'])*'|\"(?:\"\"|[^\"])*\"|--[^\n]*|/\*[\s\S]*?\*/)")

_MULTI_WORD_CLAUSES = [
    "LEFT OUTER JOIN",
    "LEFT JOIN",
    "RIGHT JOIN",
    "INNER JOIN",
    "CROSS JOIN",
    "FULL JOIN",
    "GROUP BY",
    "ORDER BY",
    "INSERT INTO",
    "DELETE FROM",
    "CREATE TABLE",
    "CREATE UNIQUE INDEX",
    "CREATE INDEX",
    "UNION ALL",
]

_SINGLE_WORD_CLAUSES = [
    "SELECT",
    "FROM",
    "WHERE",
    "JOIN",
    "HAVING",
    "LIMIT",
    "OFFSET",
    "VALUES",
    "UPDATE",
    "SET",
    "UNION",
]

_INLINE_KEYWORDS = [
    "DISTINCT",
    "AS",
    "ON",
    "AND",
    "OR",
    "NOT",
    "IN",
    "IS",
    "NULL",
    "LIKE",
    "BETWEEN",
    "CASE",
    "WHEN",
    "THEN",
    "ELSE",
    "END",
    "ASC",
    "DESC",
    "WITH",
    "PRIMARY KEY",
    "FOREIGN KEY",
    "REFERENCES",
    "AUTOINCREMENT",
    "UNIQUE",
    "DEFAULT",
    "IF NOT EXISTS",
    "IF EXISTS",
    "DROP TABLE",
    "DROP INDEX",
    "ALTER TABLE",
    "PRAGMA",
    "EXPLAIN QUERY PLAN",
]


def format_sql(sql: str) -> str:
    """Lightweight pure-Python SQL formatter that preserves quoted string literals."""
    if not sql or not sql.strip():
        return ""

    parts = _TOKEN_SPLIT_RE.split(sql.strip())
    formatted_parts: list[str] = []

    for part in parts:
        if not part:
            continue
        # Preserve string literals, quoted identifiers, and comments verbatim
        if (
            part.startswith("'")
            or part.startswith('"')
            or part.startswith("--")
            or part.startswith("/*")
        ):
            formatted_parts.append(part)
            continue

        # Normalize internal whitespace in code segments
        text = re.sub(r"[ \t\r\n]+", " ", part)

        # Uppercase multi-word keywords and inline keywords first
        for kw in _MULTI_WORD_CLAUSES + _INLINE_KEYWORDS:
            pattern = r"\b" + r"\s+".join(re.escape(w) for w in kw.split()) + r"\b"
            text = re.sub(pattern, kw, text, flags=re.IGNORECASE)

        for kw in _SINGLE_WORD_CLAUSES:
            text = re.sub(rf"\b{re.escape(kw)}\b", kw, text, flags=re.IGNORECASE)

        # Place major clauses on new lines
        for clause in _MULTI_WORD_CLAUSES:
            text = re.sub(rf"\s+\b{re.escape(clause)}\b", f"\n{clause}", text)

        for clause in _SINGLE_WORD_CLAUSES:
            # Avoid breaking inside multi-word clauses like LEFT JOIN or INSERT INTO
            if clause == "JOIN":
                text = re.sub(r"(?<!LEFT )(?<!RIGHT )(?<!INNER )(?<!CROSS )(?<!FULL )(?<!OUTER )\s+\bJOIN\b", "\nJOIN", text)
            elif clause == "FROM":
                text = re.sub(r"(?<!DELETE )\s+\bFROM\b", "\nFROM", text)
            elif clause == "UNION":
                text = re.sub(r"\s+\bUNION\b(?! ALL)", "\nUNION", text)
            else:
                text = re.sub(rf"\s+\b{re.escape(clause)}\b", f"\n{clause}", text)

        formatted_parts.append(text)

    combined = "".join(formatted_parts)
    lines = [line.strip() for line in combined.splitlines() if line.strip()]
    return "\n".join(lines)


def classify_plan_step(detail: str) -> tuple[PlanSeverity, str]:
    """Classify a SQLite EXPLAIN QUERY PLAN detail string and return an actionable hint."""
    upper = detail.upper()

    if "USING COVERING INDEX" in upper:
        return (
            PlanSeverity.COVERING_INDEX,
            "Optimal: satisfied directly from index without table lookup.",
        )

    if "SEARCH" in upper and ("INDEX" in upper or "INTEGER PRIMARY KEY" in upper or "ROWID" in upper):
        return (
            PlanSeverity.INDEX_SEEK,
            "Good: uses indexed lookup.",
        )

    if "USE TEMP B-TREE" in upper:
        return (
            PlanSeverity.TEMP_BTREE,
            "Sorting/grouping in temporary B-tree; consider a composite index on ORDER BY / GROUP BY columns.",
        )

    if "SCAN" in upper:
        return (
            PlanSeverity.FULL_SCAN,
            "Warning: Full table scan! Consider adding an index on filtered/joined columns.",
        )

    return (PlanSeverity.INFO, "Query execution step.")


def split_sql_statements(sql: str) -> list[str]:
    """Split a SQL script into individual executable statements safely.

    Handles both single-line multi-statement scripts (`stmt1; stmt2;`) and
    multi-line compound blocks (`CREATE TRIGGER ... BEGIN ...; END;`) without
    breaking inside string literals or SQL comments.
    """
    statements: list[str] = []
    buf: list[str] = []
    i = 0
    n = len(sql)
    in_single = False
    in_double = False
    in_line_comment = False
    in_block_comment = False

    while i < n:
        ch = sql[i]
        nxt = sql[i + 1] if i + 1 < n else ""

        if in_line_comment:
            buf.append(ch)
            if ch == "\n":
                in_line_comment = False
            i += 1
            continue

        if in_block_comment:
            buf.append(ch)
            if ch == "*" and nxt == "/":
                buf.append(nxt)
                in_block_comment = False
                i += 2
            else:
                i += 1
            continue

        if in_single:
            buf.append(ch)
            if ch == "'" and nxt == "'":
                buf.append(nxt)
                i += 2
            elif ch == "'":
                in_single = False
                i += 1
            else:
                i += 1
            continue

        if in_double:
            buf.append(ch)
            if ch == '"' and nxt == '"':
                buf.append(nxt)
                i += 2
            elif ch == '"':
                in_double = False
                i += 1
            else:
                i += 1
            continue

        # Not inside any quote or comment
        if ch == "-" and nxt == "-":
            buf.append(ch)
            buf.append(nxt)
            in_line_comment = True
            i += 2
            continue

        if ch == "/" and nxt == "*":
            buf.append(ch)
            buf.append(nxt)
            in_block_comment = True
            i += 2
            continue

        if ch == "'":
            buf.append(ch)
            in_single = True
            i += 1
            continue

        if ch == '"':
            buf.append(ch)
            in_double = True
            i += 1
            continue

        buf.append(ch)
        if ch == ";":
            candidate = "".join(buf)
            if sqlite3.complete_statement(candidate):
                stripped = candidate.strip()
                if stripped and stripped != ";":
                    statements.append(stripped)
                buf = []
        i += 1

    leftover = "".join(buf).strip()
    if leftover and leftover != ";":
        statements.append(leftover)
    return statements


def _is_explainable_select(statement: str) -> bool:
    """Return True if a SQL statement is a SELECT or WITH CTE query suitable for EXPLAIN QUERY PLAN."""
    # Strip leading SQL comments
    cleaned = re.sub(r"^\s*(?:--[^\n]*\n|/\*[\s\S]*?\*/\s*)*", "", statement).strip()
    upper = cleaned.upper()
    return upper.startswith("SELECT ") or upper.startswith("SELECT\n") or upper.startswith("WITH ") or upper.startswith("WITH\n")


class QueryWorkbenchEngine:
    """Executes SQL queries, runs EXPLAIN QUERY PLAN analysis, and persists history & snippets."""

    DEFAULT_SNIPPETS: dict[str, str] = {
        "List All Tables & Schema": (
            "SELECT type, name, tbl_name\n"
            "FROM sqlite_master\n"
            "WHERE name NOT LIKE 'sqlite_%'\n"
            "ORDER BY type, name;"
        ),
        "Top Customers by Order Value (Sample DB)": (
            "SELECT u.full_name, u.country, COUNT(o.order_id) AS order_count,\n"
            "       ROUND(SUM(o.total_amount), 2) AS lifetime_spend\n"
            "FROM users u\n"
            "JOIN orders o ON o.user_id = u.user_id\n"
            "GROUP BY u.user_id\n"
            "ORDER BY lifetime_spend DESC\n"
            "LIMIT 15;"
        ),
        "Audit Log Full Scan Demo (Unindexed Column)": (
            "SELECT log_id, user_id, action, ip_address, logged_at\n"
            "FROM audit_logs\n"
            "WHERE action = 'CHECKOUT_COMPLETED'\n"
            "ORDER BY logged_at DESC;"
        ),
    }

    def __init__(
        self,
        history_path: Optional[Path] = None,
        snippets_path: Optional[Path] = None,
        max_history: Optional[int] = None,
    ) -> None:
        self.history_path = Path(history_path) if history_path is not None else get_history_path()
        self.snippets_path = Path(snippets_path) if snippets_path is not None else get_snippets_path()
        self.max_history = max_history if max_history is not None else get_history_max_items()

    def execute_sql(
        self,
        manager: SQLiteConnectionManager,
        sql: str,
        max_rows: int = 5000,
        auto_explain: bool = True,
        record_history: bool = True,
    ) -> QueryResult:
        """Execute a single or multi-statement SQL script and optionally attach EXPLAIN QUERY PLAN."""
        cleaned_sql = (sql or "").strip()
        if not cleaned_sql:
            return QueryResult(sql="", error_message="SQL query is empty.")

        try:
            conn = manager.connection
        except RuntimeError as exc:
            return QueryResult(sql=cleaned_sql, error_message=str(exc))

        statements = split_sql_statements(cleaned_sql)
        if not statements:
            return QueryResult(sql=cleaned_sql, error_message="No executable SQL statements found.")

        start = time.perf_counter()
        columns: list[str] = []
        rows: list[tuple[Any, ...]] = []
        rows_affected = 0
        truncated = False
        query_plan: list[QueryPlanStep] = []
        error_message: Optional[str] = None

        try:
            cur = conn.cursor()
            last_select_stmt: Optional[str] = None

            for stmt in statements:
                cur.execute(stmt)
                if cur.description is not None:
                    columns = [desc[0] for desc in cur.description]
                    fetched = cur.fetchmany(max_rows + 1)
                    if len(fetched) > max_rows:
                        truncated = True
                        rows = [tuple(r) for r in fetched[:max_rows]]
                    else:
                        truncated = False
                        rows = [tuple(r) for r in fetched]
                    if _is_explainable_select(stmt):
                        last_select_stmt = stmt
                else:
                    if cur.rowcount is not None and cur.rowcount > 0:
                        rows_affected += cur.rowcount

            if auto_explain and last_select_stmt is not None:
                query_plan = self.explain_query(manager, last_select_stmt)

        except sqlite3.Error as exc:
            error_message = str(exc)
            logger.warning("SQL execution error: %s", exc)

        elapsed_ms = round((time.perf_counter() - start) * 1000.0, 2)

        result = QueryResult(
            sql=cleaned_sql,
            columns=columns,
            rows=rows,
            rows_affected=rows_affected,
            elapsed_ms=elapsed_ms,
            truncated=truncated,
            error_message=error_message,
            query_plan=query_plan,
        )

        if record_history:
            self.add_history_entry(
                QueryHistoryEntry(
                    timestamp=datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
                    sql=cleaned_sql,
                    elapsed_ms=elapsed_ms,
                    row_count=result.row_count if result.columns else result.rows_affected,
                    success=result.is_success,
                )
            )

        return result

    def explain_query(
        self,
        manager: SQLiteConnectionManager,
        sql: str,
    ) -> list[QueryPlanStep]:
        """Run EXPLAIN QUERY PLAN on a SELECT statement and return classified steps."""
        steps: list[QueryPlanStep] = []
        try:
            cur = manager.connection.cursor()
            plan_rows = cur.execute(f"EXPLAIN QUERY PLAN {sql}").fetchall()
            for row in plan_rows:
                # SQLite 3.24+ returns (id, parent, notused, detail)
                step_id = int(row[0])
                parent_id = int(row[1])
                detail = str(row[3]) if len(row) >= 4 else str(row[-1])
                severity, hint = classify_plan_step(detail)
                steps.append(
                    QueryPlanStep(
                        step_id=step_id,
                        parent_id=parent_id,
                        detail=detail,
                        severity=severity,
                        hint=hint,
                    )
                )
        except sqlite3.Error as exc:
            logger.debug("EXPLAIN QUERY PLAN skipped: %s", exc)
        return steps

    # ── Query History Persistence ─────────────────────────────────────────────

    def load_history(self) -> list[QueryHistoryEntry]:
        """Load persisted query history entries (newest first)."""
        if not self.history_path.exists():
            return []
        try:
            raw = json.loads(self.history_path.read_text(encoding="utf-8"))
            if not isinstance(raw, list):
                return []
            return [QueryHistoryEntry.from_dict(item) for item in raw if isinstance(item, dict)]
        except (OSError, json.JSONDecodeError) as exc:
            logger.warning("Could not load query history: %s", exc)
            return []

    def add_history_entry(self, entry: QueryHistoryEntry) -> None:
        """Prepend a query history entry and persist atomically."""
        history = self.load_history()
        history.insert(0, entry)
        history = history[: self.max_history]
        self._atomic_write_json(self.history_path, [h.to_dict() for h in history])

    def clear_history(self) -> None:
        """Clear all stored query history."""
        self._atomic_write_json(self.history_path, [])

    # ── Reusable SQL Snippets Persistence ─────────────────────────────────────

    def load_snippets(self) -> dict[str, str]:
        """Load saved SQL snippets merged with built-in defaults if none exist."""
        if not self.snippets_path.exists():
            return dict(self.DEFAULT_SNIPPETS)
        try:
            raw = json.loads(self.snippets_path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                return {str(k): str(v) for k, v in raw.items()}
        except (OSError, json.JSONDecodeError) as exc:
            logger.warning("Could not load snippets: %s", exc)
        return dict(self.DEFAULT_SNIPPETS)

    def save_snippet(self, name: str, sql: str) -> dict[str, str]:
        """Save or update a named SQL snippet and return the updated map."""
        clean_name = name.strip()
        if not clean_name:
            raise ValueError("Snippet name cannot be empty.")
        snippets = self.load_snippets()
        snippets[clean_name] = sql.strip()
        self._atomic_write_json(self.snippets_path, snippets)
        return snippets

    def delete_snippet(self, name: str) -> dict[str, str]:
        """Remove a named SQL snippet and return the updated map."""
        snippets = self.load_snippets()
        snippets.pop(name, None)
        self._atomic_write_json(self.snippets_path, snippets)
        return snippets

    @staticmethod
    def _atomic_write_json(path: Path, payload: Any) -> None:
        """Atomically write JSON to disk via temporary sibling file."""
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp_path = path.with_suffix(path.suffix + ".tmp")
            tmp_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp_path, path)
        except OSError as exc:
            logger.warning("Failed writing %s: %s", path, exc)
