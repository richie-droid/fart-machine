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

echo Validating project configuration...
"%PYTHON%" 02_system\scripts\validate_project_config.py

if errorlevel 1 (
    echo.
    echo Project configuration validation failed.
    pause
    exit /b 1
)

echo.
echo Validating current Sleeper projections and RK scores...
"%PYTHON%" 02_system\scripts\validate_sleeper_import.py

if errorlevel 1 (
    echo.
    echo Sleeper canonical data validation failed.
    pause
    exit /b 1
)

echo.
echo Validating current DynastyProcess dynasty rankings...
"%PYTHON%" 02_system\scripts\validate_dynastyprocess_import.py

if errorlevel 1 (
    echo.
    echo DynastyProcess canonical data validation failed.
    pause
    exit /b 1
)

echo.
echo Validating current Boone dynasty rankings...
"%PYTHON%" 02_system\scripts\validate_boone_import.py

if errorlevel 1 (
    echo.
    echo Boone canonical data validation failed.
    pause
    exit /b 1
)

echo.
echo Validating current RK FART rankings...
"%PYTHON%" 02_system\scripts\validate_fart_rankings.py

if errorlevel 1 (
    echo.
    echo RK FART ranking validation failed.
    pause
    exit /b 1
)

echo.
echo Project validation completed successfully.
pause
