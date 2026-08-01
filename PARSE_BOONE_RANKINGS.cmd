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

echo Promoting the cached Boone dynasty capture...
"%PYTHON%" 02_system\scripts\update_boone_rankings.py --cache-only

if errorlevel 1 (
    echo.
    echo Cached Boone ranking promotion failed.
    pause
    exit /b 1
)

echo.
echo Cached Boone ranking promotion completed successfully.
pause
