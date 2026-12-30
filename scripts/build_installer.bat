@echo off
setlocal
cd /d "%~dp0.."

echo ============================================================
echo   Building Windows Installer (Inno Setup 6)
echo ============================================================

call "scripts\build_exe.bat"
if errorlevel 1 (
    echo [ERROR] Standalone .exe build failed. Cannot build installer.
    exit /b 1
)

set "ISCC_EXE="
if exist "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" set "ISCC_EXE=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if not defined ISCC_EXE if exist "%ProgramFiles%\Inno Setup 6\ISCC.exe" set "ISCC_EXE=%ProgramFiles%\Inno Setup 6\ISCC.exe"
if not defined ISCC_EXE if exist "%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe" set "ISCC_EXE=%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"

if not defined ISCC_EXE (
    for %%I in (ISCC.exe) do if not "%%~$PATH:I"=="" set "ISCC_EXE=%%~$PATH:I"
)

if not defined ISCC_EXE (
    echo.
    echo [NOTICE] Inno Setup 6 ^(ISCC.exe^) was not found on this machine.
    echo          Your standalone executable is ready at: dist\SQLiteDatabaseWorkbench.exe
    echo          To compile the Windows Setup Installer, install Inno Setup 6 from:
    echo          https://jrsoftware.org/isdl.php
    echo.
    endlocal
    exit /b 0
)

echo [INFO] Found Inno Setup compiler: "%ISCC_EXE%"
"%ISCC_EXE%" "installer\setup.iss"
if errorlevel 1 (
    echo [ERROR] Inno Setup compilation failed.
    endlocal
    exit /b 1
)

echo.
echo [SUCCESS] Windows Installer created: dist_installer\SQLiteDatabaseWorkbench_Setup.exe
endlocal
exit /b 0
