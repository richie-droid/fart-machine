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

echo Updating Sleeper projections and scoring Our Score for %LEAGUE_ID%...
"%PYTHON%" 02_system\scripts\update_sleeper_projections.py --league %LEAGUE_ID%

if errorlevel 1 (
    echo.
    echo Sleeper update failed. Last successful data was preserved.
    pause
    exit /b 1
)

echo Refreshing roster availability for %LEAGUE_ID% against the expanded player master...
"%PYTHON%" 02_system\scripts\import_league_tycoon_roster.py --league %LEAGUE_ID%

if errorlevel 1 (
    echo.
    echo Projection update succeeded, but roster availability refresh failed.
    pause
    exit /b 1
)

echo Rebuilding player source crosswalk for %LEAGUE_ID%...
"%PYTHON%" 02_system\scripts\build_player_source_crosswalk.py --league %LEAGUE_ID%

if errorlevel 1 (
    echo.
    echo Projection update succeeded, but crosswalk validation failed.
    pause
    exit /b 1
)

echo Building FART rankings for %LEAGUE_ID%...
"%PYTHON%" 02_system\scripts\build_fart_rankings.py --league %LEAGUE_ID%

if errorlevel 1 (
    echo.
    echo Projection update succeeded, but FART ranking build failed.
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
echo Sleeper projections, scored Our Score, crosswalk, and FART rankings for %LEAGUE_ID% updated successfully.
pause
