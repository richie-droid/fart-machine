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

echo Promoting the current cached Boone capture...
"%PYTHON%" 02_system\scripts\update_boone_rankings.py --cache-only

if errorlevel 1 (
    echo.
    echo Cached Boone ranking promotion failed.
    pause
    exit /b 1
)

echo.
echo Refreshing roster availability for %LEAGUE_ID% against the current player master...
"%PYTHON%" 02_system\scripts\import_league_tycoon_roster.py --league %LEAGUE_ID%

if errorlevel 1 (
    echo.
    echo Roster availability refresh failed.
    pause
    exit /b 1
)

echo.
echo Building the player source crosswalk for %LEAGUE_ID%...
"%PYTHON%" 02_system\scripts\build_player_source_crosswalk.py --league %LEAGUE_ID%

if errorlevel 1 (
    echo.
    echo Player crosswalk build failed.
    pause
    exit /b 1
)

echo.
echo Building FART rankings for %LEAGUE_ID%...
"%PYTHON%" 02_system\scripts\build_fart_rankings.py --league %LEAGUE_ID%

if errorlevel 1 (
    echo.
    echo Player crosswalk succeeded, but FART ranking build failed.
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
echo Player crosswalk and FART rankings completed successfully.
pause
