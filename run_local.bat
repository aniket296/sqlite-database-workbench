@echo off
setlocal
cd /d "%~dp0"

echo ============================================================
echo   SQLite Database Visualizer ^& Query Workbench - Launcher
echo ============================================================

if not exist ".venv\Scripts\python.exe" (
    echo [INFO] Virtual environment not found. Creating .venv...
    python -m venv .venv
    if errorlevel 1 (
        echo [ERROR] Failed to create Python virtual environment. Ensure Python 3.11+ is on PATH.
        pause
        exit /b 1
    )
    echo [INFO] Installing dependencies from requirements.txt...
    .venv\Scripts\python.exe -m pip install --upgrade pip
    .venv\Scripts\python.exe -m pip install -r requirements.txt
    if errorlevel 1 (
        echo [ERROR] Failed to install dependencies.
        pause
        exit /b 1
    )
)

if not exist "assets\app_icon.ico" (
    echo [INFO] Generating application icon...
    .venv\Scripts\python.exe scripts\generate_icon.py
)

echo [INFO] Starting SQLite Database Visualizer ^& Query Workbench...
.venv\Scripts\python.exe -m src.main
endlocal
