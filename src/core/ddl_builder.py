"""Visual DDL Builder (CREATE TABLE / CREATE INDEX) and CSV-to-SQLite table importer."""

from __future__ import annotations

import csv
from pathlib import Path
import re
from typing import Any

from src.core.sqlite_manager import SQLiteConnectionManager
from src.models.db_models import ColumnDraft
from src.utils.logger import get_logger

logger = get_logger("ddl_builder")

_VALID_ON_DELETE = {"NO ACTION", "RESTRICT", "SET NULL", "SET DEFAULT", "CASCADE"}
_INT_RE = re.compile(r"^[+-]?\d+$")
_FLOAT_RE = re.compile(r"^[+-]?(?:\d+\.\d*|\.\d+|\d+)(?:[eE][+-]?\d+)?$")


def quote_ident(name: str) -> str:
    """Safely double-quote a SQLite identifier, escaping embedded double quotes."""
    clean = name.strip()
    if not clean:
        raise ValueError("SQLite identifier cannot be empty.")
    return '"' + clean.replace('"', '""') + '"'


def _sanitize_column_name(raw_name: str, fallback_idx: int) -> str:
    """Clean a CSV header into a safe SQLite column name."""
    cleaned = re.sub(r"\s+", "_", raw_name.strip())
    cleaned = re.sub(r"[^\w]", "_", cleaned)
    cleaned = cleaned.strip("_")
    if not cleaned:
        cleaned = f"col_{fallback_idx + 1}"
    if cleaned[0].isdigit():
        cleaned = f"c_{cleaned}"
    return cleaned


def generate_create_table_sql(table_name: str, columns: list[ColumnDraft]) -> str:
    """Generate formatted, safe CREATE TABLE DDL from visual ColumnDraft specifications."""
    clean_table = table_name.strip()
    if not clean_table:
        raise ValueError("Table name cannot be empty.")
    if not columns:
        raise ValueError("At least one column is required to create a table.")

    pk_cols = [c for c in columns if c.is_pk]
    single_pk = len(pk_cols) == 1

    col_defs: list[str] = []
    fk_clauses: list[str] = []
    seen_names: set[str] = set()

    for col in columns:
        col_name = col.name.strip()
        if not col_name:
            raise ValueError("Every column must have a non-empty name.")
        lower_name = col_name.lower()
        if lower_name in seen_names:
            raise ValueError(f"Duplicate column name: '{col_name}'.")
        seen_names.add(lower_name)

        col_type = (col.col_type or "TEXT").strip().upper()
        if col.auto_increment:
            # SQLite requires INTEGER PRIMARY KEY AUTOINCREMENT
            col_type = "INTEGER"

        parts = [f"    {quote_ident(col_name)} {col_type}"]

        if col.is_pk and single_pk:
            parts.append("PRIMARY KEY")
            if col.auto_increment:
                parts.append("AUTOINCREMENT")

        if col.not_null and not (col.is_pk and single_pk):
            parts.append("NOT NULL")
        elif col.not_null and (col.is_pk and single_pk):
            parts.append("NOT NULL")

        if col.unique and not (col.is_pk and single_pk):
            parts.append("UNIQUE")

        default_val = (col.default_value or "").strip()
        if default_val:
            parts.append(f"DEFAULT {default_val}")

        col_defs.append(" ".join(parts))

        ref_table = (col.fk_ref_table or "").strip()
        ref_col = (col.fk_ref_column or "").strip()
        if ref_table and ref_col:
            on_delete = (col.fk_on_delete or "NO ACTION").strip().upper()
            if on_delete not in _VALID_ON_DELETE:
                on_delete = "NO ACTION"
            fk_clauses.append(
                f"    FOREIGN KEY ({quote_ident(col_name)}) "
                f"REFERENCES {quote_ident(ref_table)}({quote_ident(ref_col)}) "
                f"ON DELETE {on_delete}"
            )

    if len(pk_cols) > 1:
        pk_list = ", ".join(quote_ident(c.name) for c in pk_cols)
        col_defs.append(f"    PRIMARY KEY ({pk_list})")

    all_lines = col_defs + fk_clauses
    body = ",\n".join(all_lines)
    return f"CREATE TABLE {quote_ident(clean_table)} (\n{body}\n);"


def generate_create_index_sql(
    index_name: str,
    table_name: str,
    columns: list[str],
    unique: bool = False,
) -> str:
    """Generate formatted, safe CREATE [UNIQUE] INDEX DDL."""
    clean_idx = index_name.strip()
    clean_tbl = table_name.strip()
    clean_cols = [c.strip() for c in columns if c and c.strip()]

    if not clean_idx:
        raise ValueError("Index name cannot be empty.")
    if not clean_tbl:
        raise ValueError("Table name cannot be empty.")
    if not clean_cols:
        raise ValueError("At least one column is required to create an index.")

    unique_kw = "UNIQUE " if unique else ""
    cols_sql = ", ".join(quote_ident(c) for c in clean_cols)
    return f"CREATE {unique_kw}INDEX {quote_ident(clean_idx)} ON {quote_ident(clean_tbl)} ({cols_sql});"


def infer_sqlite_column_types(rows: list[list[str]], col_count: int) -> list[str]:
    """Sample up to 500 non-empty values per column and infer INTEGER, REAL, or TEXT."""
    inferred: list[str] = []
    for col_idx in range(col_count):
        non_empty_samples: list[str] = []
        for row in rows:
            if col_idx < len(row):
                val = row[col_idx].strip()
                if val != "" and val.upper() != "NULL":
                    non_empty_samples.append(val)
                    if len(non_empty_samples) >= 500:
                        break

        if not non_empty_samples:
            inferred.append("TEXT")
            continue

        if all(_INT_RE.match(v) for v in non_empty_samples):
            inferred.append("INTEGER")
        elif all(_FLOAT_RE.match(v) for v in non_empty_samples):
            inferred.append("REAL")
        else:
            inferred.append("TEXT")

    return inferred


def _read_csv_with_fallback(csv_path: Path) -> tuple[list[str], list[list[str]]]:
    """Read CSV header and rows with encoding fallback and dialect sniffing."""
    encodings = ("utf-8-sig", "utf-8", "cp1252", "latin-1")
    last_error: Exception | None = None

    for enc in encodings:
        try:
            text = csv_path.read_text(encoding=enc)
            sample = text[:4096]
            try:
                dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
            except csv.Error:
                dialect = csv.excel

            reader = csv.reader(text.splitlines(), dialect=dialect)
            all_rows = [row for row in reader if any(cell.strip() for cell in row)]
            if not all_rows:
                return [], []
            headers = all_rows[0]
            data_rows = all_rows[1:]
            return headers, data_rows
        except UnicodeDecodeError as exc:
            last_error = exc
            continue

    raise ValueError(f"Could not decode CSV file '{csv_path}': {last_error}")


def _cast_cell(value: str, col_type: str) -> Any:
    """Convert raw CSV text into a typed SQLite value (empty/NULL -> None)."""
    stripped = value.strip()
    if stripped == "" or stripped.upper() == "NULL":
        return None
    if col_type == "INTEGER":
        try:
            return int(stripped)
        except ValueError:
            return stripped
    if col_type == "REAL":
        try:
            return float(stripped)
        except ValueError:
            return stripped
    return value


def import_csv_to_table(
    manager: SQLiteConnectionManager,
    csv_path: str,
    table_name: str,
    replace_if_exists: bool = False,
) -> dict[str, Any]:
    """Import a CSV file into a SQLite table with automatic column type inference."""
    path = Path(csv_path)
    if not path.exists():
        raise FileNotFoundError(f"CSV file not found: {csv_path}")

    clean_table = table_name.strip()
    if not clean_table:
        raise ValueError("Target table name cannot be empty.")

    raw_headers, data_rows = _read_csv_with_fallback(path)
    if not raw_headers:
        raise ValueError("CSV file is empty or missing a header row.")

    # Deduplicate sanitized column names
    col_names: list[str] = []
    seen: dict[str, int] = {}
    for idx, raw in enumerate(raw_headers):
        base = _sanitize_column_name(raw, idx)
        key = base.lower()
        if key in seen:
            seen[key] += 1
            col_name = f"{base}_{seen[key]}"
        else:
            seen[key] = 1
            col_name = base
        col_names.append(col_name)

    col_types = infer_sqlite_column_types(data_rows, len(col_names))
    drafts = [
        ColumnDraft(name=name, col_type=ctype)
        for name, ctype in zip(col_names, col_types)
    ]
    create_sql = generate_create_table_sql(clean_table, drafts)

    conn = manager.connection
    started_txn = False
    if not conn.in_transaction:
        conn.execute("BEGIN;")
        started_txn = True

    try:
        cur = conn.cursor()
        if replace_if_exists:
            cur.execute(f"DROP TABLE IF EXISTS {quote_ident(clean_table)};")
        cur.execute(create_sql)

        placeholders = ", ".join(["?"] * len(col_names))
        quoted_cols = ", ".join(quote_ident(c) for c in col_names)
        insert_sql = f"INSERT INTO {quote_ident(clean_table)} ({quoted_cols}) VALUES ({placeholders});"

        typed_rows: list[tuple[Any, ...]] = []
        for row in data_rows:
            padded = list(row) + [""] * max(0, len(col_names) - len(row))
            typed_rows.append(
                tuple(_cast_cell(padded[i], col_types[i]) for i in range(len(col_names)))
            )

        if typed_rows:
            cur.executemany(insert_sql, typed_rows)

        if started_txn:
            conn.execute("COMMIT;")
    except Exception:
        if started_txn and conn.in_transaction:
            conn.execute("ROLLBACK;")
        raise

    logger.info(
        "Imported CSV '%s' -> table '%s' (%d rows, %d columns)",
        path.name,
        clean_table,
        len(typed_rows),
        len(col_names),
    )
    return {
        "table_name": clean_table,
        "columns": list(zip(col_names, col_types)),
        "rows_imported": len(typed_rows),
    }
