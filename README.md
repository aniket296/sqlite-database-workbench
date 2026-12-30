<div align="center">

# SQLite Database Visualizer & Query Workbench

**100% Offline, Lightweight Windows Desktop Database Engineering Studio for Local SQLite Databases**

[![Windows 10/11](https://img.shields.io/badge/Platform-Windows%2010%2F11-06B6D4?style=for-the-badge&logo=windows)](https://github.com/aniket296/sqlite-database-workbench)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/)
[![SQLite3 Native](https://img.shields.io/badge/Engine-Native%20SQLite3-0F1117?style=for-the-badge&logo=sqlite&logoColor=06B6D4)](https://www.sqlite.org/)
[![Interactive ER Visualizer](https://img.shields.io/badge/ER%20Visualizer-Pure%20Tkinter%20Canvas-06B6D4?style=for-the-badge)](#key-features)
[![EXPLAIN Analyzer](https://img.shields.io/badge/EXPLAIN%20QUERY%20PLAN-Index%20Analyzer-10B981?style=for-the-badge)](#key-features)
[![Safe Transaction Sandbox](https://img.shields.io/badge/Transactions-Safe%20Sandbox-FF6B6B?style=for-the-badge)](#key-features)
[![Packaging](https://img.shields.io/badge/Dist-PyInstaller%20%26%20Inno%20Setup-F59E0B?style=for-the-badge)](#quickstart-guide)
[![License: MIT](https://img.shields.io/badge/License-MIT-94A3B8?style=for-the-badge)](pyproject.toml)

</div>

---

## Why This Exists (Real-World Impact)

Backend, mobile, embedded, and desktop engineers work with local SQLite (`.db`, `.sqlite`, `.sqlite3`) databases every day—debugging app caches, verifying migrations, profiling slow queries, and inspecting relational schemas. Yet most database tools either require bloated multi-gigabyte JVM/Electron suites or force engineers to type raw `PRAGMA` commands in a bare terminal.

**SQLite Database Visualizer & Query Workbench** solves this in a fast, zero-cloud, single-executable Windows studio styled in **Deep Carbon-Graphite & Electric Cyan-Coral** (`#0F1117` / `#06B6D4` / `#FF6B6B`):

- **Inspect schemas visually in seconds:** Open any local SQLite database in place and explore draggable Entity-Relationship cards with `PK`, `FK`, `NN`, and `UQ` badges plus live Foreign Key connector lines.
- **Catch performance regressions before production:** Every `SELECT` query automatically runs `EXPLAIN QUERY PLAN`, flagging `FULL_SCAN` bottlenecks in Warm Coral and `INDEX_SEEK` / `COVERING_INDEX` hits in Emerald with actionable optimization hints.
- **Test destructive `UPDATE`/`DELETE` scripts safely:** Toggle **Safe Transaction Mode** (`BEGIN` -> run queries -> inspect results -> `COMMIT` or `ROLLBACK`) with a persistent uncommitted warning banner so you never corrupt a local database by accident.

---

## Key Features

1. **Interactive Pure-Tkinter ER Schema Visualizer (`schema_canvas.py`)**
   - Renders every user table as a draggable entity card displaying row counts, column types, and `PK` (Amber), `FK` (Coral), `UQ`, and `NN` badges.
   - Draws orthogonal Foreign Key connector lines with directional arrowheads (including self-referencing FKs) that dynamically re-route as you drag cards.
   - Built-in deterministic Auto-Layout, Zoom In/Out (`50%`–`180%`), `100% Reset`, and click-to-browse navigation.

2. **SQL Query Workbench & `EXPLAIN QUERY PLAN` Index Analyzer (`query_engine.py`)**
   - Execute single statements or multi-statement SQL scripts (`Ctrl+Enter`) with millisecond timing and safe row caps.
   - Automatic `EXPLAIN QUERY PLAN` classification (`COVERING_INDEX`, `INDEX_SEEK`, `TEMP_BTREE`, `FULL_SCAN`) with human-readable indexing hints.
   - Pure-Python SQL keyword formatter (preserves quoted string literals) plus persistent local **Query History** and reusable **SQL Snippets** stored in `~/.sqlite_workbench/`.

3. **Safe Transaction Sandbox (`sqlite_manager.py`)**
   - Runs with `isolation_level=None` and `PRAGMA foreign_keys = ON`.
   - Explicit `🛡️ BEGIN Txn`, `✅ COMMIT`, and `↩ ROLLBACK` controls with a live `AUTOCOMMIT` vs `TXN OPEN (UNCOMMITTED)` status badge and top warning banner.

4. **Paginated Table Data Browser (`workbench_tabs.py`)**
   - Fast `LIMIT`/`OFFSET` pagination for large tables, cross-column parameterized `LIKE` search, and `ASC`/`DESC` column sorting.

5. **Visual Table & Index Designer + CSV Importer (`ddl_builder.py`)**
   - Build safe, quoted `CREATE TABLE` (with `PRIMARY KEY`, `AUTOINCREMENT`, `NOT NULL`, `UNIQUE`, `DEFAULT`, and `FOREIGN KEY ... ON DELETE`) and `CREATE [UNIQUE] INDEX` DDL visually with live SQL preview.
   - Import `.csv` files directly into new SQLite tables with automatic delimiter/encoding detection (`utf-8-sig`, `utf-8`, `cp1252`, `latin-1`) and `INTEGER`/`REAL`/`TEXT` column type inference.

6. **PRAGMA Health & Maintenance Engine (`sqlite_manager.py`)**
   - Real-time diagnostics for `sqlite_version`, file size, `journal_mode`, `foreign_keys`, `page_size`, `page_count`, `freelist_count` / fragmentation %, and `quick_check` integrity status.
   - One-click **Toggle `WAL` / `DELETE`**, **`VACUUM`**, and **`ANALYZE`** actions (guarded against active transactions).

7. **6-Table Relational Demo Seeder & Multi-Format Exporters (`demo_seeder.py`, `report_exporter.py`)**
   - One-click **✨ Seed Sample DB** generates a realistic 6-table **E-Commerce & Telemetry** database (`users`, `categories`, `products`, `orders`, `order_items`, `audit_logs`, composite indexes, and `v_order_totals` view)—with `audit_logs.action` intentionally unindexed to demonstrate `FULL_SCAN` detection.
   - Export query results to **UTF-8-SIG CSV** or **BLOB-safe JSON**, and export entire databases to reproducible **`.sql` DDL + DML dumps** via `iterdump()`.

---

## Visual Architecture & Directory Tree

```text
sqlite-database-workbench/
├── .env.example                       # Configurable page size, row caps, and log level
├── pyproject.toml                     # Package metadata & pytest/pyinstaller dev deps
├── requirements.txt                   # Minimal runtime dependencies (Pillow, python-dotenv)
├── run_local.bat                      # One-click Windows local venv bootstrap & launcher
├── build_windows.spec                 # PyInstaller standalone .exe specification
├── assets/
│   └── app_icon.ico                   # Multi-resolution Carbon-Cyan-Coral app icon
├── installer/
│   └── setup.iss                      # Inno Setup 6 Windows Installer script
├── scripts/
│   ├── generate_icon.py               # Programmatic Pillow multi-res .ico generator
│   ├── build_exe.bat                  # pytest -> icon -> PyInstaller .exe pipeline
│   └── build_installer.bat            # .exe build + Inno Setup compiler (with fallback)
├── src/
│   ├── main.py                        # High-DPI Windows entrypoint
│   ├── models/
│   │   └── db_models.py               # Strongly-typed dataclasses (TableSchema, QueryResult, etc.)
│   ├── utils/
│   │   ├── config.py                  # .env loader, ~/.sqlite_workbench/ vault, format_bytes
│   │   └── logger.py                  # Rotating file logger + GUI status queue handler
│   ├── core/
│   │   ├── sqlite_manager.py          # Connection manager, Safe Txn Sandbox, PRAGMA & pagination
│   │   ├── schema_introspector.py     # sqlite_master + PRAGMA ER schema & grid layout engine
│   │   ├── query_engine.py            # SQL executor, EXPLAIN analyzer, formatter, history/snippets
│   │   ├── ddl_builder.py             # Safe CREATE TABLE/INDEX DDL & CSV type-inferred importer
│   │   ├── demo_seeder.py             # 6-table relational E-Commerce & Telemetry DB seeder
│   │   └── report_exporter.py         # UTF-8-SIG CSV, BLOB-safe JSON, and .SQL dump exporters
│   └── gui/
│       ├── styles.py                  # Deep Carbon-Graphite & Electric Cyan-Coral ttk theme
│       ├── app.py                     # Main studio coordinator & event wiring
│       └── components/
│           ├── toolbar.py             # Database, Safe Transaction, and Export action bar
│           ├── kpi_strip.py           # 5-card live telemetry KPI strip
│           ├── schema_canvas.py       # Pure-Tkinter draggable ER diagram canvas & FK lines
│           └── workbench_tabs.py      # Object Explorer + 5-tab engineering workspace
└── tests/
    ├── conftest.py                    # Isolated tmp_path SQLite fixtures
    ├── test_introspector_and_manager.py
    ├── test_query_and_ddl_builder.py
    └── test_exports_and_demo.py
```

---

## Quickstart Guide

### Option 1: Windows Installer (End Users)
Download `SQLiteDatabaseWorkbench_Setup.exe` from **GitHub Releases**, run the modern Inno Setup wizard, and launch **SQLite Database Visualizer & Query Workbench** from your Start Menu or Desktop shortcut.

### Option 2: One-Click Local Source Launcher (`run_local.bat`)
Clone the repository and double-click `run_local.bat` (or run it from Command Prompt / PowerShell):
```bat
git clone https://github.com/aniket296/sqlite-database-workbench.git
cd sqlite-database-workbench
run_local.bat
```
The script automatically creates `.venv`, installs `requirements.txt`, generates `assets\app_icon.ico` if needed, and launches the studio.

### Option 3: Developer Terminal Setup
```powershell
git clone https://github.com/aniket296/sqlite-database-workbench.git
cd sqlite-database-workbench
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
python -m src.main
```

### Option 4: Rebuilding the Standalone `.exe` & Windows Installer
```bat
:: Build standalone dist\SQLiteDatabaseWorkbench.exe (runs pytest first)
scripts\build_exe.bat

:: Build standalone .exe + Inno Setup installer (dist_installer\SQLiteDatabaseWorkbench_Setup.exe)
scripts\build_installer.bat
```
> **Note:** If Inno Setup 6 (`ISCC.exe`) is not installed, `scripts\build_installer.bat` exits cleanly after producing `dist\SQLiteDatabaseWorkbench.exe` and prints the download link for Inno Setup 6.

---

## Tech Stack

| Layer | Technology | Purpose |
| :--- | :--- | :--- |
| **Language** | Python 3.11+ | Core systems & desktop runtime |
| **Database Engine** | `sqlite3` (stdlib) | Native local SQLite3 connectivity, `PRAGMA`, `EXPLAIN QUERY PLAN`, `iterdump()` |
| **Desktop UI** | `tkinter` / `ttk` (`clam`) | High-DPI Windows studio shell, Treeviews, & interactive ER `Canvas` |
| **Graphics** | `Pillow` (`PIL.ImageDraw`) | Programmatic multi-resolution Windows `.ico` icon generation |
| **Configuration** | `python-dotenv` | Isolated `.env` settings & `~/.sqlite_workbench/` local vault |
| **Testing** | `pytest` | Automated unit test suite covering core engines, DDL, and exporters |
| **Distribution** | `PyInstaller` + `Inno Setup 6` | Single-file Windows `.exe` & native Windows Setup Installer |

---

## Running Automated Tests

```powershell
.\.venv\Scripts\pytest.exe -v
```
