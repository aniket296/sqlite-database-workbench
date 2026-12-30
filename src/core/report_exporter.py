"""Multi-format exporters: UTF-8-SIG CSV, JSON (BLOB-safe), and reproducible .SQL Dumps."""

from __future__ import annotations

import base64
import csv
import json
from pathlib import Path
from typing import Any

from src.core.sqlite_manager import SQLiteConnectionManager
from src.utils.logger import get_logger

logger = get_logger("report_exporter")


def _serialize_csv_cell(value: Any) -> Any:
    """Convert SQLite values into CSV-safe strings (None -> '', bytes -> hex preview)."""
    if value is None:
        return ""
    if isinstance(value, (bytes, bytearray, memoryview)):
        raw = bytes(value)
        return f"0x{raw.hex()}"
    return value


def _serialize_json_cell(value: Any) -> Any:
    """Convert SQLite values into JSON-serializable structures (BLOB-safe)."""
    if isinstance(value, (bytes, bytearray, memoryview)):
        raw = bytes(value)
        return {
            "__blob__": True,
            "size_bytes": len(raw),
            "hex_preview": raw[:32].hex(),
            "base64": base64.b64encode(raw).decode("ascii"),
        }
    return value


def export_result_csv(
    columns: list[str],
    rows: list[tuple[Any, ...]],
    csv_path: str,
) -> int:
    """Export query result columns and rows to a UTF-8-SIG CSV file."""
    target = Path(csv_path)
    target.parent.mkdir(parents=True, exist_ok=True)

    with target.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.writer(fh)
        if columns:
            writer.writerow(columns)
        for row in rows:
            writer.writerow([_serialize_csv_cell(cell) for cell in row])

    logger.info("Exported %d rows to CSV: %s", len(rows), target)
    return len(rows)


def export_result_json(
    columns: list[str],
    rows: list[tuple[Any, ...]],
    json_path: str,
) -> int:
    """Export query result rows as a list of JSON objects (BLOB-safe)."""
    target = Path(json_path)
    target.parent.mkdir(parents=True, exist_ok=True)

    records: list[dict[str, Any]] = []
    for row in rows:
        record: dict[str, Any] = {}
        for idx, col_name in enumerate(columns):
            val = row[idx] if idx < len(row) else None
            record[col_name] = _serialize_json_cell(val)
        records.append(record)

    target.write_text(json.dumps(records, indent=2, ensure_ascii=False), encoding="utf-8")
    logger.info("Exported %d rows to JSON: %s", len(records), target)
    return len(records)


def export_sql_dump(
    manager: SQLiteConnectionManager,
    sql_path: str,
) -> int:
    """Export a complete reproducible DDL + DML .sql dump using sqlite3.Connection.iterdump()."""
    conn = manager.connection
    target = Path(sql_path)
    target.parent.mkdir(parents=True, exist_ok=True)

    line_count = 0
    with target.open("w", encoding="utf-8", newline="\n") as fh:
        for line in conn.iterdump():
            fh.write(f"{line}\n")
            line_count += 1

    logger.info("Exported %d SQL dump lines to: %s", line_count, target)
    return line_count
