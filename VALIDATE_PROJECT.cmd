@echo off
setlocal
cd /d "%~dp0"

set "PYTHON=%LOCALAPPDATA%\venvs\fantasy-helper\Scripts\python.exe"
set "LEAGUE_ID=%~1"
if "%LEAGUE_ID%"=="" set "LEAGUE_ID=rk_dynasty"

if not exist "%PYTHON%" (
    echo Python environment not found.
    echo Run INSTALL.cmd first.
    pause
    exit /b 1
)

echo Validating project configuration (all leagues)...
"%PYTHON%" 02_system\scripts\validate_project_config.py

if errorlevel 1 (
    echo.
    echo Project configuration validation failed.
    pause
    exit /b 1
)

echo.
echo Validating current Sleeper projections and %LEAGUE_ID% scores...
"%PYTHON%" 02_system\scripts\validate_sleeper_import.py --league %LEAGUE_ID%

if errorlevel 1 (
    echo.
    echo Sleeper canonical data validation failed.
    pause
    exit /b 1
)

echo.
echo Validating current DynastyProcess dynasty rankings...
"%PYTHON%" 02_system\scripts\validate_dynastyprocess_import.py --league %LEAGUE_ID%

if errorlevel 1 (
    echo.
    echo DynastyProcess canonical data validation failed.
    pause
    exit /b 1
)

echo.
echo Validating current Boone dynasty rankings...
"%PYTHON%" 02_system\scripts\validate_boone_import.py --league %LEAGUE_ID%

if errorlevel 1 (
    echo.
    echo Boone canonical data validation failed.
    pause
    exit /b 1
)

echo.
echo Validating current FART rankings for %LEAGUE_ID%...
"%PYTHON%" 02_system\scripts\validate_fart_rankings.py --league %LEAGUE_ID%

if errorlevel 1 (
    echo.
    echo FART ranking validation failed.
    pause
    exit /b 1
)

echo.
echo Project validation completed successfully.
pause
