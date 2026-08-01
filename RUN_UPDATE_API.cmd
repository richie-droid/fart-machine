@echo off
setlocal
cd /d "%~dp0"

set "PYTHON=%LOCALAPPDATA%\venvs\fantasy-helper\Scripts\python.exe"

if not exist "%PYTHON%" (
    echo Python environment not found.
    echo Run INSTALL.cmd first.
    pause
    exit /b 1
)

echo EXPERIMENTAL: Running one cache-first FantasyPros API probe...
echo Hard request cap: 1. Canonical database files will not be overwritten.
"%PYTHON%" 02_system\scripts\fantasypros_api_poc.py players

if errorlevel 1 (
    echo.
    echo FantasyPros API probe failed or stopped safely.
    pause
    exit /b 1
)

echo.
echo FantasyPros API probe completed successfully.
pause
