@echo off
setlocal
cd /d "%~dp0.."

echo ============================================================
echo   Building SQLiteDatabaseWorkbench.exe (PyInstaller)
echo ============================================================

if not exist ".venv\Scripts\python.exe" (
    echo [ERROR] .venv not found. Run run_local.bat or create .venv first.
    exit /b 1
)

call ".venv\Scripts\activate.bat"

echo [1/3] Running automated unit tests (pytest)...
pytest -q
if errorlevel 1 (
    echo [ERROR] Unit tests failed. Aborting build.
    exit /b 1
)

echo [2/3] Generating multi-resolution application icon...
python scripts\generate_icon.py
if errorlevel 1 (
    echo [ERROR] Icon generation failed.
    exit /b 1
)

echo [3/3] Packaging standalone Windows executable...
pyinstaller --clean --noconfirm build_windows.spec
if errorlevel 1 (
    echo [ERROR] PyInstaller build failed.
    exit /b 1
)

if not exist "dist\SQLiteDatabaseWorkbench.exe" (
    echo [ERROR] Expected artifact dist\SQLiteDatabaseWorkbench.exe not found!
    exit /b 1
)

echo.
echo [SUCCESS] Standalone executable ready: dist\SQLiteDatabaseWorkbench.exe
endlocal
exit /b 0
