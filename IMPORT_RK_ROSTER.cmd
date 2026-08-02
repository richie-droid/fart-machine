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

echo Importing the newest League Tycoon roster export for %LEAGUE_ID%...
"%PYTHON%" 02_system\scripts\import_league_tycoon_roster.py --league %LEAGUE_ID%

if errorlevel 1 (
    echo.
    echo Roster import completed with validation exceptions.
    echo Review logs\%LEAGUE_ID%\roster_validation.txt
    echo and logs\%LEAGUE_ID%\roster_match_exceptions.csv.
    pause
    exit /b 1
)

echo.
echo Rebuilding player source crosswalk for %LEAGUE_ID%...
"%PYTHON%" 02_system\scripts\build_player_source_crosswalk.py --league %LEAGUE_ID%

if errorlevel 1 (
    echo.
    echo Roster import succeeded, but crosswalk rebuild failed.
    pause
    exit /b 1
)

echo Building FART rankings for %LEAGUE_ID%...
"%PYTHON%" 02_system\scripts\build_fart_rankings.py --league %LEAGUE_ID%

if errorlevel 1 (
    echo.
    echo Roster import succeeded, but FART ranking build failed.
    pause
    exit /b 1
)

echo Validating FART rankings for %LEAGUE_ID%...
"%PYTHON%" 02_system\scripts\validate_fart_rankings.py --league %LEAGUE_ID%

if errorlevel 1 (
    echo.
    echo FART ranking validation failed.
    pause
    exit /b 1
)

echo Building league analysis...
"%PYTHON%" 02_system\scripts\build_league_analysis.py --league %LEAGUE_ID%

if errorlevel 1 (
    echo.
    echo League analysis build failed.
    pause
    exit /b 1
)

echo Building estimated auction values...
"%PYTHON%" 02_system\scripts\build_eav.py --league %LEAGUE_ID%

if errorlevel 1 (
    echo.
    echo EAV build failed.
    pause
    exit /b 1
)

echo.
echo Roster, availability, crosswalk, and FART rankings for %LEAGUE_ID% updated successfully.
pause
