"""SQLite connection manager, Safe Transaction Sandbox, and PRAGMA health engine."""

from __future__ import annotations

import os
from pathlib import Path
import sqlite3
from typing import Any, Optional

from src.models.db_models import PragmaHealth
from src.utils.logger import get_logger

logger = get_logger("sqlite_manager")


def _quote_ident(identifier: str) -> str:
    """Safely double-quote a SQLite identifier, escaping embedded quotes."""
    return '"' + identifier.replace('"', '""') + '"'


class SQLiteConnectionManager:
    """Manages a local SQLite connection with explicit Safe Transaction Mode and PRAGMA diagnostics."""

    def __init__(self) -> None:
        self._conn: Optional[sqlite3.Connection] = None
        self._db_path: Optional[str] = None

    @property
    def is_connected(self) -> bool:
        return self._conn is not None

    @property
    def db_path(self) -> Optional[str]:
        return self._db_path

    @property
    def connection(self) -> sqlite3.Connection:
        if self._conn is None:
            raise RuntimeError("No SQLite database is currently open.")
        return self._conn

    @property
    def in_transaction(self) -> bool:
        if self._conn is None:
            return False
        return bool(self._conn.in_transaction)

    def open_database(self, db_path: str) -> None:
        """Open an existing SQLite database or create a new one cleanly."""
        self.close()
        resolved = Path(db_path).expanduser().resolve()
        resolved.parent.mkdir(parents=True, exist_ok=True)

        conn = sqlite3.connect(
            str(resolved),
            isolation_level=None,
            check_same_thread=False,
        )
        conn.execute("PRAGMA foreign_keys = ON;")
        self._conn = conn
        self._db_path = str(resolved)
        logger.info("Opened SQLite database: %s", self._db_path)

    def close(self) -> None:
        """Safely roll back any open transaction and close the SQLite connection."""
        if self._conn is not None:
            try:
                if self._conn.in_transaction:
                    self._conn.execute("ROLLBACK;")
            except sqlite3.Error as exc:
                logger.warning("Rollback during close encountered error: %s", exc)
            try:
                self._conn.close()
            except sqlite3.Error as exc:
                logger.warning("Close encountered error: %s", exc)
            finally:
                logger.info("Closed SQLite database: %s", self._db_path)
                self._conn = None
                self._db_path = None

    def begin_transaction(self) -> None:
        """Start an explicit Safe Transaction if one is not already active."""
        conn = self.connection
        if not conn.in_transaction:
            conn.execute("BEGIN;")
            logger.info("Started Safe Transaction (BEGIN).")

    def commit_transaction(self) -> None:
        """Commit the active Safe Transaction."""
        conn = self.connection
        if conn.in_transaction:
            conn.execute("COMMIT;")
            logger.info("Committed Safe Transaction (COMMIT).")

    def rollback_transaction(self) -> None:
        """Roll back the active Safe Transaction."""
        conn = self.connection
        if conn.in_transaction:
            conn.execute("ROLLBACK;")
            logger.info("Rolled back Safe Transaction (ROLLBACK).")

    def get_pragma_health(self) -> PragmaHealth:
        """Collect PRAGMA storage diagnostics and integrity status for the open database."""
        conn = self.connection
        db_path = self._db_path or ""
        cur = conn.cursor()

        sqlite_ver = str(cur.execute("SELECT sqlite_version();").fetchone()[0])
        journal_mode = str(cur.execute("PRAGMA journal_mode;").fetchone()[0]).upper()
        fk_val = cur.execute("PRAGMA foreign_keys;").fetchone()[0]
        page_size = int(cur.execute("PRAGMA page_size;").fetchone()[0])
        page_count = int(cur.execute("PRAGMA page_count;").fetchone()[0])
        freelist_count = int(cur.execute("PRAGMA freelist_count;").fetchone()[0])

        integrity_rows = cur.execute("PRAGMA quick_check;").fetchall()
        if integrity_rows and len(integrity_rows) == 1 and str(integrity_rows[0][0]).lower() == "ok":
            integrity_status = "ok"
        else:
            integrity_status = "; ".join(str(r[0]) for r in integrity_rows) or "unknown"

        file_size = 0
        if db_path and os.path.exists(db_path):
            file_size = os.path.getsize(db_path)

        return PragmaHealth(
            db_path=db_path,
            sqlite_version=sqlite_ver,
            file_size_bytes=file_size,
            journal_mode=journal_mode,
            foreign_keys_enabled=bool(fk_val),
            page_size=page_size,
            page_count=page_count,
            freelist_count=freelist_count,
            integrity_status=integrity_status,
        )

    def set_journal_mode(self, mode: str) -> str:
        """Switch journal mode between WAL and DELETE. Requires no active transaction."""
        conn = self.connection
        normalized = mode.strip().upper()
        if normalized not in ("WAL", "DELETE"):
            raise ValueError(f"Unsupported journal mode '{mode}'. Use 'WAL' or 'DELETE'.")
        if conn.in_transaction:
            raise RuntimeError(
                "Cannot change journal_mode while a transaction is active. COMMIT or ROLLBACK first."
            )
        row = conn.execute(f"PRAGMA journal_mode = {normalized};").fetchone()
        actual = str(row[0]).upper() if row else normalized
        logger.info("Set journal_mode to %s", actual)
        return actual

    def run_vacuum(self) -> None:
        """Compact database storage via VACUUM. Requires no active transaction."""
        conn = self.connection
        if conn.in_transaction:
            raise RuntimeError(
                "Cannot run VACUUM while a transaction is active. COMMIT or ROLLBACK first."
            )
        conn.execute("VACUUM;")
        logger.info("Completed VACUUM on %s", self._db_path)

    def run_analyze(self) -> None:
        """Gather index statistics for the SQLite query planner via ANALYZE."""
        conn = self.connection
        conn.execute("ANALYZE;")
        logger.info("Completed ANALYZE on %s", self._db_path)

    def fetch_table_page(
        self,
        table_name: str,
        page: int = 1,
        page_size: int = 200,
        search: str = "",
        sort_col: Optional[str] = None,
        sort_desc: bool = False,
    ) -> tuple[list[str], list[tuple[Any, ...]], int]:
        """Fetch a paginated, optionally filtered and sorted slice of a table or view."""
        conn = self.connection
        cur = conn.cursor()
        quoted_table = _quote_ident(table_name)

        # Inspect valid columns from PRAGMA table_info
        info_rows = cur.execute(f"PRAGMA table_info({quoted_table});").fetchall()
        columns = [str(row[1]) for row in info_rows]
        if not columns:
            # Fallback for views or edge cases
            probe = cur.execute(f"SELECT * FROM {quoted_table} LIMIT 0;")
            columns = [desc[0] for desc in (probe.description or [])]

        if not columns:
            return [], [], 0

        page = max(1, int(page))
        page_size = max(1, int(page_size))
        offset = (page - 1) * page_size

        where_clause = ""
        params: list[Any] = []
        cleaned_search = search.strip()
        if cleaned_search:
            like_pattern = f"%{cleaned_search}%"
            predicates = [f"CAST({_quote_ident(col)} AS TEXT) LIKE ?" for col in columns]
            where_clause = " WHERE " + " OR ".join(predicates)
            params.extend([like_pattern] * len(columns))

        count_sql = f"SELECT COUNT(*) FROM {quoted_table}{where_clause};"
        total_matching = int(cur.execute(count_sql, params).fetchone()[0])

        order_clause = ""
        if sort_col and sort_col in columns:
            direction = "DESC" if sort_desc else "ASC"
            order_clause = f" ORDER BY {_quote_ident(sort_col)} {direction}"

        data_sql = f"SELECT * FROM {quoted_table}{where_clause}{order_clause} LIMIT ? OFFSET ?;"
        data_params = params + [page_size, offset]
        rows = [tuple(r) for r in cur.execute(data_sql, data_params).fetchall()]
        return columns, rows, total_matching
