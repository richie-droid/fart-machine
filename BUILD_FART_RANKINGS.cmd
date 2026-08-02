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

echo Building RK FART rankings...
"%PYTHON%" 02_system\scripts\build_fart_rankings.py

if errorlevel 1 (
    echo.
    echo FART ranking build failed. Last successful rankings were preserved.
    pause
    exit /b 1
)

echo Validating RK FART rankings...
"%PYTHON%" 02_system\scripts\validate_fart_rankings.py

if errorlevel 1 (
    echo.
    echo FART ranking validation failed.
    pause
    exit /b 1
)

echo Building league analysis...
"%PYTHON%" 02_system\scripts\build_league_analysis.py

if errorlevel 1 (
    echo.
    echo League analysis build failed.
    pause
    exit /b 1
)

echo Building estimated auction values...
"%PYTHON%" 02_system\scripts\build_eav.py

if errorlevel 1 (
    echo.
    echo EAV build failed.
    pause
    exit /b 1
)

echo.
echo RK FART rankings built successfully.
pause
