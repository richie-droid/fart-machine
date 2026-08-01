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

echo Running cache-first Sleeper projection and RK scoring proof of concept...
"%PYTHON%" 02_system\scripts\sleeper_projections_poc.py

if errorlevel 1 (
    echo.
    echo Sleeper proof of concept failed validation.
    pause
    exit /b 1
)

echo.
echo Sleeper proof of concept completed successfully.
pause
