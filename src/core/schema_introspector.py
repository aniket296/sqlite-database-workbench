"""SQLite schema introspector for tables, columns, foreign keys, indexes, views, and triggers."""

from __future__ import annotations

import sqlite3

from src.core.sqlite_manager import SQLiteConnectionManager, _quote_ident
from src.models.db_models import (
    ColumnInfo,
    DatabaseSchema,
    ForeignKeyInfo,
    IndexInfo,
    TableSchema,
    TriggerInfo,
    ViewInfo,
)
from src.utils.logger import get_logger

logger = get_logger("schema_introspector")


class SchemaIntrospector:
    """Introspects sqlite_master and PRAGMA metadata into a complete DatabaseSchema."""

    CARD_WIDTH = 250.0
    HORIZONTAL_GAP = 70.0
    VERTICAL_GAP = 55.0
    CARD_HEADER_H = 34.0
    CARD_ROW_H = 22.0
    CARD_PADDING_H = 18.0
    START_X = 40.0
    START_Y = 40.0
    COLUMNS_PER_ROW = 3

    def introspect(self, manager: SQLiteConnectionManager) -> DatabaseSchema:
        """Introspect the currently open SQLite database into a DatabaseSchema."""
        conn = manager.connection
        cur = conn.cursor()

        table_rows = cur.execute(
            """
            SELECT name, COALESCE(sql, '')
            FROM sqlite_master
            WHERE type = 'table' AND name NOT LIKE 'sqlite_%'
            ORDER BY name COLLATE NOCASE;
            """
        ).fetchall()

        view_rows = cur.execute(
            """
            SELECT name, COALESCE(sql, '')
            FROM sqlite_master
            WHERE type = 'view'
            ORDER BY name COLLATE NOCASE;
            """
        ).fetchall()

        trigger_rows = cur.execute(
            """
            SELECT name, COALESCE(tbl_name, ''), COALESCE(sql, '')
            FROM sqlite_master
            WHERE type = 'trigger'
            ORDER BY name COLLATE NOCASE;
            """
        ).fetchall()

        tables: list[TableSchema] = []
        for table_name, table_sql in table_rows:
            tables.append(self._introspect_table(cur, str(table_name), str(table_sql)))

        self._compute_grid_layout(tables)

        views = [ViewInfo(name=str(name), sql=str(sql)) for name, sql in view_rows]
        triggers = [
            TriggerInfo(name=str(name), table_name=str(tbl), sql=str(sql))
            for name, tbl, sql in trigger_rows
        ]

        schema = DatabaseSchema(
            db_path=manager.db_path or "",
            tables=tables,
            views=views,
            triggers=triggers,
        )
        logger.info(
            "Introspected schema: %d tables, %d views, %d triggers, %d FKs, %d indexes",
            schema.table_count,
            len(views),
            len(triggers),
            schema.total_foreign_keys,
            schema.total_indexes,
        )
        return schema

    def _introspect_table(
        self,
        cur: sqlite3.Cursor,
        table_name: str,
        table_sql: str,
    ) -> TableSchema:
        quoted = _quote_ident(table_name)

        # Foreign keys
        fk_rows = cur.execute(f"PRAGMA foreign_key_list({quoted});").fetchall()
        foreign_keys: list[ForeignKeyInfo] = []
        fk_col_names: set[str] = set()
        for row in fk_rows:
            # (id, seq, table, from, to, on_update, on_delete, match)
            fk_info = ForeignKeyInfo(
                fk_id=int(row[0]),
                from_table=table_name,
                from_column=str(row[3]),
                to_table=str(row[2]),
                to_column=str(row[4]) if row[4] is not None else "",
                on_update=str(row[5]) if row[5] is not None else "NO ACTION",
                on_delete=str(row[6]) if row[6] is not None else "NO ACTION",
            )
            foreign_keys.append(fk_info)
            fk_col_names.add(fk_info.from_column)

        # Indexes
        idx_list_rows = cur.execute(f"PRAGMA index_list({quoted});").fetchall()
        indexes: list[IndexInfo] = []
        single_col_unique: set[str] = set()
        for idx_row in idx_list_rows:
            # (seq, name, unique, origin, partial)
            idx_name = str(idx_row[1])
            is_unique = bool(idx_row[2])
            origin = str(idx_row[3]) if len(idx_row) > 3 else "c"
            idx_info_rows = cur.execute(f"PRAGMA index_info({_quote_ident(idx_name)});").fetchall()
            idx_cols = [str(r[2]) for r in idx_info_rows if r[2] is not None]
            indexes.append(
                IndexInfo(
                    name=idx_name,
                    table_name=table_name,
                    unique=is_unique,
                    origin=origin,
                    columns=idx_cols,
                )
            )
            if is_unique and len(idx_cols) == 1:
                single_col_unique.add(idx_cols[0])

        # Columns
        col_rows = cur.execute(f"PRAGMA table_info({quoted});").fetchall()
        columns: list[ColumnInfo] = []
        for col_row in col_rows:
            # (cid, name, type, notnull, dflt_value, pk)
            col_name = str(col_row[1])
            col_type = str(col_row[2]) if col_row[2] else "ANY"
            columns.append(
                ColumnInfo(
                    cid=int(col_row[0]),
                    name=col_name,
                    col_type=col_type,
                    not_null=bool(col_row[3]),
                    default_value=str(col_row[4]) if col_row[4] is not None else None,
                    is_pk=bool(col_row[5]),
                    is_fk=col_name in fk_col_names,
                    is_unique=col_name in single_col_unique,
                )
            )

        # Row count (safe against virtual tables or malformed edge cases)
        row_count = 0
        try:
            cnt_row = cur.execute(f"SELECT COUNT(*) FROM {quoted};").fetchone()
            row_count = int(cnt_row[0]) if cnt_row else 0
        except sqlite3.Error as exc:
            logger.warning("Could not count rows in table '%s': %s", table_name, exc)

        return TableSchema(
            name=table_name,
            sql=table_sql,
            columns=columns,
            foreign_keys=foreign_keys,
            indexes=indexes,
            row_count=row_count,
        )

    def _compute_grid_layout(self, tables: list[TableSchema]) -> None:
        """Assign deterministic non-overlapping (layout_x, layout_y) coordinates."""
        if not tables:
            return

        cols = self.COLUMNS_PER_ROW
        current_y = self.START_Y

        for row_start in range(0, len(tables), cols):
            row_slice = tables[row_start : row_start + cols]
            max_card_height = 0.0
            for col_idx, table in enumerate(row_slice):
                table.layout_x = self.START_X + col_idx * (self.CARD_WIDTH + self.HORIZONTAL_GAP)
                table.layout_y = current_y
                col_count = max(1, len(table.columns))
                card_h = self.CARD_HEADER_H + (col_count * self.CARD_ROW_H) + self.CARD_PADDING_H
                if card_h > max_card_height:
                    max_card_height = card_h
            current_y += max_card_height + self.VERTICAL_GAP
