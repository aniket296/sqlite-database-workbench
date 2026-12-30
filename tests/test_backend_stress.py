"""High-volume stress benchmark: 20 linked tables, 30+ FKs, 25 indexes, 25,000 rows (< 4.0s)."""

from __future__ import annotations

from pathlib import Path
import time

from src.core.query_engine import QueryWorkbenchEngine
from src.core.report_exporter import export_result_csv, export_result_json, export_sql_dump
from src.core.schema_introspector import SchemaIntrospector
from src.core.sqlite_manager import SQLiteConnectionManager
from src.models.db_models import PlanSeverity


def _build_stress_database(db_path: Path) -> None:
    """Create a 20-table relational SQLite database with 30+ FKs, 25 indexes, and 25,000 rows."""
    manager = SQLiteConnectionManager()
    manager.open_database(str(db_path))
    try:
        conn = manager.connection
        conn.execute("BEGIN;")

        # Base table 0: tenants (500 rows)
        conn.execute("CREATE TABLE tenants (tenant_id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE);")
        # Base table 1: regions (500 rows)
        conn.execute("CREATE TABLE regions (region_id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE);")

        # 17 linked domain tables (tables 2..18), each with 2 FKs -> 34 FKs total + 17 indexes
        for i in range(2, 19):
            prev_tbl = "tenants" if i == 2 else f"entity_{i - 1}"
            prev_pk = "tenant_id" if i == 2 else "id"
            conn.execute(
                f"""
                CREATE TABLE entity_{i} (
                    id INTEGER PRIMARY KEY,
                    tenant_id INTEGER NOT NULL REFERENCES tenants(tenant_id),
                    parent_id INTEGER NOT NULL REFERENCES {prev_tbl}({prev_pk}),
                    region_id INTEGER NOT NULL REFERENCES regions(region_id),
                    label TEXT NOT NULL,
                    metric REAL NOT NULL
                );
                """
            )
            conn.execute(f"CREATE INDEX idx_entity_{i}_tenant ON entity_{i}(tenant_id);")

        # Table 19: high-volume events table (15,000 rows) + 8 indexes -> 25+ explicit indexes
        conn.execute(
            """
            CREATE TABLE events (
                event_id INTEGER PRIMARY KEY,
                tenant_id INTEGER NOT NULL REFERENCES tenants(tenant_id),
                region_id INTEGER NOT NULL REFERENCES regions(region_id),
                event_type TEXT NOT NULL,
                severity INTEGER NOT NULL,
                payload TEXT NOT NULL
            );
            """
        )
        conn.execute("CREATE INDEX idx_events_tenant ON events(tenant_id);")
        conn.execute("CREATE INDEX idx_events_type ON events(event_type);")
        conn.execute("CREATE INDEX idx_events_severity ON events(severity);")
        conn.execute("CREATE INDEX idx_events_region ON events(region_id);")
        conn.execute("CREATE INDEX idx_events_tenant_type ON events(tenant_id, event_type);")
        conn.execute("CREATE INDEX idx_events_type_sev ON events(event_type, severity);")
        conn.execute("CREATE INDEX idx_events_region_sev ON events(region_id, severity);")
        conn.execute("CREATE INDEX idx_events_payload ON events(payload);")

        # Populate tenants (500) + regions (500) = 1,000 rows
        conn.executemany(
            "INSERT INTO tenants VALUES (?, ?);",
            [(i, f"TEN-{i:04d}") for i in range(1, 501)],
        )
        conn.executemany(
            "INSERT INTO regions VALUES (?, ?);",
            [(i, f"REG-{i:04d}") for i in range(1, 501)],
        )

        # Populate 17 entity tables: 9 tables x 500 + 8 tables x 562/563 -> exactly 9,000 rows
        # (Total = 1,000 + 9,000 + 15,000 = 25,000 rows)
        entity_counts = [500] * 10 + [571] * 6 + [574]
        assert sum(entity_counts) == 9000
        for idx, table_num in enumerate(range(2, 19)):
            cnt = entity_counts[idx]
            prev_max = 500 if table_num == 2 else entity_counts[idx - 1]
            rows = [
                (r, ((r - 1) % 500) + 1, ((r - 1) % prev_max) + 1, ((r - 1) % 500) + 1, f"item-{table_num}-{r}", r * 1.25)
                for r in range(1, cnt + 1)
            ]
            conn.executemany(
                f"INSERT INTO entity_{table_num} VALUES (?, ?, ?, ?, ?, ?);",
                rows,
            )

        # Populate events: 15,000 rows
        event_types = ("LOGIN", "QUERY", "EXPORT", "SYNC", "ALERT")
        event_rows = [
            (
                i,
                ((i - 1) % 500) + 1,
                ((i - 1) % 500) + 1,
                event_types[i % 5],
                (i % 4) + 1,
                f"evt-payload-{i:05d}",
            )
            for i in range(1, 15001)
        ]
        conn.executemany("INSERT INTO events VALUES (?, ?, ?, ?, ?, ?);", event_rows)

        conn.execute("COMMIT;")
    finally:
        manager.close()


def test_high_volume_20_tables_25k_rows_stress_benchmark(tmp_path: Path) -> None:
    db_path = tmp_path / "stress_25k.db"
    _build_stress_database(db_path)

    manager = SQLiteConnectionManager()
    introspector = SchemaIntrospector()
    engine = QueryWorkbenchEngine(
        history_path=tmp_path / "stress_history.json",
        snippets_path=tmp_path / "stress_snippets.json",
    )

    start = time.perf_counter()
    manager.open_database(str(db_path))
    try:
        # 1. Full schema introspection across 20 linked tables
        schema = introspector.introspect(manager)
        assert schema.table_count == 20
        assert schema.total_rows == 25000
        assert schema.total_foreign_keys >= 30
        assert schema.total_indexes >= 25

        # Verify deterministic non-overlapping layout coordinates
        coords = [(t.layout_x, t.layout_y) for t in schema.tables]
        assert len(set(coords)) == 20

        # 2. Fast pagination across pages 1 and 50 with search & sort
        cols_p1, rows_p1, total_p1 = manager.fetch_table_page(
            "events", page=1, page_size=200, search="ALERT", sort_col="event_id", sort_desc=True
        )
        assert len(cols_p1) == 6
        assert total_p1 == 3000
        assert len(rows_p1) == 200
        assert rows_p1[0][0] > rows_p1[-1][0]

        _, rows_p50, total_p50 = manager.fetch_table_page(
            "events", page=50, page_size=200, sort_col="event_id", sort_desc=False
        )
        assert total_p50 == 15000
        assert len(rows_p50) == 200
        assert rows_p50[0][0] == 9801

        # 3. Query execution + EXPLAIN QUERY PLAN index verification
        q_res = engine.execute_sql(
            manager,
            "SELECT event_id, tenant_id, event_type, severity FROM events WHERE event_type = 'ALERT' AND severity = 2;",
            max_rows=2000,
        )
        assert q_res.is_success
        assert q_res.row_count > 0
        assert q_res.has_full_scan is False
        assert any(
            s.severity in (PlanSeverity.INDEX_SEEK, PlanSeverity.COVERING_INDEX)
            for s in q_res.query_plan
        )

        # 4. Multi-format exports (CSV, JSON, full SQL dump)
        assert export_result_csv(q_res.columns, q_res.rows, str(tmp_path / "stress.csv")) == q_res.row_count
        assert export_result_json(q_res.columns, q_res.rows, str(tmp_path / "stress.json")) == q_res.row_count
        dump_lines = export_sql_dump(manager, str(tmp_path / "stress.sql"))
        assert dump_lines > 25000
    finally:
        manager.close()

    elapsed = time.perf_counter() - start
    assert elapsed < 4.0, f"Stress benchmark took {elapsed:.2f}s (limit: 4.0s)"
